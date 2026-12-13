"""Accès au matériel pour le Centre EvinTechGO : disques, réseau, Windows installés, images WIM.

Les commandes qui demandent les droits administrateur passent par « sudo -n » :
l'utilisateur de la session EvinTechGO a sudo sans mot de passe.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

LABELS_CLE = ("EvinTechGO", "EVINTERTECH", "Ventoy")  # nom actuel, nom des bêtas 1 à 16, nom du moteur
MONTAGES = Path("/mnt/evintechgo")
UID, GID = os.getuid(), os.getgid()


class Erreur(Exception):
    pass


def lancer(cmd, root=False, entree=None, delai=None):
    """Exécute une commande, renvoie sa sortie ; lève Erreur avec le message de la commande si elle échoue."""
    if root and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    r = subprocess.run(cmd, input=entree, capture_output=True, text=True, timeout=delai)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        nom = cmd[2] if cmd[0] == "sudo" else cmd[0]
        raise Erreur(f"{nom} : {msg[-1] if msg else 'échec'}")
    return r.stdout


def detacher(cmd):
    """Ouvre un programme graphique sans attendre."""
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def taille_texte(octets):
    octets = int(octets or 0)
    for unite, div in (("To", 1e12), ("Go", 1e9), ("Mo", 1e6)):
        if octets >= div:
            return f"{octets / div:.1f} {unite}".replace(".0 ", " ")
    return f"{octets} o"


# Disques

@dataclass
class Partition:
    chemin: str
    taille: int
    fs: str
    label: str
    montage: str


@dataclass
class Disque:
    chemin: str
    modele: str
    taille: int
    transport: str
    amovible: bool
    est_cle: bool
    partitions: list = field(default_factory=list)

    @property
    def libelle(self):
        type_ = "USB" if self.transport == "usb" else (self.transport or "disque").upper()
        cle = "  ·  clé EvinTechGO (protégée)" if self.est_cle else ""
        return f"{self.chemin}  ·  {self.modele or 'Disque'}  ·  {taille_texte(self.taille)}  ·  {type_}{cle}"


def lister_disques():
    sortie = lancer(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT,MODEL,TRAN,RM"])
    disques = []
    for b in json.loads(sortie)["blockdevices"]:
        if b["type"] != "disk" or b["name"].startswith(("loop", "zram", "sr", "ram")):
            continue
        parts = [Partition(p["path"], p["size"], p.get("fstype") or "", p.get("label") or "", p.get("mountpoint") or "")
                 for p in b.get("children", []) if p["type"] == "part"]
        est_cle = any(p.label in LABELS_CLE for p in parts) or any(
            p.montage.startswith("/run/live") for p in parts)
        disques.append(Disque(b["path"], (b.get("model") or "").strip(), b["size"], b.get("tran") or "",
                              bool(b.get("rm")), est_cle, parts))
    return disques


def demonter(chemin):
    for ligne in Path("/proc/mounts").read_text().splitlines():
        dev, point = ligne.split()[:2]
        if dev == chemin or dev.startswith(chemin):
            lancer(["umount", point.replace("\\040", " ")], root=True)


SYSTEMES_FICHIERS = {
    "NTFS (Windows)": "ntfs",
    "exFAT (clés et disques partagés Windows / Mac / Linux)": "exfat",
    "FAT32 (anciens appareils, 4 Go max par fichier)": "vfat",
    "ext4 (Linux)": "ext4",
}


def formater_partition(chemin, fs, nom):
    demonter(chemin)
    if fs == "ntfs":
        lancer(["mkfs.ntfs", "-f", "-L", nom, chemin], root=True)
    elif fs == "exfat":
        lancer(["mkfs.exfat", "-n", nom[:15], chemin], root=True)
    elif fs == "vfat":
        lancer(["mkfs.vfat", "-F", "32", "-n", nom.upper()[:11], chemin], root=True)
    elif fs == "ext4":
        lancer(["mkfs.ext4", "-F", "-L", nom[:16], chemin], root=True)
    else:
        raise Erreur(f"Format inconnu : {fs}")


def reinitialiser_disque(chemin, table, fs, nom):
    """Efface tout le disque : nouvelle table (gpt/msdos), une partition sur tout l'espace, formatée."""
    demonter(chemin)
    lancer(["wipefs", "-a", chemin], root=True)
    lancer(["parted", "-s", chemin, "mklabel", table], root=True)
    type_part = {"ntfs": "ntfs", "exfat": "ntfs", "vfat": "fat32", "ext4": "ext4"}[fs]
    lancer(["parted", "-s", "-a", "optimal", chemin, "mkpart", "primary", type_part, "1MiB", "100%"], root=True)
    lancer(["partprobe", chemin], root=True)
    lancer(["udevadm", "settle"], root=True)
    enfants = json.loads(lancer(["lsblk", "-J", "-o", "PATH,TYPE", chemin]))["blockdevices"][0].get("children", [])
    if not enfants:
        raise Erreur("Partition créée mais introuvable : débranchez et rebranchez le disque.")
    formater_partition(enfants[0]["path"], fs, nom)
    return enfants[0]["path"]


def monter(chemin, point, lecture_seule=True, fs=None, options_ntfs=""):
    point = Path(point)
    lancer(["mkdir", "-p", str(point)], root=True)
    if os.path.ismount(point):
        return str(point)
    if fs == "ntfs":
        opts = f"{'ro' if lecture_seule else 'rw'},uid={UID},gid={GID}{',' + options_ntfs if options_ntfs else ''}"
        lancer(["ntfs-3g", "-o", opts, chemin, str(point)], root=True)
    elif fs in ("vfat", "exfat"):
        lancer(["mount", "-o", f"{'ro' if lecture_seule else 'rw'},uid={UID},gid={GID}", chemin, str(point)], root=True)
    else:
        lancer(["mount", "-o", "ro" if lecture_seule else "rw", chemin, str(point)], root=True)
    return str(point)


def monter_cle():
    """Monte en écriture la partition de la clé EvinTechGO (là où sont les ISO)."""
    point = MONTAGES / "cle"
    if os.path.ismount(point):
        return str(point)
    for d in lister_disques():
        for p in d.partitions:
            if p.label in LABELS_CLE:
                if p.montage:
                    return p.montage
                return monter(p.chemin, point, lecture_seule=False, fs=p.fs or "exfat")
    raise Erreur("Partition EVINTERTECH de la clé introuvable ou verrouillée.")


# Réseau

def etat_reseau():
    lignes = lancer(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]).splitlines()
    return [l.split(":", 3) for l in lignes if l.split(":")[1] in ("ethernet", "wifi")]


def reseaux_wifi():
    sortie = lancer(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes"],
                    root=True, delai=30)
    vus, reseaux = set(), []
    for l in sortie.splitlines():
        parts = re.split(r"(?<!\\):", l)
        if len(parts) < 4 or not parts[1] or parts[1] in vus:
            continue
        vus.add(parts[1])
        reseaux.append((parts[0] == "*", parts[1].replace("\\:", ":"), int(parts[2] or 0), parts[3]))
    return sorted(reseaux, key=lambda r: -r[2])


def connecter_wifi(ssid, mot_de_passe):
    cmd = ["nmcli", "device", "wifi", "connect", ssid]
    if mot_de_passe:
        cmd += ["password", mot_de_passe]
    lancer(cmd, root=True, delai=60)


RESEAUX_SYSTEME = Path("/etc/NetworkManager/system-connections")


def dossier_donnees():
    """Zone de sauvegarde EvinTechGO sur la clé, gardée d'un démarrage à l'autre."""
    d = Path(monter_cle()) / "EvinTechGO" / "donnees"
    d.mkdir(parents=True, exist_ok=True)
    return d


def restaurer_reseaux():
    """Réinstalle les réseaux Wi-Fi mémorisés sur la clé ; renvoie leur nombre."""
    source = dossier_donnees() / "reseaux"
    fichiers = list(source.glob("*.nmconnection")) if source.is_dir() else []
    for f in fichiers:
        cible = RESEAUX_SYSTEME / f.name
        lancer(["install", "-m", "600", "-o", "root", "-g", "root", str(f), str(cible)], root=True)
    if fichiers:
        lancer(["nmcli", "connection", "reload"], root=True)
    return len(fichiers)


def memoriser_reseau(ssid):
    """Copie sur la clé la connexion Wi-Fi active (mot de passe compris)."""
    nom = lancer(["nmcli", "-g", "GENERAL.CONNECTION", "device", "show",
                  next(d[0] for d in etat_reseau() if d[1] == "wifi")]).strip() or ssid
    for f in lancer(["ls", str(RESEAUX_SYSTEME)], root=True).split():
        if f.startswith(nom):
            contenu = lancer(["cat", str(RESEAUX_SYSTEME / f)], root=True)
            cible = dossier_donnees() / "reseaux"
            cible.mkdir(exist_ok=True)
            (cible / f).write_text(contenu, encoding="utf-8")
            return True
    return False


def internet_ok():
    try:
        lancer(["curl", "-sSfI", "--max-time", "8", "https://www.evintertech.com"])
        return True
    except Erreur:
        return False


# Windows installés

@dataclass
class Windows:
    partition: str
    racine: str
    produit: str
    version: str
    build: str
    edition: str
    hiberne: bool

    @property
    def libelle(self):
        return f"{self.produit} {self.version} (build {self.build}) sur {self.partition}"


def _hive(fichier, cle, valeur):
    try:
        return lancer(["hivexget", fichier, cle, valeur]).strip()
    except Erreur:
        return ""


def trouver_windows():
    trouves = []
    for d in lister_disques():
        if d.est_cle:
            continue
        for p in d.partitions:
            if p.fs != "ntfs":
                continue
            point = MONTAGES / Path(p.chemin).name
            try:
                racine = p.montage or monter(p.chemin, point, lecture_seule=True, fs="ntfs")
            except Erreur:
                continue
            soft = Path(racine) / "Windows/System32/config/SOFTWARE"
            if not soft.exists():
                continue
            cle = r"\Microsoft\Windows NT\CurrentVersion"
            build = _hive(str(soft), cle, "CurrentBuild")
            produit = _hive(str(soft), cle, "ProductName") or "Windows"
            # Windows 11 garde « Windows 10 » dans ProductName : le build tranche.
            if build.isdigit() and int(build) >= 22000:
                produit = produit.replace("Windows 10", "Windows 11")
            trouves.append(Windows(p.chemin, racine, produit, _hive(str(soft), cle, "DisplayVersion"),
                                   build, _hive(str(soft), cle, "EditionID"),
                                   (Path(racine) / "hiberfil.sys").exists()))
    return trouves


def partitions_bitlocker():
    """Partitions chiffrées par BitLocker : EvinTechGO ne les ouvre pas sans la clé de récupération du propriétaire."""
    return [p.chemin for d in lister_disques() if not d.est_cle for p in d.partitions if p.fs.lower() == "bitlocker"]


def windows_en_ecriture(w: Windows, supprimer_hibernation=False):
    """Remonte la partition Windows en écriture. Windows en veille prolongée ou démarrage rapide refuse."""
    lancer(["umount", w.racine], root=True)
    opts = "remove_hiberfile" if supprimer_hibernation else ""
    monter(w.partition, w.racine, lecture_seule=False, fs="ntfs", options_ntfs=opts)


def reparer_ntfs(partition):
    demonter(partition)
    return lancer(["ntfsfix", "-d", partition], root=True)


# Images Windows (install.wim / install.esd)

@dataclass
class ImageWim:
    fichier: str
    index: int
    nom: str
    build: str
    edition: str


def monter_iso(iso):
    point = MONTAGES / "iso"
    if os.path.ismount(point):
        lancer(["umount", str(point)], root=True)
    lancer(["mkdir", "-p", str(point)], root=True)
    lancer(["mount", "-o", "loop,ro", iso, str(point)], root=True)
    for nom in ("install.wim", "install.esd"):
        f = point / "sources" / nom
        if f.exists():
            return str(f)
    raise Erreur("Cet ISO ne contient pas d'image Windows (sources/install.wim ou install.esd).")


def images_wim(fichier):
    images, courant = [], {}
    for ligne in lancer(["wiminfo", fichier]).splitlines():
        if ":" not in ligne:
            continue
        cle, _, val = ligne.partition(":")
        cle, val = cle.strip(), val.strip()
        if cle == "Index":
            if courant:
                images.append(courant)
            courant = {"Index": val}
        elif courant:
            courant[cle] = val
    if courant:
        images.append(courant)
    return [ImageWim(fichier, int(i["Index"]), i.get("Display Name") or i.get("Name", ""),
                     i.get("Build", ""), i.get("Edition ID", "")) for i in images]


def image_correspondante(images, w: Windows):
    for img in images:
        if img.edition.lower() == w.edition.lower() and img.build == w.build:
            return img, True
    for img in images:
        if img.edition.lower() == w.edition.lower():
            return img, False
    return (images[0], False) if images else (None, False)


DOSSIERS_SYSTEME = ("Windows/System32", "Windows/SysWOW64", "Windows/System32/drivers")
EXTENSIONS = (".dll", ".exe", ".sys", ".ocx", ".cpl", ".drv")


def fichiers_systeme_wim(img: ImageWim):
    """Fichiers directs des dossiers système dans l'image officielle, chemins relatifs à la racine."""
    fichiers = []
    for dossier in DOSSIERS_SYSTEME:
        try:
            sortie = lancer(["wimdir", img.fichier, str(img.index), "--path=/" + dossier])
        except Erreur:
            continue
        prefixe = "/" + dossier.lower() + "/"
        for ligne in sortie.splitlines():
            l = ligne.strip()
            if l.lower().startswith(prefixe) and "/" not in l[len(prefixe):] and l.lower().endswith(EXTENSIONS):
                fichiers.append(l.lstrip("/"))
    return fichiers


def fichiers_manquants(img: ImageWim, w: Windows):
    presents = {}
    for dossier in DOSSIERS_SYSTEME:
        d = Path(w.racine) / dossier
        if d.is_dir():
            presents[dossier.lower()] = {f.lower() for f in os.listdir(d)}
    manquants = []
    for f in fichiers_systeme_wim(img):
        dossier, _, nom = f.rpartition("/")
        if dossier.lower() in presents and nom.lower() not in presents[dossier.lower()]:
            manquants.append(f)
    return manquants


def restaurer_fichiers(img: ImageWim, w: Windows, fichiers):
    """Extrait les fichiers de l'image officielle et les copie dans Windows sans écraser l'existant."""
    tmp = Path(tempfile.mkdtemp(prefix="evintechgo-"))
    liste = tmp / "liste.txt"
    liste.write_text("\n".join("/" + f for f in fichiers) + "\n", encoding="utf-8")
    sortie = tmp / "x"
    lancer(["wimextract", img.fichier, str(img.index), f"@{liste}", f"--dest-dir={sortie}",
            "--no-acls", "--preserve-dir-structure", "--nullglob"])
    copies = []
    for f in fichiers:
        src = sortie / f
        dst = Path(w.racine) / f
        if src.exists() and not dst.exists():
            lancer(["cp", "-n", str(src), str(dst)], root=True)
            copies.append(f)
    shutil.rmtree(tmp, ignore_errors=True)
    return copies


def chercher_fichier(w: Windows, nom):
    nom = nom.lower()
    return [f"{d}/{f}" for d in DOSSIERS_SYSTEME if (Path(w.racine) / d).is_dir()
            for f in os.listdir(Path(w.racine) / d) if f.lower() == nom]


# Diagnostic

def rapport_materiel():
    def essai(cmd, root=False):
        try:
            return lancer(cmd, root=root, delai=30).strip()
        except (Erreur, FileNotFoundError, subprocess.TimeoutExpired) as e:
            return f"(indisponible : {e})"

    def dmi(champ):
        return essai(["dmidecode", "-s", champ], root=True)

    blocs = [
        ("Machine", f"{dmi('system-manufacturer')} {dmi('system-product-name')}\n"
                    f"BIOS : {dmi('bios-vendor')} {dmi('bios-version')} du {dmi('bios-release-date')}"),
        ("Processeur", essai(["sh", "-c", "lscpu | grep -E 'Model name|^CPU\\(s\\)|Flags' | sed 's/Flags:.*/& /' | cut -c1-200"])),
        ("Mémoire", essai(["free", "-h"])),
        ("Disques", essai(["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,LABEL,MODEL,TRAN"])),
    ]
    alertes = []
    for d in lister_disques():
        if d.est_cle:
            continue
        sante = essai(["smartctl", "-H", d.chemin], root=True)
        etat = "sain" if "PASSED" in sante or ": OK" in sante else ("EN FIN DE VIE" if "FAILED" in sante else "inconnu")
        if etat == "EN FIN DE VIE":
            alertes.append(f"{d.chemin} ({d.modele}) signale une panne prochaine : sauvegardez et remplacez-le.")
        blocs.append((f"Santé {d.chemin} ({d.modele})", etat))
    for bat in Path("/sys/class/power_supply").glob("BAT*"):
        try:
            plein = int((bat / "energy_full").read_text())
            neuf = int((bat / "energy_full_design").read_text())
            usure = 100 - plein * 100 // max(neuf, 1)
            blocs.append((f"Batterie {bat.name}", f"capacité restante {100 - usure} % de l'origine"))
            if usure > 40:
                alertes.append(f"Batterie usée à {usure} % : à remplacer.")
        except (OSError, ValueError):
            pass
    blocs.append(("Cartes graphique et réseau", essai(["sh", "-c", "lspci | grep -Ei 'vga|3d|network|ethernet'"])))
    texte = "\n\n".join(f"==== {t} ====\n{c}" for t, c in blocs)
    if alertes:
        texte = "POINTS À SURVEILLER\n" + "\n".join("· " + a for a in alertes) + "\n\n" + texte
    return texte


# Licence EVINTERTECH

CLE_PUBLIQUE_LICENCES = "MlQejdqWEbQlXlkZ+aXc+wck1X08nI0Wtyw+dEDj5sM="


def _b64url(texte):
    import base64
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def verifier_licence():
    """Lit le jeton copié sur la clé par l'application Windows. Renvoie (valable, texte)."""
    import base64
    import time
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        cle = Path(monter_cle())
        fichier = cle / "EvinTechGO" / "donnees" / "licence.jeton"
        if not fichier.exists():
            fichier = cle / "ventoy" / "evintechgo.jeton"  # clés préparées avant la bêta 13
        jeton = fichier.read_text().strip()
    except (Erreur, OSError):
        return False, "Aucune licence sur cette clé."
    try:
        a, b = jeton.split(".")
        charge = _b64url(a)
        Ed25519PublicKey.from_public_bytes(base64.b64decode(CLE_PUBLIQUE_LICENCES)).verify(_b64url(b), charge)
        c = json.loads(charge)
    except (ValueError, InvalidSignature):
        return False, "Licence de la clé invalide."
    if c.get("v") != 1 or c.get("produit") != "evintechgo":
        return False, "Licence de la clé invalide."
    if c.get("expire") and time.time() >= c["expire"]:
        return False, "Essai terminé." if c.get("offre") == "essai" else "Licence expirée."
    if c.get("offre") not in ("pro", "atelier"):
        return False, ("Le système EvinTechGO fait partie des licences Pro et Atelier ; la licence de cette clé est "
                       "Essentiel. Activez une clé Pro ou Atelier dans l'application EvinTechGO sous Windows.")
    return True, "Licence Atelier" if c.get("offre") == "atelier" else "Licence Pro"


# Comptes Windows : mot de passe oublié (chntpw)

@dataclass
class Compte:
    rid: str
    nom: str
    admin: bool
    bloque: bool
    microsoft: str  # adresse du compte Microsoft lié, vide pour un compte local


def comptes_windows(w: Windows):
    """Comptes du Windows, lus sur une copie de la base SAM (rien n'est modifié)."""
    sam = Path(w.racine) / "Windows/System32/config/SAM"
    copie = Path(tempfile.mkdtemp(prefix="evintechgo-")) / "SAM"
    shutil.copy(sam, copie)
    comptes = []
    for ligne in lancer(["chntpw", "-l", str(copie)], entree="q\n").splitlines():
        m = re.match(r"\|\s*([0-9a-fA-F]{3,8})\s*\|\s*(.+?)\s*\|\s*(ADMIN)?\s*\|\s*(.*?)\s*\|", ligne)
        if not m:
            continue
        rid = m.group(1).lower()
        cle = f"\\SAM\\Domains\\Account\\Users\\{int(rid, 16):08X}"
        try:
            microsoft = lancer(["hivexget", str(copie), cle, "InternetUserName"]).strip().replace("\x00", "")
        except Erreur:
            microsoft = ""
        comptes.append(Compte(rid, m.group(2), bool(m.group(3)), "lock" in m.group(4) or "dis" in m.group(4), microsoft))
    shutil.rmtree(copie.parent, ignore_errors=True)
    return comptes


def reinitialiser_compte(w: Windows, compte: Compte, effacer_mdp=True):
    """Efface le mot de passe (compte local) et débloque le compte. Sauvegarde la base SAM d'origine à côté."""
    sam = Path(w.racine) / "Windows/System32/config/SAM"
    sauvegarde = sam.with_name(f"SAM.evintechgo-{time.strftime('%Y%m%d-%H%M%S')}")
    lancer(["cp", "-p", str(sam), str(sauvegarde)], root=True)
    actions = ("1\n" if effacer_mdp else "") + "2\nq\ny\n"
    lancer(["chntpw", "-u", "0x" + compte.rid, str(sam)], root=True, entree=actions)
    return sauvegarde.name


# Démarrage en boucle après une mise à jour coupée

def debloquer_mises_a_jour(w: Windows):
    """Écarte les opérations de mise à jour en attente (pending.xml), cause fréquente des démarrages en boucle."""
    faits = []
    attente = Path(w.racine) / "Windows/WinSxS/pending.xml"
    if attente.exists():
        lancer(["mv", str(attente), str(attente) + f".evintechgo-{time.strftime('%Y%m%d-%H%M%S')}"], root=True)
        faits.append("mise à jour en attente écartée (pending.xml)")
    return faits


# Traces au Control Center (rapports scellés EVT-SCELLE-1)

SITE = "https://www.evintertech.com"


def _sceller(cle_publique: bytes, message: str) -> str:
    import base64
    import hashlib
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    secret = X25519PrivateKey.generate()
    ephemere = secret.public_key().public_bytes_raw()
    partage = secret.exchange(X25519PublicKey.from_public_bytes(cle_publique))
    cle = hashlib.sha512(b"EVT-SCELLE-1" + partage + ephemere + cle_publique).digest()[:32]
    chiffre = ChaCha20Poly1305(cle).encrypt(b"\0" * 12, message.encode("utf-8"), b"EVT-SCELLE-1")
    return base64.urlsafe_b64encode(ephemere + chiffre).decode().rstrip("=")


def _http_json(url, corps=None):
    import base64  # noqa: F401
    import urllib.request
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, headers={"Content-Type": "application/json",
                                                             "User-Agent": "EvinTechGO-systeme"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def envoyer_trace(contenu: dict, version: str):
    """Envoie une trace au Control Center ; sans Internet, elle attend sur la clé. Renvoie la référence ou None."""
    import base64
    attente = dossier_donnees() / "rapports-attente"
    attente.mkdir(exist_ok=True)
    f = attente / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    f.write_text(json.dumps({"version": version, "contenu": contenu}, ensure_ascii=False), encoding="utf-8")
    return envoyer_traces_en_attente()


def envoyer_traces_en_attente():
    import base64
    import urllib.error
    attente = dossier_donnees() / "rapports-attente"
    derniere = None
    for f in sorted(attente.glob("*.json")) if attente.is_dir() else []:
        try:
            cle = _http_json(f"{SITE}/api/licences/v1/cle-inscriptions")
            d = json.loads(f.read_text(encoding="utf-8"))
            paquet = _sceller(base64.b64decode(cle["cle"]), json.dumps(d["contenu"], ensure_ascii=False))
            r = _http_json(f"{SITE}/api/public/rapports",
                           {"slug": "evintechgo", "version": d["version"], "type": "autre", "paquet": paquet})
            derniere = r.get("reference", "envoyé")
            f.unlink()
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            return derniere
    return derniere
