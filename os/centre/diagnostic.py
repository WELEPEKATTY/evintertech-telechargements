"""Diagnostic complet du matériel : chaque composant est testé, reçoit un verdict,
et le technicien sait quoi faire (réglage, nettoyage, remplacement pas à pas).

Le système démarre depuis la clé : le diagnostic marche aussi sur un PC sans disque
ou dont Windows ne démarre plus.
"""
import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import systeme as sy

OK, ATTENTION, PANNE, ABSENT = "ok", "attention", "panne", "absent"
LIBELLES = {OK: "Bon état", ATTENTION: "À surveiller", PANNE: "En panne", ABSENT: "Non détecté"}


@dataclass
class Composant:
    nom: str                      # « Disque 1 », « Mémoire vive »…
    modele: str = ""
    etat: str = OK
    mesures: list = field(default_factory=list)   # constats chiffrés
    cause: str = ""               # ce qui ne va pas, en une phrase
    actions: list = field(default_factory=list)   # quoi faire, dans l'ordre


def _essai(cmd, root=False, delai=60):
    try:
        return sy.lancer(cmd, root=root, delai=delai)
    except (sy.Erreur, FileNotFoundError, subprocess.TimeoutExpired):
        return ""


def _lire(chemin):
    try:
        return Path(chemin).read_text().strip()
    except OSError:
        return ""


def _pire(*etats):
    ordre = [OK, ATTENTION, ABSENT, PANNE]
    return max(etats, key=ordre.index)


# Procédures de remplacement, communes à tous les composants

AVANT_OUVERTURE = [
    "Sauvegardez les données (page Données) si le disque est encore lisible.",
    "Éteignez le PC, débranchez le chargeur et, sur un portable, la batterie si elle est amovible.",
    "Touchez une partie métallique pour décharger l'électricité statique avant de toucher les composants.",
    "Cherchez « manuel de service » suivi du modèle exact du PC sur le site du fabricant : "
    "il montre les vis et l'emplacement de chaque pièce.",
]


def _procedure(piece, etapes):
    return AVANT_OUVERTURE + [f"{piece} :"] + [f"  {e}" for e in etapes]


# Machine et BIOS

def tester_machine():
    def dmi(champ):
        return _essai(["dmidecode", "-s", champ], root=True).strip()
    c = Composant("Carte mère et BIOS", f"{dmi('system-manufacturer')} {dmi('system-product-name')}".strip())
    date = dmi("bios-release-date")
    for libelle, valeur in (("Carte mère", f"{dmi('baseboard-manufacturer')} {dmi('baseboard-product-name')}".strip()),
                            ("BIOS", f"{dmi('bios-vendor')} {dmi('bios-version')}".strip() + (f" du {date}" if date else "")),
                            ("Numéro de série", dmi("system-serial-number"))):
        if valeur:
            c.mesures.append(f"{libelle} : {valeur}")
    annee = re.search(r"(\d{4})$", date)
    if annee and time.localtime().tm_year - int(annee.group(1)) >= 6:
        c.etat = ATTENTION
        c.cause = f"BIOS de {annee.group(1)} : les mises à jour corrigent souvent démarrages et compatibilité."
        c.actions = ["Téléchargez le dernier BIOS sur le site du fabricant (page support du modèle).",
                     "Installez-le depuis Windows ou une clé, PC branché sur secteur, sans jamais couper le courant."]
    erreurs = _essai(["sh", "-c", "journalctl -k -b --no-pager | grep -Ei 'mce|machine check|hardware error' | tail -n 5"],
                     root=True).strip()
    if erreurs:
        c.etat = PANNE
        c.cause = "Le processeur ou la carte mère signale des erreurs matérielles."
        c.mesures.append("Erreurs : " + erreurs.replace("\n", " | ")[:300])
        c.actions = ["Retirez toute carte ou barrette ajoutée récemment et relancez le diagnostic.",
                     "Si les erreurs restent : faites tester le processeur puis la carte mère par échange de pièce."]
    return [c]


# Processeur et refroidissement

def _temperatures():
    """Températures en °C par capteur (lm-sensors, sinon zones thermiques du noyau)."""
    sortie = _essai(["sensors", "-j"])
    temps = {}
    try:
        for puce, valeurs in json.loads(sortie or "{}").items():
            for nom, v in valeurs.items():
                if isinstance(v, dict):
                    for cle, x in v.items():
                        if cle.startswith("temp") and cle.endswith("_input"):
                            temps[f"{puce} {nom}"] = float(x)
    except (ValueError, AttributeError):
        pass
    if not temps:
        for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
            t = _lire(zone / "temp")
            if t.isdigit():
                temps[_lire(zone / "type") or zone.name] = int(t) / 1000
    return temps


def _ventilateurs():
    sortie = _essai(["sensors", "-j"])
    vents = {}
    try:
        for puce, valeurs in json.loads(sortie or "{}").items():
            for nom, v in valeurs.items():
                if isinstance(v, dict):
                    for cle, x in v.items():
                        if cle.startswith("fan") and cle.endswith("_input"):
                            vents[f"{puce} {nom}"] = int(x)
    except (ValueError, AttributeError):
        pass
    return vents


def tester_processeur(complet):
    modele = _essai(["sh", "-c", "lscpu | sed -n 's/^Model name:[[:space:]]*//p'"]).strip()
    coeurs = _essai(["nproc"]).strip()
    c = Composant("Processeur et refroidissement", modele, mesures=[f"{coeurs} cœurs logiques"])
    repos = max(_temperatures().values(), default=None)
    if repos is not None:
        c.mesures.append(f"Température au repos : {repos:.0f} °C")
    pic = repos
    if complet and shutil_which("stress-ng"):
        proc = subprocess.Popen(["stress-ng", "--cpu", "0", "--timeout", "45s", "--quiet"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        debut = time.time()
        while proc.poll() is None:
            t = max(_temperatures().values(), default=None)
            if t is not None:
                pic = max(pic or 0, t)
                if t >= 98:  # on n'insiste pas : le PC chaufferait jusqu'à s'éteindre
                    proc.terminate()
                    break
            if time.time() - debut > 60:
                proc.terminate()
            time.sleep(2)
        if pic is not None:
            c.mesures.append(f"Température en pleine charge (45 s) : {pic:.0f} °C")
    vents = _ventilateurs()
    for nom, tours in vents.items():
        c.mesures.append(f"Ventilateur {nom} : {tours} tr/min")
    arrete = any(t == 0 for t in vents.values())
    if pic is not None and pic >= 95:
        c.etat = PANNE
        c.cause = f"Le processeur monte à {pic:.0f} °C : le refroidissement ne suit plus (le PC ralentit ou s'éteint)."
        c.actions = _procedure("Nettoyer et changer la pâte thermique", [
            "Soufflez la poussière des grilles et du ventilateur à l'air sec, ventilateur bloqué avec un doigt.",
            "Démontez le radiateur du processeur, nettoyez l'ancienne pâte à l'alcool isopropylique.",
            "Mettez une goutte de pâte thermique neuve (taille d'un petit pois) et remontez le radiateur.",
            "Si un ventilateur reste à l'arrêt ou grince : remplacez-le (même référence, notée dessus).",
            "Relancez le diagnostic complet pour vérifier la température."])
    elif arrete or (pic is not None and pic >= 85):
        c.etat = ATTENTION
        c.cause = ("Un ventilateur ne tourne pas." if arrete
                   else f"Le processeur chauffe beaucoup en charge ({pic:.0f} °C).")
        c.actions = ["Nettoyez les grilles et le ventilateur ; changez la pâte thermique si le PC a plus de 3 ans.",
                     "Vérifiez que le ventilateur est branché sur la carte mère."]
    return [c]


def shutil_which(nom):
    import shutil
    return shutil.which(nom)


# Mémoire vive

def tester_memoire(complet):
    total = int(_lire("/proc/meminfo").split()[1]) // 1024 if _lire("/proc/meminfo") else 0
    c = Composant("Mémoire vive", f"{total / 1024:.1f} Go utilisables")
    barrettes = _essai(["dmidecode", "-t", "17"], root=True)
    for bloc in barrettes.split("Memory Device")[1:]:
        champ = lambda n: (re.search(rf"^\s*{n}:\s*(.+)$", bloc, re.M) or [None, ""])[1].strip()
        taille, emplacement = champ("Size"), champ("Locator")
        if taille and "No Module" not in taille:
            c.mesures.append(f"Emplacement {emplacement} : {taille} {champ('Type')} {champ('Speed')} "
                             f"{champ('Manufacturer')} {champ('Part Number')}".rstrip())
        elif emplacement:
            c.mesures.append(f"Emplacement {emplacement} : vide")
    if complet and shutil_which("memtester"):
        libre = int(re.search(r"MemAvailable:\s+(\d+)", _lire("/proc/meminfo")).group(1)) // 1024
        taille = max(64, min(256, libre // 4))
        sortie = _essai(["memtester", f"{taille}M", "1"], root=True, delai=900)
        if not sortie:
            c.mesures.append("Test d'écriture et relecture : non réalisé")
        elif "FAILURE" in sortie:
            c.etat = PANNE
            c.cause = "Des cases mémoire renvoient de fausses valeurs : une barrette est défectueuse."
            c.actions = _procedure("Trouver et remplacer la barrette en panne", [
                "Laissez une seule barrette, démarrez sur la clé et relancez le diagnostic complet.",
                "Recommencez avec chaque barrette : celle qui provoque l'erreur est à remplacer.",
                "Achetez la même référence (type, vitesse et format notés ci-dessus).",
                "Si toutes échouent dans un même emplacement : c'est l'emplacement de la carte mère."])
        else:
            c.mesures.append(f"Test d'écriture et relecture sur {taille} Mo : aucune erreur")
    if c.etat == OK:
        c.actions = ["Pour un test de toute la mémoire, démarrez sur Memtest86+ depuis le menu de la clé (30 min à 2 h)."]
    return [c]


# Disques

def tester_disques(complet):
    internes = [d for d in sy.lister_disques() if not d.est_cle]
    if not internes:
        return [Composant("Disque interne", etat=ABSENT,
                          cause="Aucun disque interne détecté : Windows ne peut pas démarrer.",
                          actions=["Entrez dans le BIOS et regardez si le disque y apparaît.",
                                   "Absent du BIOS : rebranchez la nappe ou réinsérez le SSD M.2, puis réessayez.",
                                   "Toujours absent : le disque est mort ; remplacez-le puis réinstallez Windows "
                                   "depuis la partie Systèmes de la clé.",
                                   "Présent dans le BIOS mais pas ici : passez le mode SATA de « RAID/RST » à « AHCI » "
                                   "(seulement pour réinstaller ; un Windows existant ne redémarrerait plus)."])]
    resultats = []
    for n, d in enumerate(internes, 1):
        c = Composant(f"Disque {n} ({d.chemin})", f"{d.modele} · {sy.taille_texte(d.taille)} · {d.transport or '?'}")
        brut = _essai(["smartctl", "-a", "-j", d.chemin], root=True, delai=60)
        try:
            s = json.loads(brut) if brut else {}
        except ValueError:
            s = {}
        sain = (s.get("smart_status") or {}).get("passed")
        heures = (s.get("power_on_time") or {}).get("hours")
        temp = (s.get("temperature") or {}).get("current")
        if heures is not None:
            c.mesures.append(f"Heures d'utilisation : {heures}")
        if temp is not None:
            c.mesures.append(f"Température : {temp} °C")
        attributs = {a["id"]: a["raw"]["value"] for a in (s.get("ata_smart_attributes") or {}).get("table", [])}
        realloues, attente, illisibles = attributs.get(5, 0), attributs.get(197, 0), attributs.get(198, 0)
        nvme = s.get("nvme_smart_health_information_log") or {}
        usure = nvme.get("percentage_used")
        erreurs_media = nvme.get("media_errors", 0)
        if attributs:
            c.mesures.append(f"Secteurs remplacés : {realloues} · en attente : {attente} · illisibles : {illisibles}")
        if usure is not None:
            c.mesures.append(f"Usure du SSD : {usure} % · erreurs de lecture : {erreurs_media}")
        if not s:
            c.etat = ATTENTION
            c.cause = "Le disque ne donne pas son état de santé (adaptateur USB, contrôleur RAID ou disque virtuel)."
            c.actions = ["Branchez-le directement sur la carte mère (sans adaptateur USB) et relancez le diagnostic.",
                         "Sinon, testez-le avec l'outil gratuit de son fabricant."]
        if sain is False or illisibles > 0 or attente > 0 or erreurs_media > 0 or (usure or 0) >= 100:
            c.etat = PANNE
            c.cause = "Le disque perd des données : il va lâcher."
        elif realloues > 0 or (usure or 0) >= 80 or (temp or 0) >= 60:
            c.etat = ATTENTION
            c.cause = ("Le disque a déjà remplacé des secteurs abîmés." if realloues
                       else "Le SSD approche de sa fin de vie." if (usure or 0) >= 80
                       else f"Le disque chauffe ({temp} °C).")
        if complet:
            debit = _essai(["hdparm", "-t", d.chemin], root=True, delai=90)
            m = re.search(r"=\s*([\d.,]+)\s*(MB|GB)/sec", debit)
            if m:
                v = float(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "GB" else 1)
                c.mesures.append(f"Vitesse de lecture : {v:.0f} Mo/s")
                if v < 40 and "nvme" not in d.chemin:
                    c.etat = _pire(c.etat, ATTENTION)
                    c.cause = c.cause or "Lecture très lente : disque fatigué ou câble abîmé."
        format_ = ("SSD M.2 NVMe (format 2280 le plus souvent)" if "nvme" in d.chemin
                   else "disque 2,5 pouces SATA (portable) ou 3,5 pouces (PC de bureau)")
        if c.etat == PANNE:
            c.actions = _procedure("Remplacer le disque", [
                "Copiez tout de suite les fichiers importants (page Données) : chaque démarrage peut l'aggraver.",
                f"Achetez un {format_} ; un SSD rend un vieux PC bien plus rapide.",
                "Retirez le capot, dévissez le disque, remplacez-le, remontez.",
                "Réinstallez Windows depuis la partie Systèmes de la clé EvinTechGO."])
        elif c.etat == ATTENTION and not c.actions:
            c.actions = ["Faites une sauvegarde complète maintenant (page Données ou Sauvegarde sous Windows).",
                         f"Prévoyez son remplacement par un {format_} et relancez ce diagnostic dans un mois."]
        resultats.append(c)
    return resultats


# Batterie et alimentation

def tester_batterie():
    batteries = list(Path("/sys/class/power_supply").glob("BAT*"))
    portable = _essai(["dmidecode", "-s", "chassis-type"], root=True).strip().lower() in (
        "notebook", "laptop", "portable", "sub notebook", "convertible", "detachable")
    if not batteries:
        if portable:
            return [Composant("Batterie", etat=ABSENT, cause="Portable sans batterie détectée.",
                              actions=["Vérifiez qu'elle est bien enclenchée ou que sa nappe est branchée.",
                                       "Sinon elle est morte : commandez la référence écrite sur la batterie."])]
        return []
    resultats = []
    for bat in batteries:
        plein = _lire(bat / "energy_full") or _lire(bat / "charge_full")
        neuf = _lire(bat / "energy_full_design") or _lire(bat / "charge_full_design")
        c = Composant(f"Batterie {bat.name}", f"{_lire(bat / 'manufacturer')} {_lire(bat / 'model_name')}".strip())
        cycles = _lire(bat / "cycle_count")
        if cycles and cycles != "0":
            c.mesures.append(f"Cycles de charge : {cycles}")
        c.mesures.append(f"État : {_lire(bat / 'status')}, charge {_lire(bat / 'capacity')} %")
        if plein.isdigit() and neuf.isdigit() and int(neuf):
            reste = int(plein) * 100 // int(neuf)
            c.mesures.append(f"Capacité restante : {reste} % de l'origine")
            if reste < 40:
                c.etat, c.cause = PANNE, f"La batterie ne garde que {reste} % de sa capacité."
            elif reste < 65:
                c.etat, c.cause = ATTENTION, f"Batterie usée ({reste} % de sa capacité)."
        if c.etat != OK:
            c.actions = _procedure("Remplacer la batterie", [
                "Relevez la référence imprimée sur la batterie (ou dans le manuel de service).",
                "Débranchez sa nappe de la carte mère, dévissez-la, mettez la neuve, rebranchez.",
                "Faites une charge complète avant la première utilisation."])
        resultats.append(c)
    return resultats


# Graphique, réseau, son, périphériques

def tester_cartes():
    resultats = []
    pci = _essai(["lspci", "-k"])
    blocs = re.split(r"\n(?=\S)", pci)
    gpus = [b for b in blocs if re.search(r"VGA|3D controller|Display controller", b)]
    for g in gpus:
        nom = g.splitlines()[0].split(": ", 1)[-1]
        pilote = re.search(r"Kernel driver in use:\s*(\S+)", g)
        c = Composant("Carte graphique", nom)
        if pilote:
            c.mesures.append(f"Pilote actif : {pilote.group(1)}")
        else:
            c.etat = ATTENTION
            c.cause = "Aucun pilote ne prend en charge cette carte graphique."
            c.actions = ["Sous Windows, installez le pilote du fabricant (Intel, AMD ou NVIDIA).",
                         "Écran noir ou rayures à l'image : testez un écran externe ; si le défaut y est aussi, "
                         "c'est la carte graphique, sinon l'écran ou sa nappe."]
        resultats.append(c)
    if not gpus:
        resultats.append(Composant("Carte graphique", etat=ABSENT, cause="Aucune carte graphique vue."))
    reseau = [b for b in blocs if re.search(r"Ethernet controller|Network controller", b)]
    firmware = _essai(["sh", "-c", "journalctl -k -b --no-pager | grep -i 'firmware' | grep -Ei 'fail|missing' | tail -n 3"],
                      root=True).strip()
    for r in reseau:
        nom = r.splitlines()[0].split(": ", 1)[-1]
        sans_fil = "Network controller" in r
        c = Composant("Wi-Fi" if sans_fil else "Réseau filaire", nom)
        if not re.search(r"Kernel driver in use", r):
            c.etat = ATTENTION
            c.cause = "La carte réseau n'a pas de pilote ici."
            c.actions = ["Utilisez le câble ou un adaptateur Wi-Fi USB pour Internet.",
                         "Sous Windows, installez le pilote du fabricant du PC."]
        elif sans_fil and firmware:
            c.etat = ATTENTION
            c.cause = "Le micrologiciel du Wi-Fi n'a pas pu se charger."
            c.mesures.append(firmware.splitlines()[-1][:160])
        resultats.append(c)
    son = _essai(["aplay", "-l"])
    c = Composant("Son", "")
    if "card" in son:
        c.mesures = [l.split(":", 1)[-1].strip() for l in son.splitlines() if l.startswith("card")][:3]
    else:
        c.etat = ATTENTION
        c.cause = "Aucune carte son détectée."
        c.actions = ["Vérifiez dans le BIOS que l'audio intégré est activé."]
    resultats.append(c)
    entrees = _essai(["xinput", "list", "--name-only"])
    if entrees:
        c = Composant("Clavier, souris et pavé tactile", "")
        c.mesures = [l for l in entrees.splitlines() if not l.lower().startswith(("virtual", "power", "sleep", "video bus"))][:6]
        if not any(re.search(r"touchpad|synaptics|elan|alps", l, re.I) for l in entrees.splitlines()) \
                and any(b.name.startswith("BAT") for b in Path("/sys/class/power_supply").glob("*")):
            c.etat = ATTENTION
            c.cause = "Portable sans pavé tactile détecté : il est désactivé (touche Fn) ou sa nappe est débranchée."
            c.actions = ["Essayez la touche Fn qui porte un dessin de pavé tactile.",
                         "Sinon, ouvrez le PC et rebranchez la nappe du pavé tactile sur la carte mère."]
        resultats.append(c)
    return resultats


# Erreurs des disques vues par le système

def erreurs_noyau():
    texte = _essai(["sh", "-c", "journalctl -k -b --no-pager | grep -Ei "
                    "'I/O error|ata[0-9.]*: .*(failed|error)|nvme.*(timeout|reset)|EXT4-fs error' | tail -n 5"],
                   root=True).strip()
    if not texte:
        return []
    return [Composant("Liaisons des disques", etat=ATTENTION,
                      cause="Le système a vu des erreurs de communication avec un disque.",
                      mesures=[l[:180] for l in texte.splitlines()],
                      actions=["Rebranchez ou changez le câble SATA (PC de bureau) ou réinsérez le SSD M.2.",
                               "Si le disque est aussi signalé ci-dessus, remplacez-le."])]


# Rapport

ETAPES = [
    ("Carte mère et BIOS", lambda c: tester_machine()),
    ("Processeur", tester_processeur),
    ("Mémoire", tester_memoire),
    ("Disques", tester_disques),
    ("Batterie", lambda c: tester_batterie()),
    ("Cartes et périphériques", lambda c: tester_cartes()),
    ("Erreurs du système", lambda c: erreurs_noyau()),
]


def diagnostiquer(complet=True, avancement=None):
    """Lance tous les tests ; avancement(texte) est appelé avant chaque étape."""
    resultats = []
    for nom, test in ETAPES:
        if avancement:
            avancement(f"{nom}…")
        try:
            resultats += test(complet)
        except Exception as e:  # un test qui casse ne doit pas empêcher les autres
            resultats.append(Composant(nom, etat=ATTENTION, cause=f"Test interrompu : {e}"))
    return resultats


def conclusion(resultats):
    pannes = [r for r in resultats if r.etat in (PANNE, ABSENT)]
    alertes = [r for r in resultats if r.etat == ATTENTION]
    if pannes:
        return PANNE, "Pièce à réparer ou remplacer : " + ", ".join(r.nom for r in pannes) + "."
    if alertes:
        return ATTENTION, "Le PC fonctionne. À surveiller : " + ", ".join(r.nom for r in alertes) + "."
    return OK, "Aucune panne matérielle trouvée : si le PC a un problème, il vient du logiciel (Windows, pilotes)."


def texte_rapport(resultats, version):
    etat, phrase = conclusion(resultats)
    lignes = [f"EvinTechGO {version} · diagnostic du {time.strftime('%d/%m/%Y à %H:%M')}", "",
              f"CONCLUSION : {phrase}", ""]
    for r in resultats:
        lignes.append(f"[{LIBELLES[r.etat].upper()}] {r.nom}" + (f" · {r.modele}" if r.modele else ""))
        lignes += [f"    {m}" for m in r.mesures]
        if r.cause:
            lignes.append(f"    Problème : {r.cause}")
        for a in r.actions:
            lignes.append(f"    → {a}")
        lignes.append("")
    return "\n".join(lignes)
