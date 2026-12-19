"""Rapport PDF professionnel d'analyse des performances d'un semestre.

Le document est strictement AGRÉGÉ : aucun identifiant ni nom d'étudiant n'y figure,
et les cellules de moins de MIN_GROUP_SIZE étudiants sont masquées.
Mise en page : ReportLab (A4) ; graphiques : matplotlib (rendu PNG en mémoire).
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_LEFT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,  # noqa: E402
                                Spacer, Table, TableStyle)

ENCRE = "#1D2B4F"
GRAPHITE = "#5B6475"
GRIS = "#8A94A8"
FILET = "#DDE2EA"
SURFACE = "#F2F4F7"
ROUGE = "#C8102E"
ROUGE_PALE = "#EBB3BC"
VERT = "#2F7D5B"
AMBRE = "#B7791F"
NIVEAUX = {"faible": VERT, "modéré": AMBRE, "élevé": ROUGE}

LARGEUR = A4[0] - 4 * cm

# ------------------------------------------------------------------ styles
S = {
    "titre": ParagraphStyle("titre", fontName="Times-Bold", fontSize=26, leading=30,
                            textColor=colors.HexColor(ENCRE), spaceAfter=6),
    "soustitre": ParagraphStyle("soustitre", fontName="Helvetica", fontSize=11.5, leading=16,
                                textColor=colors.HexColor(GRAPHITE), spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="Times-Bold", fontSize=16, leading=20,
                         textColor=colors.HexColor(ENCRE), spaceBefore=14, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Times-Bold", fontSize=12.5, leading=16,
                         textColor=colors.HexColor(ENCRE), spaceBefore=8, spaceAfter=4),
    "corps": ParagraphStyle("corps", fontName="Helvetica", fontSize=10, leading=14.5,
                            textColor=colors.HexColor("#1B2333"), alignment=TA_LEFT, spaceAfter=6),
    "petit": ParagraphStyle("petit", fontName="Helvetica", fontSize=8.5, leading=12,
                            textColor=colors.HexColor(GRAPHITE), spaceAfter=4),
    "puce": ParagraphStyle("puce", fontName="Helvetica", fontSize=10, leading=14.5, leftIndent=12,
                           bulletIndent=0, textColor=colors.HexColor("#1B2333"), spaceAfter=3),
    "chiffre": ParagraphStyle("chiffre", fontName="Times-Bold", fontSize=22, leading=24,
                              textColor=colors.HexColor(ENCRE)),
    "chiffre_rouge": ParagraphStyle("chiffre_rouge", fontName="Times-Bold", fontSize=22, leading=24,
                                    textColor=colors.HexColor(ROUGE)),
    "libelle": ParagraphStyle("libelle", fontName="Helvetica", fontSize=8.5, leading=11,
                              textColor=colors.HexColor(GRAPHITE)),
    "cellule": ParagraphStyle("cellule", fontName="Helvetica", fontSize=8.5, leading=11),
    "note": ParagraphStyle("note", fontName="Helvetica", fontSize=9, leading=13,
                           textColor=colors.HexColor(GRAPHITE), backColor=colors.HexColor(SURFACE),
                           borderPadding=(8, 10, 8, 10), spaceBefore=6, spaceAfter=10),
}


def fr(x, dec: int = 1, suffixe: str = "") -> str:
    if x is None:
        return "—"
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",") + suffixe


def esc(t) -> str:
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ------------------------------------------------------------------ graphiques
def _style_axes(ax) -> None:
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(FILET)
    ax.spines["bottom"].set_color(FILET)
    ax.tick_params(colors=GRAPHITE, labelsize=8)
    ax.yaxis.grid(True, color="#EEF1F5", linewidth=0.8)
    ax.set_axisbelow(True)


def _png(fig, largeur_cm: float) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    img = Image(buf, width=largeur_cm * cm, height=largeur_cm * cm * h / w)
    return img


def graphique_distribution(dist: list[dict]) -> Image:
    fig, ax = plt.subplots(figsize=(7.2, 2.7))
    labels = [d["intervalle"] for d in dist]
    vals = [d["effectif"] for d in dist]
    bornes = [int(lbl.strip("[]").split(";")[0]) for lbl in labels]
    ax.bar(labels, vals, color=[ROUGE_PALE if b < 10 else ENCRE for b in bornes], width=0.75)
    ax.axvline(4.5, color=ROUGE, linewidth=1.4)
    ax.text(4.4, max(vals) * 0.98, "seuil 10/20", color=ROUGE, fontsize=8, va="top", ha="right")
    ax.set_ylabel("nombre de notes", fontsize=8, color=GRAPHITE)
    _style_axes(ax)
    return _png(fig, 16.5)


def graphique_barres(noms: list[str], moyennes: list[float], titre_x: str = "moyenne sur 20") -> Image:
    n = len(noms)
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * n + 0.7))
    ordre = sorted(range(n), key=lambda i: moyennes[i])
    ys = [noms[i] for i in ordre]
    xs = [moyennes[i] for i in ordre]
    ax.barh(ys, xs, color=[ROUGE if v < 10 else ENCRE for v in xs], height=0.62)
    for y, v in enumerate(xs):
        ax.text(v + 0.15, y, fr(v, 2), va="center", fontsize=7.5, color=GRAPHITE)
    ax.axvline(10, color=ROUGE, linewidth=1.3)
    ax.set_xlim(0, 20)
    ax.set_xlabel(titre_x, fontsize=8, color=GRAPHITE)
    _style_axes(ax)
    ax.yaxis.grid(False)
    ax.xaxis.grid(True, color="#EEF1F5", linewidth=0.8)
    return _png(fig, 16.5)


def graphique_evolution(sems: list[str], moy: list[float], med: list[float]) -> Image:
    fig, ax = plt.subplots(figsize=(7.2, 2.5))
    ax.plot(sems, moy, marker="o", color=ENCRE, linewidth=2.2, label="moyenne")
    ax.plot(sems, med, marker="o", color=GRIS, linewidth=1.6, linestyle=":", label="médiane")
    for x, v in zip(sems, moy):
        ax.annotate(fr(v, 2), (x, v), textcoords="offset points", xytext=(0, 7), ha="center",
                    fontsize=7.5, color=ENCRE)
    ax.axhline(10, color=ROUGE, linewidth=1.3)
    lo = min(min(moy), min(med), 10) - 1
    hi = max(max(moy), max(med)) + 1.2
    ax.set_ylim(lo, hi)
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    _style_axes(ax)
    return _png(fig, 16.5)


def graphique_risque(par_groupe: list[dict]) -> Image:
    groupes = [g["groupe"] for g in par_groupe]
    fig, ax = plt.subplots(figsize=(7.2, 0.45 * len(groupes) + 0.9))
    gauche = [0] * len(groupes)
    for niv in ("faible", "modéré", "élevé"):
        vals = [g[niv] for g in par_groupe]
        ax.barh(groupes, vals, left=gauche, color=NIVEAUX[niv], height=0.6, label=niv)
        for i, v in enumerate(vals):
            if v:
                ax.text(gauche[i] + v / 2, i, str(v), ha="center", va="center", color="white",
                        fontsize=8, fontweight="bold")
        gauche = [a + b for a, b in zip(gauche, vals)]
    ax.invert_yaxis()
    ax.set_xlabel("étudiants", fontsize=8, color=GRAPHITE)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="lower right", bbox_to_anchor=(1, 1.0))
    _style_axes(ax)
    ax.yaxis.grid(False)
    return _png(fig, 16.5)


# ------------------------------------------------------------------ blocs
def releve(cases: list[tuple[str, str, bool]]) -> Table:
    """Rangée de chiffres clés séparés par des filets."""
    cells = [[Paragraph(esc(v), S["chiffre_rouge" if rouge else "chiffre"]) for v, _, rouge in cases],
             [Paragraph(esc(l), S["libelle"]) for _, l, _ in cases]]
    t = Table(cells, colWidths=[LARGEUR / len(cases)] * len(cases))
    t.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 1.2, colors.HexColor(ENCRE)),
        ("LINEBELOW", (0, -1), (-1, -1), 0.6, colors.HexColor(FILET)),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.6, colors.HexColor(FILET)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (0, -1), 0),
    ]))
    return t


def tableau(entetes: list[str], lignes: list[list], largeurs: list[float],
            rouges: set[tuple[int, int]] | None = None, droite_depuis: int = 1) -> Table:
    data = [[Paragraph(f"<b>{esc(h)}</b>", S["cellule"]) for h in entetes]]
    for ligne in lignes:
        data.append([Paragraph(esc(c), S["cellule"]) for c in ligne])
    t = Table(data, colWidths=[w * cm for w in largeurs], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(SURFACE)),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(ENCRE)),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(FILET)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("ALIGN", (droite_depuis, 1), (-1, -1), "RIGHT"),
    ]
    for (r, c) in rouges or set():
        style.append(("TEXTCOLOR", (c, r + 1), (c, r + 1), colors.HexColor(ROUGE)))
    t.setStyle(TableStyle(style))
    # Alignement à droite des paragraphes numériques
    for r in range(1, len(data)):
        for c in range(droite_depuis, len(entetes)):
            p = data[r][c]
            p.style = ParagraphStyle(f"d{r}{c}", parent=S["cellule"], alignment=2,
                                     textColor=colors.HexColor(ROUGE) if (r - 1, c) in (rouges or set())
                                     else colors.black)
    return t


# ------------------------------------------------------------------ document
def _pied(c, doc, meta: dict) -> None:
    c.saveState()
    c.setStrokeColor(colors.HexColor(FILET))
    c.setLineWidth(0.6)
    c.line(2 * cm, 1.55 * cm, A4[0] - 2 * cm, 1.55 * cm)
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.HexColor(GRAPHITE))
    c.drawString(2 * cm, 1.1 * cm, f"Rapport d'analyse — {meta['semestre']} — document agrégé, "
                                   "aucune donnée nominative — données fictives")
    c.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"page {doc.page}")
    c.restoreState()


def generer_pdf(ctx: dict) -> bytes:
    """ctx : contexte calculé par la route (indicateurs agrégés uniquement)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=2.2 * cm,
                            title=f"Rapport d'analyse des performances — {ctx['semestre']}",
                            author="Tableau de bord des performances académiques",
                            subject="Rapport agrégé de semestre")
    g = ctx["global"]
    sem = ctx["semestre"]
    k = ctx["min_effectif"]
    story: list = []

    # --- En-tête
    date = datetime.now(timezone.utc).strftime("%d/%m/%Y à %H:%M UTC")
    story += [
        Paragraph(f"Rapport d'analyse des performances, semestre {esc(sem)}", S["titre"]),
        Paragraph(f"Périmètre : {esc(ctx['perimetre'])}. Généré le {date} par un profil "
                  f"« {esc(ctx['role'])} ». Promotion {esc(ctx.get('promotion') or '—')}.", S["soustitre"]),
    ]
    story.append(releve([
        (str(g["effectif_etudiants"]), "étudiants", False),
        (fr(g["moyenne"], 2) + "/20", "moyenne des notes", (g["moyenne"] or 0) < 10),
        (fr(g["mediane"], 2) + "/20", "médiane", (g["mediane"] or 0) < 10),
        (fr(g["taux_validation"], 0, " %"), "notes à 10 ou plus", False),
        (fr(g["taux_reussite_semestre"], 0, " %"), "semestres validés (moyenne pondérée)", False),
    ]))

    # --- Synthèse
    story.append(Paragraph("Synthèse", S["h1"]))
    for phrase in ctx["synthese"]:
        story.append(Paragraph(phrase, S["puce"], bulletText="•"))

    # --- Distribution
    story.append(KeepTogether([
        Paragraph("Répartition des notes", S["h1"]),
        Paragraph(f"Notes finales du semestre (0,4 × contrôle continu + 0,6 × examen). "
                  f"Écart-type : {fr(g['ecart_type'], 2)} ; note minimale {fr(g['min'], 2)}, "
                  f"maximale {fr(g['max'], 2)}. En rose, les notes sous le seuil de validation.",
                  S["corps"]),
        graphique_distribution(ctx["distribution"]),
    ]))

    # --- Modules
    story.append(PageBreak())
    story.append(Paragraph("Résultats par module", S["h1"]))
    mods = [m for m in ctx["modules"] if not m.get("masque") and m.get("moyenne") is not None]
    if mods:
        story.append(Paragraph("Modules classés de la plus faible à la plus forte moyenne. "
                               "Le trait rouge marque le seuil de 10/20.", S["corps"]))
        story.append(graphique_barres([m["intitule"] for m in mods], [m["moyenne"] for m in mods]))
        story.append(Spacer(1, 6))
        lignes, rouges = [], set()
        for i, m in enumerate(sorted(mods, key=lambda x: x.get("code") or "")):
            lignes.append([m.get("code") or "", m["intitule"], fr(m.get("coefficient"), 0),
                           m.get("enseignant") or "—", str(m["effectif_etudiants"]),
                           fr(m["moyenne"], 2), fr(m["mediane"], 2), fr(m["taux_validation"], 0, " %"),
                           fr(m["absences_moyennes"], 1)])
            if m["moyenne"] < 10:
                rouges.add((i, 5))
        story.append(tableau(["Code", "Module", "Coef.", "Enseignant", "Étud.", "Moy.",
                              "Méd.", "Notes 10+", "Abs."], lignes,
                             [1.45, 4.0, 1.3, 2.9, 1.25, 1.3, 1.3, 1.6, 1.2], rouges, droite_depuis=4))

    # --- Groupes
    grp = [x for x in ctx["groupes"] if not x.get("masque")]
    masques = [x["groupe"] for x in ctx["groupes"] if x.get("masque")]
    bloc = [Paragraph("Résultats par groupe", S["h1"])]
    if grp:
        lignes = [[x["groupe"], str(x["effectif_etudiants"]), fr(x["moyenne"], 2), fr(x["mediane"], 2),
                   fr(x["ecart_type"], 2), fr(x["taux_validation"], 0, " %"), fr(x["absences_moyennes"], 1)]
                  for x in grp]
        bloc.append(tableau(["Groupe", "Étudiants", "Moyenne", "Médiane", "Écart-type", "Notes 10+",
                             "Abs. moy."], lignes, [2.2, 2.2, 2.2, 2.2, 2.2, 2.4, 2.0]))
    if masques:
        bloc.append(Paragraph(f"Non affichés (moins de {k} étudiants) : {esc(', '.join(masques))}.",
                              S["petit"]))
    story.append(KeepTogether(bloc))

    # --- Évolution
    evo = [e for e in ctx["evolution"] if not e.get("masque")]
    if len(evo) > 1:
        story.append(KeepTogether([
            Paragraph("Évolution d'un semestre à l'autre", S["h1"]),
            Paragraph("Moyenne et médiane des notes de chaque semestre disponible, sur le même périmètre.",
                      S["corps"]),
            graphique_evolution([e["semestre"] for e in evo], [e["moyenne"] for e in evo],
                                [e["mediane"] for e in evo]),
        ]))

    # --- Risque
    story.append(Paragraph("Risque pédagogique (vue agrégée)", S["h1"]))
    r = ctx.get("risque")
    if r and r["par_groupe"]:
        tot = r["total"]
        story.append(Paragraph(
            f"Estimation, à partir des résultats de {esc(sem)}, de la probabilité de ne pas valider le "
            f"semestre suivant. Sur {tot['n']} étudiants : <b>{tot['élevé']}</b> en niveau élevé "
            f"(60 % et plus), <b>{tot['modéré']}</b> en niveau modéré (30 à 60 %) et "
            f"<b>{tot['faible']}</b> en niveau faible. Seuls les effectifs par groupe figurent ici ; "
            "le détail individuel reste consultable dans l'application, selon les droits.", S["corps"]))
        story.append(KeepTogether([graphique_risque(r["par_groupe"])]))
        story.append(Paragraph(
            "<b>Estimation indicative, pas une décision.</b> Ce score repose uniquement sur des "
            "indicateurs de résultats et d'assiduité. Il sert à prioriser les échanges avec les "
            "étudiants ; la décision appartient à l'équipe pédagogique.", S["note"]))
    else:
        story.append(Paragraph("Estimation indisponible (modèle non chargé ou effectifs insuffisants).",
                               S["corps"]))

    # --- Modèle
    m = ctx.get("modele")
    if m:
        mo, ba = m["modele"], m["baseline"]
        lignes = [[lib, fr(ba[c], 3), fr(mo[c], 3)] for c, lib in
                  (("precision", "Précision"), ("rappel", "Rappel"), ("f1", "F1"), ("f2", "F2"),
                   ("roc_auc", "Aire sous la courbe ROC"), ("brier", "Score de Brier (plus bas = mieux)"))]
        cm_m, cm_b = mo["matrice_confusion"], ba["matrice_confusion"]
        story.append(KeepTogether([
            Paragraph("Fiabilité du modèle", S["h2"]),
            Paragraph(f"Régression logistique évaluée sur des données jamais vues "
                      f"({esc(m['decoupage']['test'].replace('->', ' vers '))}, "
                      f"{m['decoupage']['n_test']} observations), comparée à la règle simple "
                      f"« à risque si la moyenne est sous 10 ». Le modèle manque {cm_m[1][0]} étudiant(s) "
                      f"en difficulté sur {cm_m[1][0] + cm_m[1][1]}, contre {cm_b[1][0]} pour la règle simple.",
                      S["corps"]),
            tableau(["Indicateur", "Règle simple", "Modèle"], lignes, [8.0, 4.25, 4.25]),
            Spacer(1, 4),
            Paragraph(f"Variables utilisées : {esc(', '.join(m['features']))}. Variables jamais utilisées : "
                      f"{esc(', '.join(m['variables_exclues']))}.", S["petit"]),
        ]))

    # --- Méthodologie
    story.append(KeepTogether([
        Paragraph("Méthodologie et limites", S["h1"]),
        Paragraph("<b>Définitions.</b> Note finale = 0,4 × contrôle continu + 0,6 × examen. "
                  "Taux « notes 10+ » : part des notes de module à 10 ou plus. Semestre validé : "
                  "moyenne pondérée par les coefficients des modules à 10 ou plus.", S["corps"]),
        Paragraph(f"<b>Protection des données.</b> Document agrégé : aucun nom ni identifiant "
                  f"d'étudiant. Les groupes ou modules de moins de {k} étudiants sont masqués. "
                  "Chaque génération de rapport est enregistrée dans le journal d'audit.", S["corps"]),
        Paragraph("<b>Limites.</b> Données fictives générées pour la démonstration. Les estimations "
                  "de risque sont des probabilités calibrées sur les semestres passés, non des "
                  "certitudes, et ne tiennent compte d'aucune situation personnelle.", S["corps"]),
    ]))

    doc.build(story, onFirstPage=lambda c, d: _pied(c, d, ctx), onLaterPages=lambda c, d: _pied(c, d, ctx))
    return buf.getvalue()
