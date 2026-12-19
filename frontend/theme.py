"""Identité visuelle « relevé de notes ».

Papier blanc, encre marine pour les données, stylo rouge réservé à un seul usage :
le seuil de validation 10/20 et le niveau de risque élevé. Titres et chiffres en
Source Serif 4 (chiffres tabulaires), interface en Public Sans.
"""
from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

ENCRE = "#1D2B4F"
GRAPHITE = "#5B6475"
GRIS = "#8A94A8"
FILET = "#DDE2EA"
SURFACE = "#F2F4F7"
ROUGE = "#C8102E"          # stylo de correction : seuil 10/20, risque élevé
ROUGE_PALE = "#EBB3BC"
VERT = "#2F7D5B"
AMBRE = "#B7791F"
NIVEAUX = {"faible": VERT, "modéré": AMBRE, "élevé": ROUGE}
SERIF = "'Source Serif 4', Georgia, 'Times New Roman', serif"
SANS = "'Public Sans', 'Segoe UI', system-ui, sans-serif"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,500;8..60,600;8..60,700&display=swap');

.block-container {{ padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1280px; }}
h1, h2, h3 {{ font-family: {SERIF}; letter-spacing: -0.01em; color: {ENCRE}; }}
h1 {{ margin-bottom: 0 !important; }}

/* En-tête de page : titre à gauche, périmètre à droite */
.rn-entete {{ display: flex; align-items: baseline; justify-content: space-between; gap: 1.5rem;
             flex-wrap: wrap; margin-bottom: .35rem; }}
.rn-entete h1 {{ font-size: 2.1rem; line-height: 1.15; margin: 0; padding: 0; }}
.rn-perimetre {{ color: {GRAPHITE}; font-size: .92rem; }}
.rn-perimetre b {{ color: {ENCRE}; font-weight: 600; }}
.rn-intro {{ color: {GRAPHITE}; max-width: 68ch; margin: 0 0 1.4rem; font-size: .98rem; }}

/* Relevé : rangée de chiffres séparés par des filets, sans cartes */
.rn-releve {{ display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr));
             border-top: 1px solid {ENCRE}; border-bottom: 1px solid {FILET}; margin: .4rem 0 1.6rem; }}
.rn-case {{ padding: .9rem 1rem .85rem; border-left: 1px solid {FILET}; }}
.rn-case:first-child {{ border-left: none; padding-left: 0; }}
.rn-chiffre {{ font-family: {SERIF}; font-variant-numeric: tabular-nums lining-nums; font-size: 2.05rem;
              font-weight: 600; color: {ENCRE}; line-height: 1.05; }}
.rn-chiffre small {{ font-size: 1rem; color: {GRIS}; font-weight: 500; margin-left: .1rem; }}
.rn-chiffre.sous-seuil {{ color: {ROUGE}; }}
.rn-libelle {{ color: {GRAPHITE}; font-size: .86rem; margin-top: .3rem; line-height: 1.3; }}
@media (max-width: 900px) {{
  .rn-releve {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .rn-case {{ border-left: none; padding-left: 0; border-top: 1px solid {FILET}; }}
}}

/* Notes de contexte (avertissements, consignes) : fond teinté, pas de bandeau jaune */
.rn-note {{ background: {SURFACE}; border-radius: 6px; padding: .8rem 1rem; color: {GRAPHITE};
           font-size: .9rem; line-height: 1.45; margin: .6rem 0 1rem; max-width: 78ch; }}
.rn-note b {{ color: {ENCRE}; }}
.rn-note.prudence {{ background: #FBF1F2; }}
.rn-note.prudence b {{ color: {ROUGE}; }}

/* Pastilles de niveau */
.rn-pastille {{ display: inline-block; padding: .12rem .6rem; border-radius: 999px; font-size: .82rem;
               font-weight: 600; color: #fff; vertical-align: middle; }}

/* Estimation : chiffre + échelle à trois zones */
.rn-estimation {{ display: grid; grid-template-columns: auto 1fr; gap: 1.6rem; align-items: center; margin: .3rem 0 1rem; }}
.rn-proba {{ font-family: {SERIF}; font-size: 3.4rem; font-weight: 600; line-height: 1; color: {ENCRE};
            font-variant-numeric: tabular-nums lining-nums; }}
.rn-proba small {{ font-size: 1.4rem; color: {GRIS}; }}
.rn-echelle {{ position: relative; height: 10px; border-radius: 5px; margin: 1.4rem 0 .4rem;
              background: linear-gradient(90deg, {VERT} 0 30%, {AMBRE} 30% 60%, {ROUGE} 60% 100%); opacity: .9; }}
.rn-curseur {{ position: absolute; top: -7px; width: 3px; height: 24px; background: {ENCRE}; border-radius: 2px;
              box-shadow: 0 0 0 2px #fff; }}
.rn-graduations {{ display: flex; justify-content: space-between; color: {GRIS}; font-size: .78rem; }}
.rn-legende {{ color: {GRAPHITE}; font-size: .88rem; margin-top: .5rem; }}
.rn-pistes {{ margin: .3rem 0 0; padding-left: 1.1rem; }}
.rn-pistes li {{ margin-bottom: .35rem; }}

/* Connexion */
.stMarkdown .rn-marque, .rn-marque {{ font-family: {SERIF}; font-size: 3rem !important; font-weight: 600; color: {ENCRE}; line-height: 1.05 !important; margin: 0 !important; letter-spacing: -0.02em; }}
.stMarkdown .rn-sous-marque {{ color: {GRAPHITE}; margin: .8rem 0 1.8rem; max-width: 46ch; font-size: 1.05rem; }}

/* Barre latérale */
[data-testid="stSidebar"] .rn-utilisateur {{ padding: .2rem 0 .6rem; }}
[data-testid="stSidebar"] .rn-utilisateur b {{ font-family: {SERIF}; font-size: 1.15rem; color: {ENCRE}; }}
[data-testid="stSidebar"] .rn-utilisateur span {{ display: block; color: {GRAPHITE}; font-size: .85rem; margin-top: .15rem; }}

/* Titres de section, onglets, focus clavier */
.rn-section {{ font-family: {SERIF}; font-size: 1.25rem; font-weight: 600; color: {ENCRE}; margin: 1.6rem 0 .3rem; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 500; }}
button:focus-visible, [role="tab"]:focus-visible, input:focus-visible, a:focus-visible {{
  outline: 2px solid {ENCRE} !important; outline-offset: 2px; }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>
"""


def appliquer() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    _template_plotly()


def _template_plotly() -> None:
    if "releve" in pio.templates:
        pio.templates.default = "releve"
        return
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family=SANS, size=13, color=GRAPHITE),
        title=dict(font=dict(family=SERIF, size=17, color=ENCRE), x=0, xanchor="left", y=0.97),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        colorway=[ENCRE, GRIS, VERT, AMBRE, ROUGE],
        margin=dict(l=8, r=16, t=56, b=8),
        xaxis=dict(showgrid=False, linecolor=FILET, ticks="", zeroline=False, title_font=dict(size=12)),
        yaxis=dict(gridcolor="#EEF1F5", zeroline=False, linecolor="rgba(0,0,0,0)", title_font=dict(size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, title_text="",
                    font=dict(size=12)),
        hoverlabel=dict(bgcolor="#fff", bordercolor=FILET, font=dict(family=SANS, color=ENCRE)),
        bargap=0.25,
    )
    pio.templates["releve"] = t
    pio.templates.default = "releve"


def seuil(fig, axe: str = "x", valeur: float = 10, libelle: str = "seuil 10/20") -> None:
    """Le trait de stylo rouge : même rendu sur tous les graphiques."""
    kw = dict(line_color=ROUGE, line_width=1.5, annotation_text=libelle,
              annotation_font=dict(color=ROUGE, size=11))
    if axe == "x":
        fig.add_vline(x=valeur, annotation_position="top", **kw)
    else:
        fig.add_hline(y=valeur, annotation_position="top left", **kw)


def esc(x) -> str:
    return html.escape(str(x))


def entete(titre: str, perimetre: str | None = None, intro: str | None = None) -> None:
    p = f'<div class="rn-perimetre">{perimetre}</div>' if perimetre else ""
    st.markdown(f'<div class="rn-entete"><h1>{esc(titre)}</h1>{p}</div>', unsafe_allow_html=True)
    if intro:
        st.markdown(f'<p class="rn-intro">{esc(intro)}</p>', unsafe_allow_html=True)


def section(titre: str) -> None:
    st.markdown(f'<div class="rn-section">{esc(titre)}</div>', unsafe_allow_html=True)


def releve(cases: list[tuple[str, str, str, bool]]) -> None:
    """cases : (valeur, unité, libellé, sous_seuil)."""
    html_cases = "".join(
        f'<div class="rn-case"><div class="rn-chiffre{" sous-seuil" if rouge else ""}">{esc(v)}'
        f'{f"<small>{esc(u)}</small>" if u else ""}</div><div class="rn-libelle">{esc(l)}</div></div>'
        for v, u, l, rouge in cases)
    st.markdown(f'<div class="rn-releve" style="--n:{len(cases)}">{html_cases}</div>',
                unsafe_allow_html=True)


def note(texte_html: str, prudence: bool = False) -> None:
    st.markdown(f'<div class="rn-note{" prudence" if prudence else ""}">{texte_html}</div>',
                unsafe_allow_html=True)


def pastille(niveau: str) -> str:
    return f'<span class="rn-pastille" style="background:{NIVEAUX.get(niveau, GRIS)}">{esc(niveau)}</span>'


def nombre(x: float | None, dec: int = 1) -> str:
    if x is None:
        return "—"
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")
