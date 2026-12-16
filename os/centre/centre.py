#!/usr/bin/python3
"""Centre EvinTechGO : l'interface d'EvinTechGO.

Démarre un PC sans système installé et permet de se connecter à Internet, formater les disques,
télécharger des systèmes, réparer un Windows qui ne démarre plus, récupérer des données et
diagnostiquer le matériel.
"""
import os
import re
import platform
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Gdk, GdkPixbuf, Pango  # noqa: E402

import catalogue  # noqa: E402
import diagnostic as dg  # noqa: E402
import tests_manuels as tm  # noqa: E402
import systeme as sy  # noqa: E402

PARTAGE = Path(os.environ.get("EVINTECHGO_PARTAGE", "/usr/share/evintechgo"))
VERSION = (Path("/etc/evintechgo-version").read_text().strip()
           if Path("/etc/evintechgo-version").exists() else "dev")
MENTION = "Développé par EVINTERTECH — Wélépèlèh Digital Solutions & StevGInterInc"
SIMULATION = os.environ.get("EVINTECHGO_SIMULATION") == "1"

CSS = b"""
window, .fond { background-color: #07090E; color: #F5F7FF; font-family: "DejaVu Sans"; }
.entete { background-color: #0B0E14; border-bottom: 1px solid #262A33; padding: 8px 18px; }
.marque { color: #D4AF37; font-weight: bold; font-size: 15pt; }
.produit { font-size: 15pt; }
.gris { color: #9AA3B5; }
.or { color: #D4AF37; }
.alerte { color: #FF5A6E; }
.titre-page { color: #D4AF37; font-size: 20pt; font-weight: bold; }
.carte { background-color: #0F1218; border: 1px solid #262A33; border-radius: 10px; padding: 18px; }
.nom { font-weight: bold; font-size: 15pt; }
.sous-marque { color: #D4AF37; font-weight: bold; font-size: 8pt; }
.pastille { border: 1px solid #262A33; border-radius: 11px; padding: 2px 10px; color: #9AA3B5; font-size: 9pt; }
.pastille-ok { border-color: rgba(61,220,132,0.45); background-color: rgba(61,220,132,0.10); color: #3DDC84; }
.pastille-attn { border-color: rgba(255,162,58,0.45); background-color: rgba(255,162,58,0.10); color: #FFA23A; }
.pastille-panne { border-color: rgba(255,23,68,0.5); background-color: rgba(255,23,68,0.12); color: #FF4D6A; }
.verdict { font-size: 13pt; font-weight: bold; }
.touche { border: 1px solid #262A33; border-radius: 6px; background-color: #0F1218; color: #9AA3B5; }
.touche-ok { border-color: #3DDC84; background-color: rgba(61,220,132,0.18); color: #F5F7FF; }
.action { color: #D5DBE7; }
button.tuile { background-color: #0F1218; border-radius: 10px; padding: 16px 18px; }
button.tuile:hover { border-color: #D4AF37; background-color: #141821; }
.carte-titre { color: #D4AF37; font-weight: bold; font-size: 12pt; }
stacksidebar, stacksidebar list { background-color: #0B0E14; border-right: 1px solid #262A33; }
stacksidebar row { padding: 12px 18px; color: #C8D0E0; transition: background-color 200ms ease-out; }
stacksidebar row:selected { background-color: #1A1E27; color: #F5F7FF; font-weight: bold; border-left: 3px solid #D4AF37; }
button { background-image: none; background-color: #1B1F28; color: #F5F7FF; border: 1px solid #262A33;
         border-radius: 8px; padding: 8px 16px; transition: border-color 150ms ease-out, background-color 150ms ease-out; }
button:hover { border-color: #D4AF37; background-color: #222733; }
button.principal { background-color: #D4AF37; color: #101010; border-color: #D4AF37; font-weight: bold; }
button.principal:hover { background-color: #E2C25A; }
button.danger { border-color: #8A1A28; }
button:disabled { opacity: 0.45; }
entry, combobox button, spinbutton { background-color: #0B0E14; color: #F5F7FF; border: 1px solid #262A33; }
treeview.view, list, list row { background-color: #0B0E14; color: #F5F7FF; }
treeview.view:selected, list row:selected { background-color: #3A3115; color: #F5F7FF; }
.journal, .journal text { background-color: #05070B; color: #D5DBE7; font-family: "DejaVu Sans Mono"; font-size: 9pt; }
progressbar trough { background-color: #1B1F28; min-height: 6px; border: none; }
progressbar progress { background-color: #D4AF37; min-height: 6px; border: none; transition: all 300ms ease-out; }
.rouge { background-color: #CE1126; } .jaune { background-color: #FCD116; } .vert { background-color: #009460; }
.reflet { background-image: linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,0.55), rgba(255,255,255,0));
          animation: glisse 5s ease-in-out infinite; }
@keyframes glisse { from { margin-left: -240px; } to { margin-left: 2400px; } }
"""


ALERTE = re.compile(r"échec|impossible|attention|erreur|refus|n'a pas pu|introuvable|annulé", re.IGNORECASE)
REUSSITE = re.compile(r"\bprêt|vérifié|installé|copié|terminé|réussi|connecté|valable|active", re.IGNORECASE)


def niveau_ligne(texte):
    """Niveau d'une ligne du journal, comme dans la console du préparateur sous Windows."""
    if ALERTE.search(texte):
        return "attn", "ATTN"
    if REUSSITE.search(texte):
        return "ok", "OK"
    if texte.rstrip().endswith("…"):
        return "etape", "ÉTAPE"
    return "info", "INFO"


def etiquette(texte, *classes, xalign=0.0, wrap=True, select=False):
    l = Gtk.Label(label=texte, xalign=xalign)
    l.set_line_wrap(wrap)
    l.set_selectable(select)
    for c in classes:
        l.get_style_context().add_class(c)
    return l


def bouton(texte, action, *classes):
    b = Gtk.Button(label=texte)
    b.connect("clicked", lambda *_: action())
    for c in classes:
        b.get_style_context().add_class(c)
    return b


def carte(titre, *enfants, espacement=10):
    boite = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=espacement)
    boite.get_style_context().add_class("carte")
    if titre:
        boite.pack_start(etiquette(titre, "carte-titre"), False, False, 0)
    for e in enfants:
        boite.pack_start(e, False, False, 0)
    return boite


def rangee(*enfants):
    r = Gtk.Box(spacing=10)
    for e in enfants:
        r.pack_start(e, False, False, 0)
    return r


class LogoAnime(Gtk.DrawingArea):
    """Emblème EVINTERTECH entouré d'un fin anneau rouge, jaune, vert qui tourne :
    lentement quand le système attend, plus vite pendant une opération."""

    COULEURS = ((0.81, 0.07, 0.15), (0.99, 0.82, 0.09), (0.0, 0.58, 0.38))

    def __init__(self, fichier, taille=46, occupe=lambda: False):
        super().__init__()
        self.set_size_request(taille, taille)
        self._taille = taille
        self._occupe = occupe
        self._angle = 0.0
        self._image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(fichier), -1, taille - 10, True)
        self.connect("draw", self._dessiner)
        GLib.timeout_add(40, self._avancer)

    def _avancer(self):
        self._angle += 0.30 if self._occupe() else 0.02  # tours en 0,8 s ou en 12 s
        self.queue_draw()
        return True

    def _dessiner(self, _zone, cr):
        import math
        t = self._taille
        Gdk.cairo_set_source_pixbuf(cr, self._image, (t - self._image.get_width()) / 2,
                                    (t - self._image.get_height()) / 2)
        cr.paint()
        cr.set_line_width(1.5)
        rayon = t / 2 - 1.5
        for i, (r, v, b) in enumerate(self.COULEURS):
            debut = self._angle + i * 2 * math.pi / 3
            cr.set_source_rgba(r, v, b, 0.8)
            cr.arc(t / 2, t / 2, rayon, debut, debut + 2 * math.pi / 3 - 0.35)
            cr.stroke()
        return False


class Centre(Gtk.Window):
    def __init__(self):
        super().__init__(title="EvinTechGO — EVINTERTECH")
        self.set_default_size(1280, 800)
        self.maximize()
        self._occupe = False
        self._arret = False
        self._en_cours = None
        self._attente = []  # opérations demandées pendant qu'une autre tourne
        self.windows = []
        self.cle = None

        fournisseur = Gtk.CssProvider()
        fournisseur.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), fournisseur,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        racine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        racine.get_style_context().add_class("fond")
        self.add(racine)
        racine.pack_start(self._entete(), False, False, 0)
        racine.pack_start(self._tricolore(), False, False, 0)

        corps = Gtk.Box()
        racine.pack_start(corps, True, True, 0)
        self.pile = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_UP_DOWN, transition_duration=260)
        barre = Gtk.StackSidebar(stack=self.pile)
        barre.set_size_request(240, -1)
        corps.pack_start(barre, False, False, 0)
        corps.pack_start(self.pile, True, True, 0)

        for nom, titre, page in (
            ("accueil", "Accueil", self._page_accueil),
            ("internet", "Internet", self._page_internet),
            ("disques", "Disques et formatage", self._page_disques),
            ("telecharger", "Télécharger un système", self._page_telecharger),
            ("windows", "Réparer Windows", self._page_windows),
            ("donnees", "Récupérer des données", self._page_donnees),
            ("diagnostic", "Diagnostic", self._page_diagnostic),
            ("outils", "Outils", self._page_outils),
            ("apropos", "À propos", self._page_apropos),
        ):
            self.pile.add_titled(self._defilant(page()), nom, titre)

        self.pile.add_named(self._defilant(self._page_licence()), "licence")
        self.barre_laterale = barre
        racine.pack_start(self._pied(), False, False, 0)
        self.connect("destroy", Gtk.main_quit)
        self.show_all()
        self.revelateur.set_reveal_child(False)
        GLib.timeout_add(400, self._demarrage)

    # Structure

    def _entete(self):
        e = Gtk.Box(spacing=12)
        e.get_style_context().add_class("entete")
        logo = PARTAGE / "embleme.png"
        if logo.exists():
            e.pack_start(LogoAnime(logo, occupe=lambda: self._occupe), False, False, 0)
        noms = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        noms.set_valign(Gtk.Align.CENTER)
        noms.pack_start(etiquette("EvinTechGO", "nom", wrap=False), False, False, 0)
        noms.pack_start(etiquette("EVINTERTECH", "sous-marque", wrap=False), False, False, 0)
        e.pack_start(noms, False, False, 0)
        version = etiquette(f"v{VERSION}", "pastille", wrap=False)
        version.set_valign(Gtk.Align.CENTER)
        e.pack_start(version, False, False, 6)
        self.badge_licence = etiquette("Licence…", "pastille", wrap=False)
        self.badge_licence.set_valign(Gtk.Align.CENTER)
        e.pack_end(bouton("Éteindre", lambda: self._alimentation("poweroff"), "danger"), False, False, 0)
        e.pack_end(bouton("Redémarrer", lambda: self._alimentation("reboot")), False, False, 0)
        e.pack_end(bouton("Aide et support", self._aide), False, False, 0)
        e.pack_end(self.badge_licence, False, False, 8)
        return e

    def _tricolore(self):
        superpose = Gtk.Overlay()
        bandes = Gtk.Box(homogeneous=True)
        bandes.set_size_request(-1, 3)
        for c in ("rouge", "jaune", "vert"):
            b = Gtk.Box()
            b.get_style_context().add_class(c)
            bandes.pack_start(b, True, True, 0)
        superpose.add(bandes)
        reflet = Gtk.Box()
        reflet.set_size_request(240, 3)
        reflet.set_halign(Gtk.Align.START)
        reflet.get_style_context().add_class("reflet")
        superpose.add_overlay(reflet)
        return superpose

    def _pied(self):
        boite = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        boite.get_style_context().add_class("entete")
        ligne = Gtk.Box(spacing=12)
        self.etat = etiquette("Prêt.", "gris", wrap=False)
        self.etat.set_ellipsize(Pango.EllipsizeMode.END)
        ligne.pack_start(self.etat, True, True, 0)
        self.bouton_arret = bouton("Arrêter", self._demander_arret)
        self.bouton_arret.set_sensitive(False)
        ligne.pack_end(self.bouton_arret, False, False, 0)
        self.bouton_journal = bouton("Afficher le journal", self._basculer_journal)
        ligne.pack_end(self.bouton_journal, False, False, 0)
        boite.pack_start(ligne, False, False, 0)
        self.barre = Gtk.ProgressBar()
        self.barre.set_margin_top(6)
        boite.pack_start(self.barre, False, False, 0)
        self.revelateur = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP, transition_duration=250)
        self.journal = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.journal.get_style_context().add_class("journal")
        defil = Gtk.ScrolledWindow()
        defil.set_size_request(-1, 170)
        defil.add(self.journal)
        defil.set_margin_top(8)
        self.revelateur.add(defil)
        boite.pack_start(self.revelateur, False, False, 0)
        return boite

    @staticmethod
    def _defilant(contenu):
        d = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        d.add(contenu)
        return d

    @staticmethod
    def _page(titre, description):
        p = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        p.set_border_width(28)
        p.pack_start(etiquette(titre, "titre-page"), False, False, 0)
        if description:
            p.pack_start(etiquette(description, "gris"), False, False, 0)
        return p

    # Journal, progression, tâches de fond

    def ecrire(self, texte):
        def faire():
            tampon = self.journal.get_buffer()
            if tampon.get_tag_table().lookup("ok") is None:
                for nom, couleur in (("heure", "#5D6575"), ("etape", "#D4AF37"), ("ok", "#3DDC84"),
                                     ("attn", "#FFA23A"), ("info", "#5AC8FA")):
                    tampon.create_tag(nom, foreground=couleur)
            niveau, nom = niveau_ligne(texte)
            tampon.insert_with_tags_by_name(tampon.get_end_iter(), f"{time.strftime('%H:%M:%S')}  ", "heure")
            tampon.insert_with_tags_by_name(tampon.get_end_iter(), f"{nom:<6}", niveau)
            if niveau == "attn":
                tampon.insert_with_tags_by_name(tampon.get_end_iter(), f"{texte}\n", "attn")
            else:
                tampon.insert(tampon.get_end_iter(), f"{texte}\n")
            self.journal.scroll_to_iter(self.journal.get_buffer().get_end_iter(), 0, False, 0, 0)
            self.etat.set_text(texte.splitlines()[0])
        GLib.idle_add(faire)

    def avancer(self, fraction):
        self._mesure = True
        GLib.idle_add(self.barre.set_fraction, max(0.0, min(1.0, fraction)))

    def _pulser(self):
        # Barre animée tant qu'une opération longue ne donne pas de pourcentage.
        if self._occupe and not self._mesure:
            self.barre.pulse()
        return self._occupe

    def _basculer_journal(self):
        ouvert = not self.revelateur.get_reveal_child()
        self.revelateur.set_reveal_child(ouvert)
        self.bouton_journal.set_label("Masquer le journal" if ouvert else "Afficher le journal")

    def _demander_arret(self):
        self._arret = True
        self.ecrire("Arrêt demandé…")

    def tache(self, titre, travail, fin=None, discret=False):
        """Exécute travail() hors de l'interface ; fin(résultat) revient dans l'interface.
        discret : lecture lancée seule (au démarrage) ; un échec va au journal, sans fenêtre."""
        if self._occupe:
            # Au démarrage, plusieurs lectures sont demandées ensemble : elles passent l'une après l'autre.
            if titre != self._en_cours and all(a[0] != titre for a in self._attente):
                self._attente.append((titre, travail, fin, discret))
                self.ecrire(f"{titre} : en attente de la fin de « {self._en_cours} ».")
            return
        self._occupe, self._arret, self._en_cours = True, False, titre
        self.bouton_arret.set_sensitive(True)
        self._mesure = False
        self.barre.set_fraction(0)
        GLib.timeout_add(150, self._pulser)

        def executer():
            try:
                resultat = travail()
                GLib.idle_add(terminer, resultat, None)
            except Exception as e:  # l'erreur est montrée à l'utilisateur et consignée
                GLib.idle_add(terminer, None, e)

        def terminer(resultat, erreur):
            self._occupe = False
            self.bouton_arret.set_sensitive(False)
            self.barre.set_fraction(0 if erreur else 1)
            if erreur and discret:
                self.ecrire(f"{titre} : {erreur}")
            elif erreur:
                self.ecrire(f"{titre} : échec. {erreur}")
                self.message(f"{titre} : échec", f"{erreur}\n\nLe journal (bas de l'écran) donne le détail. "
                             "Le support EVINTERTECH peut vous aider : bouton « Aide et support ».", erreur=True)
            else:
                self.etat.set_text(f"{titre} : terminé.")
                if fin:
                    fin(resultat)
            if self._attente and not self._occupe:
                self.tache(*self._attente.pop(0))
            return False

        self.ecrire(f"{titre}…")
        threading.Thread(target=executer, daemon=True).start()

    def message(self, titre, texte, erreur=False):
        d = Gtk.MessageDialog(transient_for=self, modal=True,
                              message_type=Gtk.MessageType.ERROR if erreur else Gtk.MessageType.INFO,
                              buttons=Gtk.ButtonsType.OK, text=titre)
        d.format_secondary_text(texte)
        d.run()
        d.destroy()

    def confirmer(self, titre, texte):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.YES_NO, text=titre)
        d.format_secondary_text(texte)
        ok = d.run() == Gtk.ResponseType.YES
        d.destroy()
        return ok

    def confirmer_effacement(self, cible):
        d = Gtk.Dialog(title="Effacement définitif", transient_for=self, modal=True)
        d.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Effacer", Gtk.ResponseType.OK)
        boite = d.get_content_area()
        boite.set_spacing(10)
        boite.set_border_width(16)
        boite.add(etiquette(f"Toutes les données de {cible} seront effacées, sans retour possible.\n\n"
                            "Tapez EFFACER pour confirmer :"))
        champ = Gtk.Entry()
        champ.set_activates_default(True)
        boite.add(champ)
        d.set_default_response(Gtk.ResponseType.OK)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK and champ.get_text().strip().upper() == "EFFACER"
        d.destroy()
        return ok

    def demander_texte(self, titre, consigne, secret=False):
        d = Gtk.Dialog(title=titre, transient_for=self, modal=True)
        d.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Valider", Gtk.ResponseType.OK)
        boite = d.get_content_area()
        boite.set_spacing(10)
        boite.set_border_width(16)
        boite.add(etiquette(consigne))
        champ = Gtk.Entry(visibility=not secret)
        champ.set_activates_default(True)
        boite.add(champ)
        d.set_default_response(Gtk.ResponseType.OK)
        d.show_all()
        texte = champ.get_text() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        return texte

    def _alimentation(self, action):
        verbe = "éteindre" if action == "poweroff" else "redémarrer"
        if self.confirmer(f"Voulez-vous {verbe} le PC ?", "Les téléchargements en cours seront interrompus."):
            sy.detacher(["sudo", "-n", "systemctl", action])

    # Accueil

    def _page_accueil(self):
        p = self._page("Bienvenue dans EvinTechGO",
                       "Ce PC a démarré sur la clé EVINTERTECH : rien n'est modifié sur ses disques tant que vous "
                       "ne le demandez pas.")
        self.resume = etiquette("Analyse du PC…", select=True)
        p.pack_start(carte("Ce PC", self.resume), False, False, 0)
        grille = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=12,
                             row_spacing=12, homogeneous=True)
        for titre, texte, page in (
            ("Se connecter à Internet", "Câble ou Wi-Fi", "internet"),
            ("Réparer Windows", "Fichiers et DLL manquants, disque, démarrage", "windows"),
            ("Formater un disque", "NTFS, exFAT, FAT32, ext4", "disques"),
            ("Télécharger un système", "Windows, Linux, outils, depuis les sites officiels", "telecharger"),
            ("Récupérer des données", "Copier, retrouver des fichiers effacés", "donnees"),
            ("Diagnostic complet", "Chaque composant testé, quoi réparer ou remplacer", "diagnostic"),
        ):
            b = Gtk.Button()
            b.get_style_context().add_class("tuile")
            contenu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            contenu.pack_start(etiquette(titre, "carte-titre"), False, False, 0)
            contenu.pack_start(etiquette(texte, "gris"), False, False, 0)
            b.add(contenu)
            b.connect("clicked", lambda _b, n=page: self.pile.set_visible_child_name(n))
            grille.add(b)
        p.pack_start(grille, False, False, 0)
        return p

    def _demarrage(self):
        def analyse():
            infos = []
            if SIMULATION:
                return "HP EliteBook 840 G3 · Intel Core i5-6300U · 8 Go\nInternet : connecté (câble)\nWindows 10 Pro 22H2 trouvé sur /dev/sda3"
            try:
                fab = sy.lancer(["dmidecode", "-s", "system-manufacturer"], root=True).strip()
                mod = sy.lancer(["dmidecode", "-s", "system-product-name"], root=True).strip()
                infos.append(f"{fab} {mod}")
            except sy.Erreur:
                pass
            try:
                n = sy.restaurer_reseaux()
                if n:
                    self.ecrire(f"{n} réseau(x) Wi-Fi mémorisé(s) sur la clé restauré(s).")
            except (sy.Erreur, OSError) as e:
                self.ecrire(f"Zone de sauvegarde de la clé inaccessible : {e}")
            mem = int(Path("/proc/meminfo").read_text().split()[1]) / 1e6
            cpu = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                        if l.startswith("model name")), platform.processor())
            infos.append(f"{cpu} · {mem:.0f} Go de mémoire")
            en_ligne = sy.internet_ok()
            infos.append("Internet : connecté" if en_ligne else "Internet : non connecté")
            if en_ligne:
                try:
                    sy.envoyer_traces_en_attente()
                except (sy.Erreur, OSError):
                    pass
            self.windows = sy.trouver_windows()
            for chemin in sy.partitions_bitlocker():
                infos.append(f"Partition chiffrée BitLocker sur {chemin} : seul le propriétaire peut l'ouvrir, avec la clé de "
                             "récupération de son compte Microsoft (account.microsoft.com/devices/recoverykey).")
            infos += [f"{w.libelle}" for w in self.windows] or ["Aucun Windows trouvé sur les disques."]
            return "\n".join(infos)

        def fin(r):
            self.resume.set_text(r)
            self._maj_windows()
            self._controler_licence()
        self.tache("Analyse du PC", analyse, fin, discret=True)
        return False

    def _page_licence(self):
        p = self._page("Licence EVINTERTECH requise",
                       "Le système EvinTechGO demande une licence EVINTERTECH Pro ou Atelier. Sur un PC Windows, ouvrez "
                       "l'application EvinTechGO, activez votre clé EVT-… Pro ou Atelier, puis cliquez « Réappliquer la "
                       "marque et les options » : la licence est copiée sur la clé.")
        self.etat_licence = etiquette("", "alerte")
        p.pack_start(self.etat_licence, False, False, 0)
        p.pack_start(rangee(bouton("Aide et support", self._aide, "principal"),
                            bouton("Redémarrer", lambda: self._alimentation("reboot")),
                            bouton("Éteindre", lambda: self._alimentation("poweroff"), "danger")), False, False, 0)
        return p

    def _controler_licence(self):
        if SIMULATION:
            return
        valable, texte = sy.verifier_licence()
        self.ecrire(f"Licence : {texte}")
        contexte = self.badge_licence.get_style_context()
        contexte.add_class("pastille-ok" if valable else "pastille-attn")
        self.badge_licence.set_text(f"●  {texte} · active" if valable else "Sans licence active")
        if not valable:
            self.etat_licence.set_text(texte)
            self.pile.set_visible_child_name("licence")
            self.barre_laterale.set_sensitive(False)

    # Internet

    def _page_internet(self):
        p = self._page("Internet", "Le câble réseau se connecte seul. Pour le Wi-Fi, choisissez un réseau.")
        self.etat_net = etiquette("…", select=True)
        p.pack_start(carte("État", self.etat_net, rangee(bouton("Tester la connexion", self._tester_net))),
                     False, False, 0)
        self.liste_wifi = Gtk.ListBox()
        self.liste_wifi.set_size_request(-1, 220)
        defil = Gtk.ScrolledWindow()
        defil.set_size_request(-1, 220)
        defil.add(self.liste_wifi)
        p.pack_start(carte("Réseaux Wi-Fi", defil,
                           rangee(bouton("Rechercher", self._chercher_wifi), bouton("Se connecter", self._connecter_wifi, "principal"),
                                  bouton("Réglages avancés", lambda: sy.detacher(["nm-connection-editor"])))),
                     False, False, 0)
        return p

    def _tester_net(self):
        def faire():
            lignes = [f"{d[0]} ({'Wi-Fi' if d[1] == 'wifi' else 'câble'}) : {d[2]}" + (f" · {d[3]}" if d[3] else "")
                      for d in sy.etat_reseau()]
            lignes.append("Accès Internet : oui" if sy.internet_ok() else "Accès Internet : non")
            return "\n".join(lignes)
        self.tache("Test de la connexion", faire, self.etat_net.set_text)

    def _chercher_wifi(self):
        def fin(reseaux):
            for e in self.liste_wifi.get_children():
                self.liste_wifi.remove(e)
            for actif, ssid, signal, secu in reseaux:
                l = etiquette(f"{'● ' if actif else ''}{ssid}   ·   signal {signal} %   ·   {secu or 'ouvert'}", wrap=False)
                l.ssid, l.secu = ssid, secu
                l.set_margin_top(6); l.set_margin_bottom(6); l.set_margin_start(8)
                self.liste_wifi.add(l)
            self.liste_wifi.show_all()
            self.ecrire(f"{len(reseaux)} réseau(x) Wi-Fi trouvé(s).")
        self.tache("Recherche des réseaux Wi-Fi", sy.reseaux_wifi, fin)

    def _connecter_wifi(self):
        ligne = self.liste_wifi.get_selected_row()
        if not ligne:
            self.message("Choisissez un réseau", "Cliquez d'abord sur « Rechercher », puis sur un réseau.")
            return
        l = ligne.get_child()
        mdp = ""
        if l.secu:
            mdp = self.demander_texte("Mot de passe Wi-Fi", f"Mot de passe du réseau « {l.ssid} » :", secret=True)
            if mdp is None:
                return
        def fin(_):
            self._tester_net_puis_memoriser(l.ssid)
        self.tache(f"Connexion à {l.ssid}", lambda: sy.connecter_wifi(l.ssid, mdp), fin)

    def _tester_net_puis_memoriser(self, ssid):
        if self.confirmer(f"Mémoriser « {ssid} » sur la clé ?",
                          "Au prochain démarrage, EvinTechGO s'y reconnectera seul. Le mot de passe est enregistré "
                          "sur la clé, dans EvinTechGO/donnees : ne prêtez pas la clé à n'importe qui."):
            self.tache("Mémorisation du réseau", lambda: sy.memoriser_reseau(ssid),
                       lambda ok: (self.ecrire("Réseau mémorisé sur la clé." if ok else "Réseau non mémorisé."),
                                   self._tester_net()))
        else:
            self._tester_net()

    # Disques

    def _page_disques(self):
        p = self._page("Disques et formatage",
                       "La clé EvinTechGO est protégée et n'apparaît jamais comme cible. Chaque effacement demande de taper EFFACER.")
        self.modele_disques = Gtk.TreeStore(str, str, str, str, str)  # chemin, description, taille, format, nom
        vue = Gtk.TreeView(model=self.modele_disques)
        for i, titre in enumerate(("Périphérique", "Description", "Taille", "Format", "Nom")):
            col = Gtk.TreeViewColumn(titre, Gtk.CellRendererText(), text=i)
            col.set_resizable(True)
            vue.append_column(col)
        self.vue_disques = vue
        defil = Gtk.ScrolledWindow()
        defil.set_size_request(-1, 260)
        defil.add(vue)
        p.pack_start(carte("Disques du PC", defil, rangee(bouton("Actualiser", self._charger_disques))), False, False, 0)

        self.choix_fs = Gtk.ComboBoxText()
        for libelle in sy.SYSTEMES_FICHIERS:
            self.choix_fs.append_text(libelle)
        self.choix_fs.set_active(0)
        self.nom_volume = Gtk.Entry(text="DONNEES")
        self.choix_table = Gtk.ComboBoxText()
        self.choix_table.append("gpt", "GPT (PC récents, UEFI)")
        self.choix_table.append("msdos", "MBR (anciens PC, BIOS)")
        self.choix_table.set_active_id("gpt")
        p.pack_start(carte("Formater",
                           rangee(etiquette("Format :", wrap=False), self.choix_fs),
                           rangee(etiquette("Nom :", wrap=False), self.nom_volume,
                                  etiquette("Table (disque entier) :", wrap=False), self.choix_table),
                           rangee(bouton("Formater la partition choisie", self._formater_partition, "principal"),
                                  bouton("Réinitialiser le disque entier", self._reinitialiser_disque, "danger"),
                                  bouton("Diviser, réduire ou agrandir un disque (GParted)", lambda: sy.detacher(["sudo", "-n", "-E", "gparted"])))),
                     False, False, 0)
        GLib.idle_add(self._charger_disques)
        return p

    def _charger_disques(self):
        def fin(disques):
            self.modele_disques.clear()
            self.disques = disques
            for d in disques:
                parent = self.modele_disques.append(None, [d.chemin, d.libelle.split("  ·  ", 1)[1], sy.taille_texte(d.taille), "", ""])
                for part in d.partitions:
                    self.modele_disques.append(parent, [part.chemin, "partition" + (" (clé EvinTechGO)" if d.est_cle else ""),
                                                        sy.taille_texte(part.taille), part.fs, part.label])
            self.vue_disques.expand_all()
        self.tache("Lecture des disques", sy.lister_disques, fin, discret=True)
        return False

    def _selection_disque(self):
        modele, it = self.vue_disques.get_selection().get_selected()
        if not it:
            self.message("Choisissez un disque", "Cliquez sur un disque ou une partition dans la liste.")
            return None, None
        chemin = modele[it][0]
        for d in getattr(self, "disques", []):
            if d.chemin == chemin or any(pt.chemin == chemin for pt in d.partitions):
                if d.est_cle:
                    self.message("Clé protégée", "La clé EvinTechGO ne peut pas être formatée depuis EvinTechGO.")
                    return None, None
                return d, chemin
        return None, None

    def _fs_choisi(self):
        return sy.SYSTEMES_FICHIERS[self.choix_fs.get_active_text()]

    def _formater_partition(self):
        d, chemin = self._selection_disque()
        if not d:
            return
        if chemin == d.chemin:
            self.message("Choisissez une partition", "Pour effacer tout le disque, utilisez « Réinitialiser le disque entier ».")
            return
        if not self.confirmer_effacement(f"la partition {chemin}"):
            return
        fs, nom = self._fs_choisi(), self.nom_volume.get_text().strip() or "DONNEES"
        self.tache(f"Formatage de {chemin}", lambda: sy.formater_partition(chemin, fs, nom),
                   lambda _: (self.ecrire(f"{chemin} formatée."), self._charger_disques()))

    def _reinitialiser_disque(self):
        d, _ = self._selection_disque()
        if not d:
            return
        if not self.confirmer_effacement(f"tout le disque {d.chemin} ({d.modele}, {sy.taille_texte(d.taille)})"):
            return
        fs, nom, table = self._fs_choisi(), self.nom_volume.get_text().strip() or "DONNEES", self.choix_table.get_active_id()
        self.tache(f"Réinitialisation de {d.chemin}", lambda: sy.reinitialiser_disque(d.chemin, table, fs, nom),
                   lambda part: (self.ecrire(f"Disque prêt : {part}."), self._charger_disques()))

    # Télécharger

    def _page_telecharger(self):
        p = self._page("Télécharger un système",
                       "Depuis les sites officiels des éditeurs, directement sur la clé EvinTechGO : le fichier apparaît "
                       "au prochain démarrage dans le menu.")
        self.liste_sys = Gtk.ListBox()
        for s in catalogue.SYSTEMES:
            l = etiquette(f"{s.nom}   ·   {s.source}{'   (page officielle)' if s.page else ''}", wrap=False)
            l.systeme = s
            l.set_margin_top(8); l.set_margin_bottom(8); l.set_margin_start(8)
            self.liste_sys.add(l)
        self.liste_sys.select_row(self.liste_sys.get_row_at_index(2))
        p.pack_start(carte("Systèmes et outils", self.liste_sys,
                           rangee(bouton("Télécharger sur la clé", self._telecharger, "principal"),
                                  bouton("Ranger les ISO du navigateur sur la clé", self._ranger_isos)),
                           etiquette("Windows : la page Microsoft s'ouvre dans le navigateur et propose l'ISO directement. "
                                     "Ensuite, « Ranger les ISO du navigateur » le déplace sur la clé.", "gris")),
                     False, False, 0)
        return p

    def _telecharger(self):
        ligne = self.liste_sys.get_selected_row()
        if not ligne:
            return
        s = ligne.get_child().systeme
        if s.page:
            sy.detacher(["firefox-esr", s.page])
            self.ecrire(f"{s.nom} : page officielle ouverte dans le navigateur.")
            return

        def faire():
            racine = sy.monter_cle()
            return catalogue.telecharger(s, racine, self.ecrire, self.avancer, lambda: self._arret)
        self.tache(f"Téléchargement de {s.nom}", faire, lambda f: self.ecrire(f"{f.name} est sur la clé."))

    def _ranger_isos(self):
        def faire():
            racine = Path(sy.monter_cle())
            sources = [p for d in ("Téléchargements", "Downloads") for p in (Path.home() / d).glob("*.iso")]
            for iso in sources:
                dossier = "Systemes/Windows" if "win" in iso.name.lower() else "Systemes/Linux"
                (racine / dossier).mkdir(parents=True, exist_ok=True)
                self.ecrire(f"Déplacement de {iso.name}…")
                sy.lancer(["mv", str(iso), str(racine / dossier / iso.name)])
            return len(sources)
        self.tache("Rangement des ISO", faire, lambda n: self.ecrire(f"{n} ISO rangé(s) sur la clé."))

    # Réparer Windows

    def _page_windows(self):
        p = self._page("Réparer Windows",
                       "Les fichiers système manquants (DLL, EXE, pilotes) sont repris dans l'image officielle de "
                       "Microsoft : un ISO Windows de la même version, rangé dans Systemes/Windows sur la clé. "
                       "Rien n'est téléchargé depuis des sites de DLL, qui diffusent souvent des fichiers piégés.")
        self.choix_windows = Gtk.ComboBoxText()
        self.choix_iso = Gtk.ComboBoxText()
        p.pack_start(carte("1 · Windows à réparer", self.choix_windows,
                           rangee(bouton("Rechercher les Windows", self._demarrage))), False, False, 0)
        p.pack_start(carte("2 · ISO Windows de la même version", self.choix_iso,
                           rangee(bouton("Actualiser la liste", self._lister_isos),
                                  bouton("Choisir un autre fichier…", self._choisir_iso))), False, False, 0)
        self.resultat_dll = etiquette("", select=True)
        self.nom_dll = Gtk.Entry(placeholder_text="ex. MSVCP140.dll ou VCRUNTIME140.dll")
        p.pack_start(carte("3 · Réparer",
                           rangee(bouton("Analyser les fichiers manquants", self._analyser_dll, "principal"),
                                  bouton("Restaurer les fichiers manquants", self._restaurer_dll)),
                           rangee(etiquette("Fichier précis :", wrap=False), self.nom_dll,
                                  bouton("Chercher et restaurer", self._chercher_dll)),
                           self.resultat_dll), False, False, 0)
        self.liste_comptes = Gtk.ListBox()
        defil = Gtk.ScrolledWindow()
        defil.set_size_request(-1, 130)
        defil.add(self.liste_comptes)
        self.attestation = Gtk.CheckButton(
            label="Je suis le propriétaire de ce PC, ou j'agis avec son autorisation écrite. "
                  "Je sais que l'opération est enregistrée (date, PC, compte) sur la clé et au Control Center EVINTERTECH.")
        self.attestation.get_child().set_line_wrap(True)
        p.pack_start(carte("Mot de passe Windows oublié",
                           etiquette("Sans réinstaller ni perdre de données : le mot de passe d'un compte local est effacé et le "
                                     "compte débloqué ; la session s'ouvre ensuite sans mot de passe, à redéfinir aussitôt. "
                                     "Compte Microsoft (adresse e-mail) : son mot de passe se change sur account.live.com ; "
                                     "EvinTechGO peut alors activer le compte Administrateur intégré pour entrer dans Windows. "
                                     "Disque chiffré BitLocker : la clé de récupération est obligatoire.", "gris"),
                           rangee(bouton("Lister les comptes", self._lister_comptes)), defil, self.attestation,
                           rangee(bouton("Effacer le mot de passe et débloquer", self._reinitialiser_compte, "principal"),
                                  bouton("Activer le compte Administrateur intégré", self._activer_admin))),
                     False, False, 0)
        p.pack_start(carte("Démarrage en boucle",
                           etiquette("Windows redémarre sans fin, ou reste sur « Préparation de la réparation automatique » : "
                                     "EvinTechGO écarte la mise à jour restée en attente et répare le système de fichiers. "
                                     "Si la boucle continue, démarrez sur l'ISO Windows de la clé, Maj + F10, puis "
                                     "EvinTechGO\\Reparation\\Reparer-Windows.cmd, option 8.", "gris"),
                           rangee(bouton("Débloquer le démarrage", self._debloquer_boucle, "principal"))), False, False, 0)
        p.pack_start(carte("Autres réparations",
                           etiquette("Disque Windows signalé « sale » ou inaccessible après une coupure de courant :", "gris"),
                           rangee(bouton("Réparer le système de fichiers (ntfsfix)", self._ntfsfix)),
                           etiquette("Démarrage de Windows cassé, mise à jour interrompue, boucle de réparation : redémarrez "
                                     "sur l'ISO Windows de la clé, appuyez sur Maj + F10 et lancez "
                                     "EvinTechGO\\Reparation\\Reparer-Windows.cmd (les outils Microsoft bcdboot et DISM y sont disponibles).",
                                     "gris")), False, False, 0)
        GLib.idle_add(self._lister_isos)
        return p

    def _maj_windows(self):
        self.choix_windows.remove_all()
        for i, w in enumerate(self.windows):
            self.choix_windows.append(str(i), w.libelle)
        if self.windows:
            self.choix_windows.set_active(0)

    def _windows_choisi(self):
        i = self.choix_windows.get_active()
        if i < 0:
            self.message("Aucun Windows choisi", "Aucun Windows n'a été trouvé, ou aucun n'est sélectionné.")
            return None
        return self.windows[i]

    def _lister_isos(self):
        def faire():
            racine = Path(sy.monter_cle())
            return sorted(str(p) for p in (racine / "Systemes").rglob("*.iso") if "win" in p.name.lower())
        def fin(isos):
            self.choix_iso.remove_all()
            for iso in isos:
                self.choix_iso.append(iso, Path(iso).name)
            if isos:
                self.choix_iso.set_active(0)
        if not SIMULATION:
            self.tache("Recherche des ISO Windows sur la clé", faire, fin, discret=True)
        return False

    def _choisir_iso(self):
        d = Gtk.FileChooserDialog(title="ISO Windows", transient_for=self, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Choisir", Gtk.ResponseType.OK)
        f = Gtk.FileFilter(); f.set_name("Images ISO"); f.add_pattern("*.iso"); f.add_pattern("*.ISO")
        d.add_filter(f)
        if d.run() == Gtk.ResponseType.OK:
            chemin = d.get_filename()
            self.choix_iso.append(chemin, Path(chemin).name)
            self.choix_iso.set_active_id(chemin)
        d.destroy()

    def _image_pour(self, w):
        iso = self.choix_iso.get_active_id()
        if not iso:
            raise sy.Erreur("Aucun ISO Windows : téléchargez-en un (page Télécharger) ou choisissez un fichier.")
        wim = sy.monter_iso(iso)
        img, exacte = sy.image_correspondante(sy.images_wim(wim), w)
        if img is None:
            raise sy.Erreur("L'ISO ne contient aucune édition de Windows.")
        if not exacte:
            self.ecrire(f"Attention : l'ISO est en build {img.build}, ce Windows en build {w.build}. "
                        "Les fichiers restaurés seront ceux de l'ISO : lancez ensuite Windows Update.")
        self.ecrire(f"Image officielle utilisée : {img.nom} (index {img.index}, build {img.build}).")
        return img

    def _analyser_dll(self):
        w = self._windows_choisi()
        if not w:
            return
        def faire():
            img = self._image_pour(w)
            self._image, self._manquants = img, sy.fichiers_manquants(img, w)
            return self._manquants
        def fin(manquants):
            if manquants:
                apercu = "\n".join(manquants[:40]) + (f"\n… et {len(manquants) - 40} autres" if len(manquants) > 40 else "")
                self.resultat_dll.set_text(f"{len(manquants)} fichier(s) système manquant(s) :\n{apercu}")
            else:
                self.resultat_dll.set_text("Aucun fichier système manquant par rapport à l'image officielle.")
        self.tache("Analyse des fichiers système", faire, fin)

    def _ecriture_windows(self, w):
        if w.hiberne and not self.confirmer(
                "Windows est en veille prolongée ou en démarrage rapide",
                "Pour écrire sur le disque, EvinTechGO doit annuler cette veille : la session Windows ouverte sera perdue "
                "(les fichiers enregistrés sont conservés). Continuer ?"):
            return False
        return True

    def _restaurer_dll(self):
        w = self._windows_choisi()
        if not w or not getattr(self, "_manquants", None):
            self.message("Analyse nécessaire", "Lancez d'abord « Analyser les fichiers manquants ».")
            return
        if not self._ecriture_windows(w):
            return
        fichiers = list(self._manquants)
        def faire():
            sy.windows_en_ecriture(w, supprimer_hibernation=w.hiberne)
            return sy.restaurer_fichiers(self._image, w, fichiers)
        def fin(copies):
            self._manquants = []
            self.resultat_dll.set_text(f"{len(copies)} fichier(s) restauré(s) depuis l'image officielle.\n"
                                       "Au redémarrage de Windows, lancez « sfc /scannow » en administrateur pour finir.")
        self.tache("Restauration des fichiers système", faire, fin)

    def _chercher_dll(self):
        w = self._windows_choisi()
        nom = self.nom_dll.get_text().strip()
        if not w or not nom:
            return
        def faire():
            presents = sy.chercher_fichier(w, nom)
            if presents:
                return f"{nom} est présent : " + ", ".join(presents), None
            img = self._image_pour(w)
            dans_image = [f for f in sy.fichiers_systeme_wim(img) if f.rsplit("/", 1)[-1].lower() == nom.lower()]
            if not dans_image:
                return (f"{nom} est absent de Windows et de l'image officielle : il appartient à un logiciel "
                        "(souvent les « Visual C++ Redistributable » ou DirectX). Réinstallez ce logiciel depuis "
                        "le site de son éditeur."), None
            return f"{nom} manque ; l'image officielle le contient.", (img, dans_image)
        def fin(res):
            texte, restaurable = res
            self.resultat_dll.set_text(texte)
            if restaurable and self._ecriture_windows(w) and self.confirmer("Restaurer ce fichier ?", texte):
                img, fichiers = restaurable
                def restaurer():
                    sy.windows_en_ecriture(w, supprimer_hibernation=w.hiberne)
                    return sy.restaurer_fichiers(img, w, fichiers)
                self.tache(f"Restauration de {nom}", restaurer,
                           lambda c: self.resultat_dll.set_text(f"{nom} restauré : " + ", ".join(c)))
        self.tache(f"Recherche de {nom}", faire, fin)

    def _lister_comptes(self):
        w = self._windows_choisi()
        if not w:
            return
        def fin(comptes):
            for e in self.liste_comptes.get_children():
                self.liste_comptes.remove(e)
            self._comptes = comptes
            for c in comptes:
                infos = ["administrateur" if c.admin else "standard", "désactivé ou bloqué" if c.bloque else "actif",
                         f"compte Microsoft {c.microsoft}" if c.microsoft else "compte local"]
                l = etiquette(f"{c.nom}   ·   {' · '.join(infos)}", wrap=False)
                l.compte = c
                l.set_margin_top(6); l.set_margin_bottom(6); l.set_margin_start(8)
                self.liste_comptes.add(l)
            self.liste_comptes.show_all()
        self.tache("Lecture des comptes Windows", lambda: sy.comptes_windows(w), fin)

    def _verifier_attestation(self):
        if not self.attestation.get_active():
            self.message("Attestation nécessaire", "Cochez l'attestation : cette opération ouvre un PC sans son mot de passe.")
            return False
        return True

    def _tracer(self, w, action, compte):
        contenu = {"message": f"{action} · compte « {compte.nom} » · {w.libelle}", "email": "", "automatique": True,
                   "contexte": {"action": action, "compte": compte.nom, "windows": w.libelle, "pc": self.resume.get_text().splitlines()[0],
                                "date": time.strftime("%d/%m/%Y %H:%M")}, "journal": ""}
        try:
            dossier = Path(sy.monter_cle()) / "EvinTechGO" / "Rapports"
            dossier.mkdir(parents=True, exist_ok=True)
            with open(dossier / "traces-comptes.txt", "a", encoding="utf-8") as f:
                f.write(f"{contenu['contexte']['date']} · {contenu['message']}\n")
            ref = sy.envoyer_trace(contenu, VERSION)
            self.ecrire(f"Opération enregistrée au Control Center ({ref})." if ref
                        else "Opération enregistrée sur la clé ; elle partira au Control Center dès qu'Internet sera là.")
        except (sy.Erreur, OSError) as e:
            self.ecrire(f"Trace non enregistrée : {e}")

    def _compte_choisi(self):
        ligne = self.liste_comptes.get_selected_row()
        if not ligne:
            self.message("Choisissez un compte", "Cliquez sur « Lister les comptes », puis sur le compte concerné.")
            return None
        return ligne.get_child().compte

    def _reinitialiser_compte(self):
        w, c = self._windows_choisi(), self._compte_choisi()
        if not w or not c or not self._verifier_attestation():
            return
        if c.microsoft:
            self.message("Verrou du compte Microsoft",
                         f"« {c.nom} » est lié au compte Microsoft {c.microsoft}. Ce verrou appartient à Microsoft : "
                         "EvinTechGO ne peut pas et ne doit pas le lever. Le propriétaire change lui-même son mot de passe "
                         "sur account.live.com/password/reset, puis connecte le PC à Internet. Pour récupérer les fichiers "
                         "sans attendre, vous pouvez activer le compte Administrateur intégré (avec son attestation).")
            return
        if not self._ecriture_windows(w) or not self.confirmer(f"Effacer le mot de passe de « {c.nom} » ?",
                                                               "Le compte s'ouvrira sans mot de passe : redéfinissez-en un dès l'ouverture."):
            return
        def faire():
            sy.windows_en_ecriture(w, supprimer_hibernation=w.hiberne)
            return sy.reinitialiser_compte(w, c, effacer_mdp=True)
        def fin(sauvegarde):
            self._tracer(w, "Mot de passe effacé et compte débloqué", c)
            self.message("Mot de passe effacé", f"Redémarrez sur Windows : « {c.nom} » s'ouvre sans mot de passe. "
                         f"Base d'origine sauvegardée sous Windows\\System32\\config\\{sauvegarde}.")
        self.tache(f"Réinitialisation de « {c.nom} »", faire, fin)

    def _activer_admin(self):
        w = self._windows_choisi()
        if not w or not self._verifier_attestation():
            return
        comptes = getattr(self, "_comptes", None) or []
        admin = next((c for c in comptes if c.rid.lstrip("0") == "1f4"), None)
        if not admin:
            self.message("Comptes non lus", "Cliquez d'abord sur « Lister les comptes ».")
            return
        if not self._ecriture_windows(w) or not self.confirmer("Activer le compte Administrateur intégré ?",
                "Il apparaîtra à l'écran de connexion, sans mot de passe : créez un mot de passe ou un nouveau compte, "
                "puis désactivez-le (net user administrateur /active:no)."):
            return
        def faire():
            sy.windows_en_ecriture(w, supprimer_hibernation=w.hiberne)
            return sy.reinitialiser_compte(w, admin, effacer_mdp=True)
        self.tache("Activation de l'Administrateur intégré", faire,
                   lambda _: self._tracer(w, "Compte Administrateur intégré activé", admin))

    def _debloquer_boucle(self):
        w = self._windows_choisi()
        if not w or not self._ecriture_windows(w):
            return
        def faire():
            sy.windows_en_ecriture(w, supprimer_hibernation=w.hiberne)
            faits = sy.debloquer_mises_a_jour(w)
            sy.lancer(["umount", w.racine], root=True)
            sy.reparer_ntfs(w.partition)
            faits.append("système de fichiers vérifié (ntfsfix)")
            return faits
        self.tache("Déblocage du démarrage", faire,
                   lambda faits: self.message("Démarrage débloqué", "Fait : " + " ; ".join(faits) +
                                              ".\n\nRedémarrez sur Windows. Si la boucle continue : ISO Windows de la clé, "
                                              "Maj + F10, EvinTechGO\\Reparation\\Reparer-Windows.cmd, option 8."))

    def _ntfsfix(self):
        w = self._windows_choisi()
        if w and self.confirmer("Réparer le système de fichiers ?",
                                f"ntfsfix corrige les erreurs simples de {w.partition} et demande à Windows de vérifier "
                                "le disque au prochain démarrage."):
            self.tache("Réparation NTFS", lambda: sy.reparer_ntfs(w.partition), lambda s: self.ecrire(s.strip()))

    # Récupérer des données

    def _page_donnees(self):
        p = self._page("Récupérer des données",
                       "Avant un formatage ou une réinstallation, copiez les documents vers la clé ou un disque externe.")
        p.pack_start(carte("Copier des fichiers",
                           etiquette("L'explorateur s'ouvre avec tous les disques du PC : glissez les dossiers "
                                     "(Bureau, Documents, Images) vers un disque externe.", "gris"),
                           rangee(bouton("Ouvrir l'explorateur de fichiers", self._explorateur, "principal"))), False, False, 0)
        p.pack_start(carte("Fichiers effacés ou partition perdue",
                           etiquette("PhotoRec retrouve photos, documents et vidéos effacés. TestDisk retrouve une "
                                     "partition disparue et répare une table de partitions. Enregistrez toujours "
                                     "les fichiers retrouvés sur un AUTRE disque que celui analysé.", "gris"),
                           rangee(bouton("PhotoRec", lambda: sy.detacher(["lxterminal", "-e", "sudo photorec"])),
                                  bouton("TestDisk", lambda: sy.detacher(["lxterminal", "-e", "sudo testdisk"])))),
                     False, False, 0)
        return p

    def _explorateur(self):
        def faire():
            for d in sy.lister_disques():
                if d.est_cle:
                    continue
                for part in d.partitions:
                    if part.fs and not part.montage and part.fs not in ("swap",):
                        try:
                            sy.monter(part.chemin, sy.MONTAGES / Path(part.chemin).name, lecture_seule=True, fs=part.fs)
                        except sy.Erreur as e:
                            self.ecrire(str(e))
        self.tache("Ouverture des disques", faire, lambda _: sy.detacher(["pcmanfm", str(sy.MONTAGES)]))

    # Diagnostic

    def _page_diagnostic(self):
        p = self._page("Diagnostic complet du PC",
                       "Chaque composant est testé : carte mère, processeur et refroidissement, mémoire, disques, "
                       "batterie, cartes graphique, réseau et son. Pour chaque panne : la pièce en cause et quoi faire. "
                       "Le rapport est enregistré sur la clé, dossier EvinTechGO/Rapports.")
        self.verdict = etiquette("Lancez le diagnostic : environ 3 minutes en complet, 20 secondes en rapide.", "verdict")
        p.pack_start(carte(None, self.verdict, rangee(
            bouton("Diagnostic complet", lambda: self._diagnostic(True), "principal"),
            bouton("Diagnostic rapide", lambda: self._diagnostic(False)))), False, False, 0)
        self.resultats_diag = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p.pack_start(self.resultats_diag, False, False, 0)
        p.pack_start(etiquette("Le test complet fait chauffer le processeur 45 secondes et vérifie une partie de la mémoire. "
                               "Pour toute la mémoire : Memtest86+ dans le menu de démarrage de la clé.", "gris"),
                     False, False, 0)

        # Tests que seul le technicien peut juger
        self.manuels = {}
        self.etats_manuels = {}
        grille = Gtk.Grid(column_spacing=10, row_spacing=8, column_homogeneous=True)
        for i, (nom, aide, test) in enumerate(tm.TESTS):
            case = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            b = bouton(nom, lambda n=nom, t=test: t(self, lambda e, n=n: self._resultat_manuel(n, e)))
            case.pack_start(b, False, False, 0)
            etat = etiquette(aide, "gris")
            self.etats_manuels[nom] = etat
            case.pack_start(etat, False, False, 0)
            grille.attach(case, i % 3, i // 3, 1, 1)
        p.pack_start(carte("Tests à faire vous-même", etiquette(
            "L'écran, le clavier, le son, le micro, la webcam et les ports USB se jugent à l'œil et à l'oreille : "
            "lancez chaque test puis dites ce que vous avez constaté. Les réponses vont dans le rapport.", "gris"),
            grille), False, False, 0)

        # Rapport pour le client
        self.technicien = Gtk.Entry(placeholder_text="Nom du technicien (sur le rapport)")
        p.pack_start(carte("Rapport pour le client", etiquette(
            "Un PDF avec le logo EVINTERTECH, chaque composant, ce qu'il faut faire et un QR code qui résume tout. "
            "Il est enregistré sur la clé (EvinTechGO/Rapports) et une copie part au Control Center.", "gris"),
            self.technicien,
            rangee(bouton("Créer le rapport PDF", self._rapport_pdf, "principal"),
                   bouton("Ouvrir le dossier des rapports", self._ouvrir_rapports))), False, False, 0)
        return p

    def _resultat_manuel(self, nom, etat):
        self.manuels[nom] = etat
        libelle = {tm.OK: "Fonctionne", tm.DEFAUT: "Défaut constaté", tm.ABSENT: "Non détecté"}[etat]
        e = self.etats_manuels[nom]
        e.set_text(libelle)
        contexte = e.get_style_context()
        for c in ("gris", "pastille-ok", "pastille-attn", "pastille-panne"):
            contexte.remove_class(c)
        contexte.add_class({tm.OK: "pastille-ok", tm.DEFAUT: "pastille-panne"}.get(etat, "pastille-attn"))
        self.ecrire(f"Test {nom} : {libelle.lower()}")

    def _rapport_pdf(self):
        if not getattr(self, "derniers_resultats", None):
            self.message("Lancez d'abord un diagnostic.", "Le rapport reprend ses résultats et vos tests manuels.")
            return
        resultats, manuels = self.derniers_resultats, list(self.manuels.items())
        technicien = self.technicien.get_text().strip()

        def faire():
            import rapport_pdf
            dossier = Path(sy.monter_cle()) / "EvinTechGO" / "Rapports"
            dossier.mkdir(exist_ok=True)
            f = dossier / f"{platform.node()}-{time.strftime('%Y%m%d-%H%M')}.pdf"
            rapport_pdf.creer(f, resultats, manuels, VERSION, PARTAGE / "embleme.png", technicien)
            texte = dg.texte_rapport(resultats, VERSION) + "\nTests manuels : " + ", ".join(f"{n} {e}" for n, e in manuels)
            ref = sy.envoyer_trace({"type": "diagnostic", "rapport": texte}, VERSION)
            self.ecrire("Rapport envoyé au Control Center." if ref else
                        "Rapport gardé sur la clé : il partira au Control Center à la prochaine connexion à Internet.")
            return f

        def fin(f):
            if f:
                self.ecrire(f"Rapport PDF : EvinTechGO/Rapports/{f.name}")
                sy.detacher(["firefox-esr", str(f)])
        self.tache("Rapport PDF", faire, fin)

    def _ouvrir_rapports(self):
        try:
            dossier = Path(sy.monter_cle()) / "EvinTechGO" / "Rapports"
            dossier.mkdir(exist_ok=True)
            sy.detacher(["pcmanfm", str(dossier)])
        except (sy.Erreur, OSError) as e:
            self.message("Dossier des rapports introuvable.", str(e))

    def _diagnostic(self, complet):
        def faire():
            resultats = dg.diagnostiquer(complet, avancement=lambda t: self.ecrire(f"Diagnostic : {t}"))
            texte = dg.texte_rapport(resultats, VERSION)
            try:
                dossier = Path(sy.monter_cle()) / "EvinTechGO" / "Rapports"
                dossier.mkdir(exist_ok=True)
                f = dossier / f"{platform.node()}-{time.strftime('%Y%m%d-%H%M')}.txt"
                f.write_text(texte + "\n", encoding="utf-8")
                self.ecrire(f"Rapport enregistré sur la clé : EvinTechGO/Rapports/{f.name}")
            except (sy.Erreur, OSError) as e:
                self.ecrire(f"Rapport non enregistré sur la clé : {e}")
            return resultats
        self.tache("Diagnostic", faire, self._afficher_diagnostic)

    def _afficher_diagnostic(self, resultats):
        if resultats is None:
            return
        self.derniers_resultats = resultats
        for enfant in self.resultats_diag.get_children():
            enfant.destroy()
        etat, phrase = dg.conclusion(resultats)
        self.verdict.set_text(phrase)
        classe = {dg.OK: "pastille-ok", dg.ATTENTION: "pastille-attn"}
        for r in sorted(resultats, key=lambda r: [dg.PANNE, dg.ABSENT, dg.ATTENTION, dg.OK].index(r.etat)):
            pastille = etiquette(dg.LIBELLES[r.etat], "pastille", classe.get(r.etat, "pastille-panne"), wrap=False)
            entete = Gtk.Box(spacing=10)
            entete.pack_start(etiquette(r.nom, "carte-titre", wrap=False), False, False, 0)
            entete.pack_end(pastille, False, False, 0)
            enfants = [entete]
            if r.modele:
                enfants.append(etiquette(r.modele, "gris", select=True))
            if r.mesures:
                enfants.append(etiquette("\n".join(r.mesures), select=True))
            if r.cause:
                enfants.append(etiquette(r.cause, "verdict"))
            if r.actions:
                enfants.append(etiquette("\n".join(("→ " + a) if not a.startswith("  ") else ("      " + a.strip())
                                                   for a in r.actions), "action", select=True))
            self.resultats_diag.pack_start(carte(None, *enfants, espacement=6), False, False, 0)
        self.resultats_diag.show_all()

    # Outils et à propos

    def _page_outils(self):
        p = self._page("Outils", None)
        for titre, texte, cmd in (
            ("Navigateur", "Rechercher une solution, télécharger un pilote", ["firefox-esr"]),
            ("Explorateur de fichiers", "Parcourir et copier", ["pcmanfm"]),
            ("Terminal", "Pour les techniciens", ["lxterminal"]),
            ("Éditeur de partitions", "Redimensionner, déplacer, créer des partitions", ["sudo", "-n", "-E", "gparted"]),
            ("Éditeur de texte", "Lire un rapport, modifier un fichier", ["mousepad"]),
        ):
            p.pack_start(carte(titre, etiquette(texte, "gris"), rangee(bouton("Ouvrir", lambda c=cmd: sy.detacher(c)))),
                         False, False, 0)
        return p

    def _page_apropos(self):
        p = self._page("À propos", None)
        logo = PARTAGE / "logo-structure.png"
        if logo.exists():
            p.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(logo), -1, 140, True)),
                         False, False, 0)
        p.pack_start(etiquette("EvinTechGO", "titre-page", xalign=0.5), False, False, 0)
        p.pack_start(etiquette(f"Version {VERSION}", xalign=0.5), False, False, 0)
        p.pack_start(etiquette("Vérification des mises à jour : se fait depuis l'application EvinTechGO sous Windows, "
                               "qui remplace EvinTechGO sur la clé.", "gris", xalign=0.5), False, False, 0)
        p.pack_start(carte(None, etiquette(MENTION),
                           etiquette("Start-up technologique de nouvelle génération portée par des jeunes volontaires · "
                                     "République de Guinée.", "gris"),
                           etiquette("Innover • Créer • Transformer", "or"),
                           etiquette("www.evintertech.com · support@evintertech.com", select=True)),
                     False, False, 0)
        p.pack_start(carte("Licences tierces",
                           etiquette("EvinTechGO repose sur le noyau Linux (GPLv2) et des logiciels libres de la "
                                     "distribution Debian, chacun sous sa licence (GPL, LGPL, MPL pour Firefox, etc.). "
                                     "Liste complète : /usr/share/doc. Outils inclus : NetworkManager, GParted, "
                                     "TestDisk et PhotoRec (GPL), wimlib (GPL/LGPL), ntfs-3g (GPL), smartmontools (GPL).",
                                     "gris")), False, False, 0)
        p.pack_start(etiquette(f"© {time.strftime('%Y')} EVINTERTECH. Tous droits réservés.", "gris", xalign=0.5),
                     False, False, 0)
        return p

    def _aide(self):
        d = Gtk.Dialog(title="Aide et support EVINTERTECH", transient_for=self, modal=True)
        d.set_default_size(640, 520)
        d.add_buttons("Fermer", Gtk.ResponseType.CLOSE)
        boite = d.get_content_area()
        boite.set_spacing(10)
        boite.set_border_width(18)
        boite.add(etiquette("Centre d'aide et support", "titre-page"))
        for q, r in (
            ("Pas d'Internet ?", "Branchez un câble réseau, ou page Internet › Rechercher › choisissez votre Wi-Fi."),
            ("Windows ne démarre plus ?", "Page Réparer Windows. Pour le démarrage lui-même : ISO Windows de la clé, "
                                          "Maj + F10, EvinTechGO\\Reparation\\Reparer-Windows.cmd."),
            ("Un logiciel réclame une DLL ?", "Page Réparer Windows › Fichier précis. Si la DLL n'est pas dans Windows, "
                                              "elle vient d'un logiciel à réinstaller depuis son éditeur."),
            ("Formater un disque ?", "Page Disques. Copiez d'abord les données (page Récupérer des données)."),
            ("PC ou Mac verrouillé par un compte Microsoft ou Apple ?",
             "Ces verrous sont des antivols de Microsoft et d'Apple : EvinTechGO ne les lève pas. Le propriétaire les débloque "
             "lui-même : account.live.com/password/reset (Microsoft), account.microsoft.com/devices/recoverykey (BitLocker), "
             "iforgot.apple.com ou facture d'achat auprès d'Apple."),
            ("Le PC est lent ou plante ?", "Page Diagnostic, puis Memtest86+ au redémarrage pour la mémoire."),
        ):
            boite.add(etiquette(q, "carte-titre"))
            boite.add(etiquette(r, "gris"))
        boite.add(etiquette("Support ouvert 24 h/24 : vos demandes arrivent à toute heure au Control Center EVINTERTECH ; "
                            "réponse aux heures d'ouverture.", "gris"))
        boite.add(etiquette("Contact : support@evintertech.com", "or", select=True))
        boite.add(rangee(
            bouton("Site EVINTERTECH", lambda: sy.detacher(["firefox-esr", "https://www.evintertech.com"])),
            bouton("Enregistrer le journal sur la clé", self._journal_vers_cle)))
        d.show_all()
        d.run()
        d.destroy()

    def _journal_vers_cle(self):
        tampon = self.journal.get_buffer()
        texte = tampon.get_text(tampon.get_start_iter(), tampon.get_end_iter(), False)
        def faire():
            dossier = Path(sy.monter_cle()) / "EvinTechGO" / "Rapports"
            dossier.mkdir(exist_ok=True)
            f = dossier / f"journal-{time.strftime('%Y%m%d-%H%M')}.txt"
            f.write_text(f"EvinTechGO {VERSION}\n\n{texte}", encoding="utf-8")
            return f.name
        self.tache("Enregistrement du journal", faire,
                   lambda n: self.ecrire(f"Journal enregistré : EvinTechGO/Rapports/{n}. Joignez-le à votre message au support."))


if __name__ == "__main__":
    Centre()
    Gtk.main()
