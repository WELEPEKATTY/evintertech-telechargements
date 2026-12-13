"""Systèmes téléchargeables depuis les sites officiels de leurs éditeurs (même liste que l'application Windows)."""
import hashlib
import io
import re
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

AGENT = "EvinTechGO/1.0 (+https://www.evintertech.com)"


def lire(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def depuis_sommes(dossier, url_sommes, motif):
    for ligne in lire(url_sommes).splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(" + motif + r")\s*$", ligne.strip())
        if m:
            return dossier + m.group(2), m.group(1)
    raise RuntimeError("Image introuvable dans les empreintes officielles.")


def ubuntu():
    page = lire("https://releases.ubuntu.com/")
    annees = [int(a) for a in re.findall(r'href="(\d\d)\.04/"', page) if int(a) % 2 == 0]
    if not annees:
        raise RuntimeError("Version LTS d'Ubuntu introuvable.")
    d = f"https://releases.ubuntu.com/{max(annees)}.04/"
    return depuis_sommes(d, d + "SHA256SUMS", r"ubuntu-[\d.]+-desktop-amd64\.iso")


def mint():
    racine = "https://mirrors.edge.kernel.org/linuxmint/stable/"
    versions = re.findall(r'href="(\d+(?:\.\d+)?)/"', lire(racine))
    if not versions:
        raise RuntimeError("Version de Linux Mint introuvable.")
    v = max(versions, key=lambda x: tuple(int(n) for n in x.split(".")))
    d = f"{racine}{v}/"
    return depuis_sommes(d, d + "sha256sum.txt", r"linuxmint-[\d.]+-cinnamon-64bit\.iso")


def debian():
    d = "https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/"
    return depuis_sommes(d, d + "SHA256SUMS", r"debian-[\d.]+-amd64-netinst\.iso")


def memtest():
    m = re.search(r"download/v([\d.]+)/mt86plus_[\d.]+_x86_64\.iso\.zip", lire("https://www.memtest.org/"))
    if not m:
        raise RuntimeError("Lien Memtest86+ introuvable.")
    d = f"https://www.memtest.org/download/v{m.group(1)}/"
    return depuis_sommes(d, d + "sha256sum.txt", r"mt86plus_[\d.]+_x86_64\.iso\.zip")


@dataclass
class Systeme:
    nom: str
    source: str
    dossier: str
    resoudre: Optional[Callable] = None
    page: Optional[str] = None
    archive: bool = False


SYSTEMES = [
    Systeme("Windows 11", "microsoft.com", "Systemes/Windows", page="https://www.microsoft.com/fr-fr/software-download/windows11"),
    Systeme("Windows 10", "microsoft.com", "Systemes/Windows", page="https://www.microsoft.com/fr-fr/software-download/windows10ISO"),
    Systeme("Ubuntu (dernière LTS, bureau)", "releases.ubuntu.com", "Systemes/Linux", ubuntu),
    Systeme("Linux Mint Cinnamon", "linuxmint.com · miroir kernel.org", "Systemes/Linux", mint),
    Systeme("Debian (installation réseau)", "cdimage.debian.org", "Systemes/Linux", debian),
    Systeme("Hiren's BootCD PE (dépannage Windows)", "hirensbootcd.org", "Systemes/Outils",
            lambda: ("https://www.hirensbootcd.org/files/HBCD_PE_x64.iso", None)),
    Systeme("Memtest86+ (test de la mémoire)", "memtest.org", "Systemes/Outils", memtest, archive=True),
]


def telecharger(s: Systeme, racine, journal, avance, arret):
    """Télécharge vers racine/dossier, reprend un .part existant, vérifie le SHA-256 officiel."""
    journal(f"{s.nom} : recherche de la dernière version sur {s.source}…")
    url, sha = s.resoudre()
    nom = url.rsplit("/", 1)[-1]
    dest = Path(racine) / s.dossier / nom
    dest.parent.mkdir(parents=True, exist_ok=True)
    partiel = dest.with_name(nom + ".part")
    deja = partiel.stat().st_size if partiel.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **({"Range": f"bytes={deja}-"} if deja else {})})
    journal(f"Téléchargement de {nom}…")
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 206:
            deja = 0
        total = deja + int(r.headers.get("Content-Length") or 0)
        with open(partiel, "ab" if deja else "wb") as f:
            fait = deja
            while True:
                if arret():
                    raise InterruptedError("Téléchargement arrêté ; il reprendra où il s'est arrêté.")
                bloc = r.read(1 << 20)
                if not bloc:
                    break
                f.write(bloc)
                fait += len(bloc)
                if total:
                    avance(fait / total)
    if sha:
        journal("Vérification de l'empreinte SHA-256 officielle…")
        h = hashlib.sha256()
        with open(partiel, "rb") as f:
            for bloc in iter(lambda: f.read(1 << 22), b""):
                h.update(bloc)
        if h.hexdigest().lower() != sha.lower():
            partiel.unlink()
            raise RuntimeError(f"{nom} : empreinte incorrecte, fichier supprimé.")
        journal("Empreinte conforme.")
    partiel.rename(dest)
    if s.archive:
        with zipfile.ZipFile(dest) as z:
            isos = [n for n in z.namelist() if n.lower().endswith(".iso")]
            for n in isos:
                (dest.parent / Path(n).name).write_bytes(z.read(n))
        dest.unlink()
        dest = dest.parent / Path(isos[0]).name
    return dest
