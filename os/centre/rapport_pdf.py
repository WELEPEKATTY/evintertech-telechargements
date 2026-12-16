"""Rapport de diagnostic en PDF, à remettre au client : la machine, la conclusion,
chaque composant avec son état et ce qu'il faut faire, les tests manuels, un QR code
qui résume le tout, et la place pour la signature du technicien."""
import io
import time

import qrcode
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import diagnostic as dg

OR = colors.HexColor("#B8922A")
NOIR = colors.HexColor("#14171F")
GRIS = colors.HexColor("#5B6372")
COULEUR_ETAT = {dg.OK: colors.HexColor("#1E8E50"), dg.ATTENTION: colors.HexColor("#C26400"),
                dg.PANNE: colors.HexColor("#C62828"), dg.ABSENT: colors.HexColor("#C62828")}
COULEUR_MANUEL = {"ok": colors.HexColor("#1E8E50"), "défaut": colors.HexColor("#C62828"),
                  "absent": colors.HexColor("#5B6372")}

TEXTE = ParagraphStyle("texte", fontName="Helvetica", fontSize=9, leading=12, textColor=NOIR, alignment=TA_LEFT)
PETIT = ParagraphStyle("petit", parent=TEXTE, fontSize=8, leading=10, textColor=GRIS)
TITRE = ParagraphStyle("titre", parent=TEXTE, fontName="Helvetica-Bold", fontSize=18, leading=22)
SOUS_TITRE = ParagraphStyle("sous", parent=TEXTE, fontName="Helvetica-Bold", fontSize=11, leading=14,
                            textColor=OR, spaceBefore=10, spaceAfter=4)


def _echapper(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _actions_utiles(actions, n=4):
    """Les étapes propres à la panne, sans les précautions communes à toute ouverture du PC."""
    propres = [a.strip() for a in actions if a not in dg.AVANT_OUVERTURE]
    return propres[:n]


def _qr(resultats, conclusion, machine):
    resume = f"EVINTERTECH · {machine}\n{conclusion}\n" + "\n".join(
        f"{dg.LIBELLES[r.etat]} : {r.nom}" for r in resultats if r.etat != dg.OK)
    img = qrcode.make(resume[:900], box_size=4, border=1)
    tampon = io.BytesIO()
    img.save(tampon, format="PNG")
    tampon.seek(0)
    return Image(tampon, width=30 * mm, height=30 * mm)


def creer(chemin, resultats, manuels, version, logo=None, technicien=""):
    """manuels : liste de (nom, état) des tests manuels faits."""
    etat, conclusion = dg.conclusion(resultats)
    machine_c = next((r for r in resultats if r.nom == "Carte mère et BIOS"), None)
    machine = machine_c.modele if machine_c and machine_c.modele else "PC"
    serie = next((m.split(":", 1)[1].strip() for m in (machine_c.mesures if machine_c else [])
                  if m.startswith("Numéro de série")), "")

    doc = SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"Diagnostic {machine}", author="EVINTERTECH")
    elements = []

    entete_gauche = [Paragraph("Rapport de diagnostic", TITRE),
                     Paragraph(f"<b>{_echapper(machine)}</b>" + (f" · n° de série {_echapper(serie)}" if serie else ""), TEXTE),
                     Paragraph(f"Le {time.strftime('%d/%m/%Y à %H:%M')} · EvinTechGO {_echapper(version)}", PETIT)]
    logo_img = Image(str(logo), width=22 * mm, height=22 * mm, kind="proportional") if logo else ""
    entete = Table([[logo_img, entete_gauche, _qr(resultats, conclusion, machine)]],
                   colWidths=[26 * mm, None, 32 * mm])
    entete.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    elements += [entete, Spacer(1, 6)]

    cadre = Table([[Paragraph(f"<b>Conclusion</b><br/>{_echapper(conclusion)}", TEXTE)]], colWidths=[None])
    cadre.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.2, COULEUR_ETAT[etat]),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F8FA")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    elements.append(cadre)

    elements.append(Paragraph("Composants testés", SOUS_TITRE))
    lignes = [[Paragraph("<b>Composant</b>", TEXTE), Paragraph("<b>État</b>", TEXTE),
               Paragraph("<b>Constat</b>", TEXTE), Paragraph("<b>À faire</b>", TEXTE)]]
    ordre = [dg.PANNE, dg.ABSENT, dg.ATTENTION, dg.OK]
    for r in sorted(resultats, key=lambda r: ordre.index(r.etat)):
        constat = "<br/>".join(_echapper(m) for m in r.mesures[:4])
        if r.cause:
            constat = f"<b>{_echapper(r.cause)}</b><br/>" + constat
        a_faire = "<br/>".join("• " + _echapper(a) for a in _actions_utiles(r.actions)) if r.etat != dg.OK else ""
        lignes.append([Paragraph(f"<b>{_echapper(r.nom)}</b><br/><font size=7 color='#5B6372'>{_echapper(r.modele)}</font>", TEXTE),
                       Paragraph(f"<font color='{COULEUR_ETAT[r.etat].hexval()}'><b>{dg.LIBELLES[r.etat]}</b></font>", TEXTE),
                       Paragraph(constat, PETIT), Paragraph(a_faire, PETIT)])
    tableau = Table(lignes, colWidths=[38 * mm, 22 * mm, 60 * mm, None], repeatRows=1)
    tableau.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9DCE3")),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F3F6"))]))
    elements.append(tableau)

    if manuels:
        elements.append(Paragraph("Tests faits par le technicien", SOUS_TITRE))
        noms = {"ok": "Fonctionne", "défaut": "Défaut constaté", "absent": "Non détecté"}
        t = Table([[Paragraph(_echapper(n), TEXTE),
                    Paragraph(f"<font color='{COULEUR_MANUEL[e].hexval()}'><b>{noms[e]}</b></font>", TEXTE)]
                   for n, e in manuels], colWidths=[60 * mm, None])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9DCE3"))]))
        elements.append(t)

    elements += [Spacer(1, 14),
                 Table([[Paragraph(f"Technicien : {_echapper(technicien) or '……………………………………'}<br/><br/>Signature :", TEXTE),
                         Paragraph("Client :<br/><br/>Signature :", TEXTE)]], colWidths=[None, None]),
                 Spacer(1, 10),
                 Paragraph("Ce rapport décrit l'état du matériel au moment du test. Il ne remplace pas le devis "
                           "d'une réparation. Le QR code en haut à droite résume le rapport.", PETIT)]

    def pied(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(16 * mm, 9 * mm, "Développé par EVINTERTECH — Wélépèlèh Digital Solutions & StevGInterInc "
                                           "· support@evintertech.com · www.evintertech.com")
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {canvas.getPageNumber()}")
        for i, c in enumerate(("#CE1126", "#FCD116", "#009460")):
            canvas.setFillColor(colors.HexColor(c))
            canvas.rect(16 * mm + i * 20 * mm, 12.5 * mm, 20 * mm, 0.8 * mm, stroke=0, fill=1)
        canvas.restoreState()

    doc.build(elements, onFirstPage=pied, onLaterPages=pied)
    return chemin
