"""Tests que la machine ne peut pas juger seule : l'écran, le clavier, le son, le micro,
la webcam et les ports USB. Le technicien regarde ou écoute, puis répond « fonctionne » ou « défaut »."""
import glob
import subprocess
import tempfile
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

OK, DEFAUT, ABSENT = "ok", "défaut", "absent"

COULEURS_ECRAN = [((0, 0, 0), "Noir : un point clair est un pixel bloqué allumé."),
                  ((1, 1, 1), "Blanc : un point sombre est un pixel mort ; regardez aussi les taches."),
                  ((1, 0, 0), "Rouge"), ((0, 1, 0), "Vert"), ((0, 0, 1), "Bleu"),
                  ((0.5, 0.5, 0.5), "Gris : bandes ou zones plus sombres = rétroéclairage fatigué.")]

# Disposition AZERTY : nom de la touche (keyval GTK) et texte affiché
CLAVIER = [
    [("Escape", "Échap"), ("F1", "F1"), ("F2", "F2"), ("F3", "F3"), ("F4", "F4"), ("F5", "F5"), ("F6", "F6"),
     ("F7", "F7"), ("F8", "F8"), ("F9", "F9"), ("F10", "F10"), ("F11", "F11"), ("F12", "F12"), ("Delete", "Suppr")],
    [("twosuperior", "²"), ("ampersand", "&"), ("eacute", "é"), ("quotedbl", "\""), ("apostrophe", "'"),
     ("parenleft", "("), ("minus", "-"), ("egrave", "è"), ("underscore", "_"), ("ccedilla", "ç"),
     ("agrave", "à"), ("parenright", ")"), ("equal", "="), ("BackSpace", "⌫")],
    [("Tab", "Tab"), ("a", "A"), ("z", "Z"), ("e", "E"), ("r", "R"), ("t", "T"), ("y", "Y"), ("u", "U"),
     ("i", "I"), ("o", "O"), ("p", "P"), ("dead_circumflex", "^"), ("dollar", "$"), ("Return", "Entrée")],
    [("Caps_Lock", "Maj verr"), ("q", "Q"), ("s", "S"), ("d", "D"), ("f", "F"), ("g", "G"), ("h", "H"),
     ("j", "J"), ("k", "K"), ("l", "L"), ("m", "M"), ("ugrave", "ù"), ("asterisk", "*")],
    [("Shift_L", "Maj"), ("less", "<"), ("w", "W"), ("x", "X"), ("c", "C"), ("v", "V"), ("b", "B"),
     ("n", "N"), ("comma", ","), ("semicolon", ";"), ("colon", ":"), ("exclam", "!"), ("Shift_R", "Maj")],
    [("Control_L", "Ctrl"), ("Super_L", "Win"), ("Alt_L", "Alt"), ("space", "Espace"), ("ISO_Level3_Shift", "Alt Gr"),
     ("Control_R", "Ctrl"), ("Left", "←"), ("Up", "↑"), ("Down", "↓"), ("Right", "→")],
]
# Même touche, autre keyval selon Maj ou Alt Gr
EQUIVALENTS = {"1": "ampersand", "2": "eacute", "3": "quotedbl", "4": "apostrophe", "5": "parenleft",
               "6": "minus", "7": "egrave", "8": "underscore", "9": "ccedilla", "0": "agrave",
               "degree": "parenright", "plus": "equal", "dead_diaeresis": "dead_circumflex",
               "sterling": "dollar", "percent": "ugrave", "mu": "asterisk", "greater": "less",
               "question": "comma", "period": "semicolon", "slash": "colon", "section": "exclam",
               "ISO_Left_Tab": "Tab", "KP_Delete": "Delete"}


def _verdict(parent, titre, question, rappel):
    """Demande au technicien ce qu'il a constaté ; rappel(etat) reçoit OK ou DEFAUT."""
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.NONE, text=titre)
    d.format_secondary_text(question)
    d.add_button("Défaut constaté", 2)
    d.add_button("Tout fonctionne", 1)
    reponse = d.run()
    d.destroy()
    rappel(OK if reponse == 1 else DEFAUT)


def tester_ecran(parent, rappel):
    fen = Gtk.Window()
    fen.fullscreen()
    zone = Gtk.DrawingArea()
    fen.add(zone)
    etat = {"i": 0}

    def dessiner(_z, cr):
        (r, v, b), texte = COULEURS_ECRAN[etat["i"]]
        cr.set_source_rgb(r, v, b)
        cr.paint()
        cr.set_source_rgb(*((0.4, 0.4, 0.4) if (r + v + b) > 1.5 else (0.75, 0.75, 0.75)))
        cr.select_font_face("DejaVu Sans")
        cr.set_font_size(15)
        cr.move_to(24, 36)
        cr.show_text(f"{etat['i'] + 1}/{len(COULEURS_ECRAN)} · {texte}  —  clic ou Espace : suivant, Échap : fin")
        return False

    def suivant(*_):
        etat["i"] += 1
        if etat["i"] >= len(COULEURS_ECRAN):
            fen.destroy()
            _verdict(parent, "Test de l'écran", "Avez-vous vu des points, des taches, des bandes ou des couleurs fausses ?\n"
                     "« Défaut constaté » si oui.", rappel)
        else:
            zone.queue_draw()
        return True

    def touche(_f, ev):
        if ev.keyval == Gdk.KEY_Escape:
            etat["i"] = len(COULEURS_ECRAN) - 1
        suivant()
        return True

    zone.connect("draw", dessiner)
    fen.connect("button-press-event", suivant)
    fen.connect("key-press-event", touche)
    fen.show_all()


def tester_clavier(parent, rappel):
    fen = Gtk.Window(title="Test du clavier", transient_for=parent, modal=True)
    fen.set_default_size(900, 380)
    boite = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=18)
    fen.add(boite)
    boite.pack_start(Gtk.Label(label="Appuyez sur chaque touche : elle passe au vert. Une touche qui ne s'allume pas est en panne.",
                               xalign=0), False, False, 4)
    touches = {}
    for rangee in CLAVIER:
        ligne = Gtk.Box(spacing=5)
        for nom, texte in rangee:
            cadre = Gtk.Label(label=texte)
            cadre.get_style_context().add_class("touche")
            cadre.set_size_request(250 if nom == "space" else 54, 40)
            ligne.pack_start(cadre, False, False, 0)
            touches[nom] = cadre
        boite.pack_start(ligne, False, False, 0)
    compte = Gtk.Label(xalign=0)
    boite.pack_start(compte, False, False, 6)
    fin = Gtk.Button(label="Terminer le test")
    boite.pack_end(fin, False, False, 0)
    vues = set()

    def appui(_f, ev):
        nom = Gdk.keyval_name(ev.keyval) or ""
        nom = EQUIVALENTS.get(nom, nom)
        nom = nom.lower() if len(nom) == 1 else nom
        if nom in touches and nom not in vues:
            vues.add(nom)
            touches[nom].get_style_context().add_class("touche-ok")
        compte.set_text(f"{len(vues)} touches sur {len(touches)} testées.")
        return True  # rien ne part ailleurs, même Échap ou Entrée

    def terminer(*_):
        manquantes = [t for n, t in ((n, t) for r in CLAVIER for n, t in r) if n not in vues]
        fen.destroy()
        texte = ("Toutes les touches ont répondu." if not manquantes else
                 "Touches jamais allumées : " + " ".join(manquantes) + "\n(certaines n'existent pas sur tous les claviers).")
        _verdict(parent, "Test du clavier", texte + "\nLe clavier fonctionne-t-il ?", rappel)

    fen.connect("key-press-event", appui)
    fin.connect("clicked", terminer)
    fen.show_all()
    compte.set_text(f"0 touche sur {len(touches)} testées.")


def _lancer(cmd, delai=30):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=delai).returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def tester_son(parent, rappel):
    """Voix « avant gauche » puis « avant droit » : on vérifie les deux haut-parleurs."""
    def jouer():
        _lancer(["speaker-test", "-t", "wav", "-c", "2", "-l", "1"], 30)
        GLib.idle_add(lambda: _verdict(parent, "Test des haut-parleurs",
                                       "Avez-vous entendu une voix à gauche, puis à droite, sans grésillement ?", rappel))
    import threading
    threading.Thread(target=jouer, daemon=True).start()


def tester_micro(parent, rappel):
    """Enregistre 4 secondes puis les rejoue."""
    fichier = Path(tempfile.gettempdir()) / "evintechgo-micro.wav"
    info = Gtk.MessageDialog(transient_for=parent, modal=False, message_type=Gtk.MessageType.INFO,
                             buttons=Gtk.ButtonsType.NONE, text="Parlez maintenant : 4 secondes d'enregistrement…")
    info.show()

    def faire():
        enregistre = _lancer(["arecord", "-d", "4", "-f", "cd", str(fichier)], 15)
        GLib.idle_add(info.destroy)
        if not enregistre:
            GLib.idle_add(lambda: rappel(ABSENT))
            return
        _lancer(["aplay", str(fichier)], 15)
        GLib.idle_add(lambda: _verdict(parent, "Test du micro", "Avez-vous entendu votre voix rejouée clairement ?", rappel))
    import threading
    threading.Thread(target=faire, daemon=True).start()


def tester_webcam(parent, rappel):
    cameras = sorted(glob.glob("/dev/video*"))
    if not cameras:
        rappel(ABSENT)
        return
    photo = Path(tempfile.gettempdir()) / "evintechgo-webcam.jpg"
    if not _lancer(["fswebcam", "-d", cameras[0], "-r", "640x480", "--no-banner", "-S", "15", str(photo)], 30) \
            or not photo.exists():
        rappel(DEFAUT)
        return
    d = Gtk.Dialog(title="Test de la webcam", transient_for=parent, modal=True)
    d.get_content_area().add(Gtk.Image.new_from_pixbuf(
        GdkPixbuf.Pixbuf.new_from_file_at_scale(str(photo), 640, 480, True)))
    d.add_button("Défaut constaté", 2)
    d.add_button("Image correcte", 1)
    d.show_all()
    reponse = d.run()
    d.destroy()
    rappel(OK if reponse == 1 else DEFAUT)


def tester_usb(parent, rappel):
    fen = Gtk.Window(title="Test des ports USB", transient_for=parent, modal=True)
    fen.set_default_size(720, 460)
    boite = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18)
    fen.add(boite)
    boite.pack_start(Gtk.Label(label="Branchez une clé ou une souris dans chaque port, l'un après l'autre : "
                                     "un nouvel appareil doit apparaître ci-dessous à chaque fois.",
                               xalign=0, wrap=True), False, False, 0)
    texte = Gtk.TextView(editable=False, monospace=True)
    defile = Gtk.ScrolledWindow()
    defile.add(texte)
    boite.pack_start(defile, True, True, 0)
    fin = Gtk.Button(label="Terminer le test")
    boite.pack_end(fin, False, False, 0)
    actif = {"oui": True}

    def relire():
        if not actif["oui"]:
            return False
        try:
            sortie = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5).stdout
        except (FileNotFoundError, subprocess.TimeoutExpired):
            sortie = "lsusb indisponible"
        lignes = [l for l in sortie.splitlines() if "root hub" not in l.lower()]
        texte.get_buffer().set_text("\n".join(lignes) or "Aucun appareil USB branché.")
        return True

    def terminer(*_):
        actif["oui"] = False
        fen.destroy()
        _verdict(parent, "Test des ports USB", "Chaque port a-t-il reconnu l'appareil branché ?", rappel)

    fin.connect("clicked", terminer)
    GLib.timeout_add(1000, relire)
    relire()
    fen.show_all()


TESTS = [
    ("Écran", "Couleurs plein écran : pixels morts, taches, bandes", tester_ecran),
    ("Clavier", "Chaque touche s'allume quand on l'appuie", tester_clavier),
    ("Haut-parleurs", "Voix à gauche puis à droite", tester_son),
    ("Micro", "4 secondes enregistrées puis rejouées", tester_micro),
    ("Webcam", "Une photo prise et affichée", tester_webcam),
    ("Ports USB", "Chaque port reconnaît un appareil", tester_usb),
]
