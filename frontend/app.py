"""Interface Streamlit — Tableau de bord intelligent des performances académiques.

Lancement : streamlit run frontend/app.py   (depuis la racine du projet ; l'API doit tourner sur API_URL)
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theme as T  # noqa: E402

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="Relevé — performances académiques", page_icon=":material/school:",
                   layout="wide")
T.appliquer()

AVERTISSEMENT = ("<b>Estimation indicative, pas une décision.</b> Ce score est calculé sur des "
                 "résultats et l'assiduité de données synthétiques. Il sert à ouvrir un échange avec "
                 "l'étudiant ; la décision appartient à l'équipe pédagogique.")
MATIERES = {"Mathematiques": "Mathématiques", "Bases de donnees": "Bases de données",
            "Reseaux": "Réseaux", "Programmation": "Programmation", "Anglais": "Anglais"}
COLONNES = {
    "matiere": st.column_config.TextColumn("Matière"),
    "groupe": st.column_config.TextColumn("Groupe"),
    "semestre": st.column_config.TextColumn("Semestre"),
    "effectif_etudiants": st.column_config.NumberColumn("Étudiants", format="%d"),
    "moyenne": st.column_config.NumberColumn("Moyenne /20", format="%.2f"),
    "mediane": st.column_config.NumberColumn("Médiane /20", format="%.2f"),
    "ecart_type": st.column_config.NumberColumn("Écart-type", format="%.2f"),
    "taux_validation": st.column_config.ProgressColumn("Notes ≥ 10", min_value=0, max_value=100,
                                                       format="%.0f %%"),
    "absences_moyennes": st.column_config.NumberColumn("Absences moy.", format="%.1f"),
}


def mat(m: str) -> str:
    return MATIERES.get(m, m)


def libelle_etudiant(e: dict) -> str:
    """« Prénom Nom (ETU-0001) » ; l'identifiant seul si le nom est inconnu."""
    if e.get("nom"):
        return f"{e['prenom']} {e['nom']} ({e['etudiant_id']})"
    return e["etudiant_id"]


# ------------------------------------------------------------------ client API
def api(method: str, path: str, **kwargs):
    headers = kwargs.pop("headers", {})
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    try:
        r = requests.request(method, f"{API_URL}{path}", headers=headers, timeout=30, **kwargs)
    except requests.RequestException:
        st.error(f"Le serveur de données ne répond pas à {API_URL}. "
                 "Démarrez-le avec : uvicorn backend.app.main:app", icon=":material/cloud_off:")
        st.stop()
    if r.status_code == 401 and st.session_state.get("token"):
        st.session_state.clear()
        st.session_state.message_connexion = "Votre session a expiré. Reconnectez-vous pour continuer."
        st.rerun()
    return r


def erreur(r) -> None:
    try:
        e = r.json()["error"]
        st.error(e["message"], icon=":material/error:")
        if e.get("details"):
            with st.expander("Détails"):
                st.json(e["details"])
    except Exception:
        st.error(f"La requête a échoué (code {r.status_code}).", icon=":material/error:")


def data(r):
    if r.ok:
        return r.json()["data"]
    erreur(r)
    return None


def perimetre_html() -> str:
    u = st.session_state.user
    if isinstance(u["groupes"], list):
        return f"Vos groupes : <b>{T.esc(', '.join(u['groupes']))}</b>"
    return "Périmètre : <b>tous les groupes</b>"


# ------------------------------------------------------------------ connexion
def page_connexion() -> None:
    _, centre, _ = st.columns([1, 1.25, 1])
    with centre:
        st.markdown('<div style="height:9vh"></div>', unsafe_allow_html=True)
        st.markdown('<p class="rn-marque">Relevé</p>'
                    '<p class="rn-sous-marque">Suivez les résultats de vos groupes, comparez les '
                    'matières et repérez tôt les étudiants qui ont besoin d\'un accompagnement.</p>',
                    unsafe_allow_html=True)
        if msg := st.session_state.pop("message_connexion", None):
            T.note(T.esc(msg))
        with st.form("login", border=False):
            u = st.text_input("Nom d'utilisateur", autocomplete="username")
            p = st.text_input("Mot de passe", type="password", autocomplete="current-password")
            if st.form_submit_button("Se connecter", type="primary", width="stretch"):
                r = api("POST", "/api/v1/auth/login", json={"username": u, "password": p})
                if r.ok:
                    st.session_state.token = r.json()["data"]["access_token"]
                    st.session_state.user = api("GET", "/api/v1/auth/me").json()["data"]
                    st.rerun()
                else:
                    erreur(r)
        T.note("Comptes de démonstration : <b>admin</b>, <b>responsable</b>, <b>prof_a</b> "
               "(groupes G1 et G2), <b>prof_b</b> (G3 et G4). Les mots de passe sont dans votre "
               "fichier <code>.env</code>. Toutes les données sont fictives.")


# ------------------------------------------------------------------ filtres communs
@st.cache_data(ttl=60, show_spinner=False)
def referentiel(token: str) -> dict:
    r = requests.get(f"{API_URL}/api/v1/referentiel",
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    return r.json()["data"] if r.ok else {"semestres": [], "matieres": [], "groupes": []}


def filtres(cle: str):
    ref = referentiel(st.session_state.token)
    c1, c2, c3, _ = st.columns([1, 1.3, 1, 1.2])
    sem = c1.selectbox("Semestre", ["Tous"] + ref["semestres"], key=f"{cle}_sem")
    m = c2.selectbox("Matière", ["Toutes"] + ref["matieres"], key=f"{cle}_mat", format_func=mat)
    grp = c3.selectbox("Groupe", ["Tous"] + ref["groupes"], key=f"{cle}_grp")
    return (None if sem == "Tous" else sem, None if m == "Toutes" else m,
            None if grp == "Tous" else grp)


def tableau_comparaison(lignes: list[dict], dim: str) -> pd.DataFrame:
    df = pd.DataFrame(lignes)
    if df.empty:
        return df
    visibles = df[~df["masque"]].copy()
    if dim == "matiere":
        visibles["matiere"] = visibles["matiere"].map(mat)
    cols = [dim, "effectif_etudiants", "moyenne", "mediane", "ecart_type", "taux_validation",
            "absences_moyennes"]
    return visibles[[c for c in cols if c in visibles.columns]]


def tableau(df: pd.DataFrame, **kw) -> None:
    st.dataframe(df, hide_index=True, width="stretch", column_config=COLONNES | kw.pop("cfg", {}), **kw)


# ------------------------------------------------------------------ tableau de bord
def page_tableau_de_bord() -> None:
    T.entete("Tableau de bord", perimetre_html())
    sem, m, grp = filtres("tdb")
    d = data(api("GET", "/api/v1/statistiques",
                 params={k: v for k, v in {"semestre": sem, "matiere": m, "groupe": grp}.items() if v}))
    if not d:
        return
    ind = d["indicateurs"]
    if not ind["nb_notes"]:
        T.note("Aucune note ne correspond à ces filtres. Élargissez le semestre, la matière ou le groupe.")
        return
    T.releve([
        (str(ind["effectif_etudiants"]), "", "étudiants", False),
        (T.nombre(ind["moyenne"], 2), "/20", "moyenne des notes", ind["moyenne"] < 10),
        (T.nombre(ind["mediane"], 2), "/20", "médiane", ind["mediane"] < 10),
        (T.nombre(ind["ecart_type"], 2), "", "écart-type", False),
        (T.nombre(ind["taux_validation"], 0), "%", "notes à 10 ou plus", False),
        (T.nombre(d["taux_reussite_semestre"], 0), "%", "semestres validés (moyenne ≥ 10)", False),
    ])

    c1, c2 = st.columns([1.05, 1], gap="large")
    dist = pd.DataFrame(d["distribution"])
    dist["borne"] = dist["intervalle"].str.extract(r"\[(\d+)").astype(int)
    dist["sous_seuil"] = dist["borne"] < 10
    fig = go.Figure(go.Bar(
        x=dist["intervalle"], y=dist["effectif"],
        marker_color=[T.ROUGE_PALE if s else T.ENCRE for s in dist["sous_seuil"]],
        hovertemplate="%{x} : %{y} notes<extra></extra>"))
    fig.update_layout(title="Répartition des notes finales", height=360, showlegend=False,
                      yaxis_title="nombre de notes", xaxis_title="note sur 20")
    fig.add_vline(x=4.5, line_color=T.ROUGE, line_width=1.5, annotation_text="seuil 10/20",
                  annotation_position="top", annotation_font=dict(color=T.ROUGE, size=11))
    c1.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    pm = tableau_comparaison(d["par_matiere"], "matiere")
    if not pm.empty:
        pm = pm.sort_values("moyenne")
        fig = go.Figure(go.Bar(
            x=pm["moyenne"], y=pm["matiere"], orientation="h",
            marker_color=[T.ROUGE if v < 10 else T.ENCRE for v in pm["moyenne"]],
            text=[f"{T.nombre(v, 1)}  ·  {T.nombre(t, 0)} % ≥ 10" for v, t in
                  zip(pm["moyenne"], pm["taux_validation"])],
            textposition="outside", cliponaxis=False,
            hovertemplate="%{y} : %{x:.2f}/20<extra></extra>"))
        fig.update_layout(title="Moyenne par module", height=max(360, 70 + 26 * len(pm)), showlegend=False,
                          xaxis=dict(range=[0, 20], title="moyenne sur 20", showgrid=True,
                                     gridcolor="#EEF1F5"), yaxis=dict(gridcolor="rgba(0,0,0,0)"))
        T.seuil(fig, "x")
        c2.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    T.section("Comparer")
    t1, t2, t3 = st.tabs(["Par matière", "Par groupe", "Par semestre"])
    for tab, dim in ((t1, "matiere"), (t2, "groupe"), (t3, "semestre")):
        with tab:
            df = tableau_comparaison(d[f"par_{dim}"], dim)
            if dim == "semestre" and len(df) > 1:
                g, t = st.columns([1, 1], gap="large")
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=df["semestre"], y=df["moyenne"], name="moyenne",
                                         mode="lines+markers", line=dict(color=T.ENCRE, width=2.5)))
                fig.add_trace(go.Scatter(x=df["semestre"], y=df["mediane"], name="médiane",
                                         mode="lines+markers", line=dict(color=T.GRIS, width=2, dash="dot")))
                fig.update_layout(title="Évolution d'un semestre à l'autre", height=300,
                                  yaxis=dict(range=[8, 14], title="sur 20"))
                T.seuil(fig, "y")
                g.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                with t:
                    tableau(df)
            else:
                tableau(df)
            masques = [str(r[dim]) for r in d[f"par_{dim}"] if r.get("masque")]
            if masques:
                st.caption(f"Non affichés car moins de 5 étudiants : {', '.join(masques)}.")


# ------------------------------------------------------------------ fiche étudiant
def page_fiche_etudiant() -> None:
    T.entete("Fiche étudiant", perimetre_html(),
             "Noms fictifs, générés pour la démonstration. Chaque consultation de fiche est "
             "enregistrée dans le journal.")
    ref = referentiel(st.session_state.token)
    c1, c2, _ = st.columns([1, 1.3, 1.9])
    grp = c1.selectbox("Groupe", ref["groupes"])
    lst = data(api("GET", "/api/v1/etudiants", params={"groupe": grp, "taille": 200}))
    if not lst or not lst["items"]:
        T.note("Aucun étudiant dans ce groupe.")
        return
    par_id = {e["etudiant_id"]: e for e in lst["items"]}
    etu = c2.selectbox("Étudiant", list(par_id), format_func=lambda i: libelle_etudiant(par_id[i]))
    d = data(api("GET", f"/api/v1/etudiants/{etu}/resultats"))
    if not d:
        return
    nom = f"{d['prenom']} {d['nom']}" if d.get("nom") else etu
    st.markdown(f'<div class="rn-section" style="margin-top:.4rem">{T.esc(nom)}</div>'
                f'<p class="rn-legende" style="margin-top:0">{T.esc(etu)}, groupe {T.esc(d["groupe"])}'
                f'{", promotion " + str(d["annee_entree"]) if d.get("annee_entree") else ""}</p>',
                unsafe_allow_html=True)
    der = d["semestres"][-1]
    T.releve([
        (T.nombre(der["moyenne_generale"], 2), "/20", f"moyenne en {der['semestre']}",
         der["moyenne_generale"] < 10),
        (str(len(der["matieres_non_validees"])), "", f"matières sous 10 en {der['semestre']}",
         len(der["matieres_non_validees"]) > 0),
        (str(der["absences_total"]), "", f"absences en {der['semestre']}", False),
        (str(sum(s["valide"] for s in d["semestres"])), f"/{len(d['semestres'])}", "semestres validés",
         False),
    ])
    sems = pd.DataFrame([{"semestre": s["semestre"], "moyenne": s["moyenne_generale"],
                          "absences": s["absences_total"],
                          "non_validees": ", ".join(mat(x) for x in s["matieres_non_validees"]) or "aucune"}
                         for s in d["semestres"]])
    c1, c2 = st.columns([1.1, 1], gap="large")
    fig = go.Figure(go.Scatter(
        x=sems["semestre"], y=sems["moyenne"], mode="lines+markers+text",
        text=[T.nombre(v, 1) for v in sems["moyenne"]], textposition="top center",
        line=dict(color=T.ENCRE, width=2.5),
        marker=dict(size=10, color=[T.ROUGE if v < 10 else T.ENCRE for v in sems["moyenne"]])))
    fig.update_layout(title="Moyenne pondérée par semestre", height=330, showlegend=False,
                      yaxis=dict(range=[0, 20], title="moyenne sur 20"))
    T.seuil(fig, "y")
    c1.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    with c2:
        T.section("Par semestre")
        tableau(sems, cfg={"absences": st.column_config.NumberColumn("Absences"),
                           "non_validees": st.column_config.TextColumn("Matières sous 10")})
        if st.button("Estimer le risque pour cet étudiant", icon=":material/insights:", type="primary"):
            st.session_state.risque_etu = etu
            st.switch_page(PAGES["risque"])
    T.section("Détail des notes")
    for s in reversed(d["semestres"]):
        with st.expander(f"{s['semestre']} — moyenne {T.nombre(s['moyenne_generale'], 2)}/20, "
                         f"{'validé' if s['valide'] else 'non validé'}", expanded=False):
            n = pd.DataFrame(s["notes"])
            n["matiere"] = n["matiere"].map(mat)
            n = n[[c for c in ("code", "matiere", "coefficient", "enseignant", "note_cc", "note_examen",
                               "note_finale", "absences", "taux_devoirs") if c in n.columns]]
            tableau(n, cfg={"code": st.column_config.TextColumn("Code", width="small"),
                            "coefficient": st.column_config.NumberColumn("Coef.", format="%g", width="small"),
                            "enseignant": st.column_config.TextColumn("Enseignant"),"note_cc": st.column_config.NumberColumn("Contrôle continu", format="%.2f"),
                            "note_examen": st.column_config.NumberColumn("Examen", format="%.2f"),
                            "note_finale": st.column_config.NumberColumn("Note finale", format="%.2f"),
                            "absences": st.column_config.NumberColumn("Absences"),
                            "taux_devoirs": st.column_config.ProgressColumn(
                                "Devoirs rendus", min_value=0, max_value=1, format="percent")})


# ------------------------------------------------------------------ risque
def afficher_prediction(p: dict) -> None:
    niv, proba = p["niveau"], p["probabilite"]
    c1, c2 = st.columns([1, 1.25], gap="large")
    with c1:
        st.markdown(
            f'<div class="rn-estimation"><div class="rn-proba">{round(proba * 100)}<small> %</small></div>'
            f'<div>{T.pastille(niv)}<div class="rn-legende">probabilité estimée de ne pas valider le '
            f'semestre suivant</div></div></div>'
            f'<div class="rn-echelle" role="img" aria-label="Échelle de risque : {round(proba * 100)} %, '
            f'niveau {T.esc(niv)}"><div class="rn-curseur" style="left:calc({proba * 100:.1f}% - 1.5px)"></div></div>'
            f'<div class="rn-graduations"><span>0 %</span><span>faible · 30 %</span>'
            f'<span>modéré · 60 %</span><span>élevé · 100 %</span></div>', unsafe_allow_html=True)
        pistes = "".join(f"<li>{T.esc(x)}</li>" for x in p["pistes_soutien"])
        T.section("Pistes de soutien")
        st.markdown(f'<p class="rn-legende" style="margin-top:0">À discuter en équipe pédagogique.</p>'
                    f'<ul class="rn-pistes">{pistes}</ul>', unsafe_allow_html=True)
    with c2:
        fac = pd.DataFrame(p["facteurs"]).sort_values("contribution")
        fig = go.Figure(go.Bar(
            x=fac["contribution"], y=fac["libelle"], orientation="h",
            marker_color=[T.ROUGE if c > 0 else T.VERT for c in fac["contribution"]],
            text=[f"valeur {T.nombre(v, 2)}" for v in fac["valeur"]], textposition="outside",
            cliponaxis=False, hovertemplate="%{y} : %{x:+.2f}<extra></extra>"))
        lim = max(abs(fac["contribution"]).max() * 1.6, 0.5)
        fig.update_layout(title="Ce qui pèse sur l'estimation", height=280, showlegend=False,
                          xaxis=dict(range=[-lim, lim], zeroline=True, zerolinecolor=T.GRAPHITE,
                                     title="← diminue le risque     augmente le risque →"))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        if p.get("indicateurs_informatifs"):
            st.caption("Également observé, non utilisé par le modèle : " +
                       ", ".join(f"{k.lower()} {T.nombre(v, 2)}" for k, v in p["indicateurs_informatifs"].items())
                       + ".")
        st.caption(f"Modèle {p['version_modele']}, signalement à partir de {round(p['seuil_decision'] * 100)} %.")


def page_risque() -> None:
    T.entete("Risque pédagogique", perimetre_html())
    T.note(AVERTISSEMENT, prudence=True)
    ref = referentiel(st.session_state.token)
    t1, t2, t3 = st.tabs(["Vue d'un groupe", "Un étudiant", "Simulation"])

    with t1:
        c1, c2, _ = st.columns([1, 1, 2.3])
        sem = c1.selectbox("Semestre observé", ref["semestres"],
                           index=max(len(ref["semestres"]) - 1, 0), key="r_sem")
        grp = c2.selectbox("Groupe", ["Tous"] + ref["groupes"], key="r_grp")
        params = {"semestre": sem} | ({"groupe": grp} if grp != "Tous" else {})
        d = data(api("GET", "/api/v1/risques", params=params))
        if d and d["etudiants"]:
            rep = d["repartition"]
            T.releve([(str(rep.get("élevé", 0)), "", "niveau élevé (60 % et plus)", rep.get("élevé", 0) > 0),
                      (str(rep.get("modéré", 0)), "", "niveau modéré (30 à 60 %)", False),
                      (str(rep.get("faible", 0)), "", "niveau faible (moins de 30 %)", False),
                      (str(len(d["etudiants"])), "", "étudiants évalués", False)])
            df = pd.DataFrame(d["etudiants"])
            g, t = st.columns([1, 1.3], gap="large")
            fig = px.histogram(df, x="probabilite", nbins=20, color="niveau",
                               color_discrete_map=T.NIVEAUX,
                               category_orders={"niveau": ["faible", "modéré", "élevé"]})
            fig.update_layout(title="Répartition des probabilités", height=360, bargap=0.08,
                              xaxis=dict(title="probabilité estimée", tickformat=".0%"),
                              yaxis_title="étudiants", legend_title_text="")
            g.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            t.dataframe(df[["nom_complet", "etudiant_id", "groupe", "moyenne", "probabilite", "niveau",
                            "facteur_principal"]],
                        hide_index=True, width="stretch", height=360, column_config={
                            "nom_complet": st.column_config.TextColumn("Étudiant"),
                            "etudiant_id": st.column_config.TextColumn("Identifiant", width="small"),
                            "groupe": st.column_config.TextColumn("Groupe", width="small"),
                            "moyenne": st.column_config.NumberColumn("Moyenne", format="%.2f", width="small"),
                            "probabilite": st.column_config.ProgressColumn(
                                "Probabilité", min_value=0, max_value=1, format="percent"),
                            "niveau": st.column_config.TextColumn("Niveau", width="small"),
                            "facteur_principal": st.column_config.TextColumn("Facteur principal", width="medium")})
        elif d:
            T.note("Aucun étudiant à évaluer pour ce semestre dans votre périmètre.")

    with t2:
        lst = data(api("GET", "/api/v1/etudiants", params={"taille": 200}))
        par_id = {e["etudiant_id"]: e for e in (lst or {}).get("items", [])}
        ids = list(par_id)
        if ids:
            defaut = st.session_state.get("risque_etu")
            c1, c2, c3 = st.columns([1.6, 1, 1.7], vertical_alignment="bottom")
            etu = c1.selectbox("Étudiant", ids, index=ids.index(defaut) if defaut in ids else 0,
                               format_func=lambda i: libelle_etudiant(par_id[i]))
            sem = c2.selectbox("Semestre observé", ["Le plus récent"] + ref["semestres"])
            if c3.button("Estimer le risque", type="primary") or defaut == etu:
                st.session_state.pop("risque_etu", None)
                body = {"etudiant_id": etu} | ({} if sem == "Le plus récent" else {"semestre": sem})
                p = data(api("POST", "/api/v1/evaluation-risque", json=body))
                if p:
                    st.caption(f"{p.get('nom_complet') or etu} ({etu}), groupe {p['groupe']}, "
                               f"à partir des résultats de {p['semestre_reference']}.")
                    afficher_prediction(p)

    with t3:
        st.markdown('<p class="rn-intro">Modifiez des indicateurs fictifs pour voir comment '
                    'l\'estimation réagit.</p>', unsafe_allow_html=True)
        c = st.columns(3, gap="large")
        moy = c[0].slider("Moyenne du semestre", 0.0, 20.0, 10.0, 0.25)
        nmin = c[0].slider("Note la plus basse", 0.0, 20.0, min(7.0, moy), 0.25)
        ech = c[1].number_input("Matières sous 10", 0, 30, 1)
        abs_ = c[1].number_input("Absences sur le semestre", 0, 1000, 10)
        td = c[2].slider("Part des devoirs rendus", 0.0, 1.0, 0.8, 0.05, format="%.2f")
        evo = c[2].slider("Écart avec le semestre précédent", -10.0, 10.0, 0.0, 0.25)
        if nmin > moy:
            T.note("La note la plus basse ne peut pas dépasser la moyenne : baissez-la pour lancer la simulation.")
        elif st.button("Simuler l'estimation"):
            p = data(api("POST", "/api/v1/evaluation-risque", json={"indicateurs": {
                "moyenne": moy, "note_min": nmin, "nb_echecs": int(ech), "absences_total": int(abs_),
                "taux_devoirs_moyen": td, "evolution": evo}}))
            if p:
                afficher_prediction(p)


# ------------------------------------------------------------------ cours
def page_cours() -> None:
    T.entete("Modules", perimetre_html(),
             "Catalogue du cursus : coefficients, volume horaire et enseignant, avec les résultats "
             "de vos groupes. Enseignants fictifs.")
    ref = referentiel(st.session_state.token)
    c1, c2, _ = st.columns([1, 1, 2.4])
    sem = c1.selectbox("Semestre", ref["semestres"], key="c_sem")
    grp = c2.selectbox("Groupe", ["Tous"] + ref["groupes"], key="c_grp")
    d = data(api("GET", "/api/v1/cours", params={"semestre": sem} | ({"groupe": grp} if grp != "Tous" else {})))
    if not d or not d["cours"]:
        T.note("Aucun module enregistré pour ce semestre.")
        return
    df = pd.DataFrame(d["cours"])
    visibles = df[df["moyenne"].notna()] if "moyenne" in df else df.iloc[0:0]
    if not visibles.empty:
        plus_dur = visibles.sort_values("moyenne").iloc[0]
        T.releve([
            (str(len(df)), "", f"modules en {sem}", False),
            (T.nombre(df["volume_horaire"].sum(), 0), " h", "volume horaire total", False),
            (T.nombre(plus_dur["moyenne"], 2), "/20", f"plus faible moyenne : {plus_dur['intitule']}",
             plus_dur["moyenne"] < 10),
        ])
        v = visibles.sort_values("moyenne")
        fig = go.Figure(go.Bar(
            x=v["moyenne"], y=v["intitule"], orientation="h",
            marker_color=[T.ROUGE if m < 10 else T.ENCRE for m in v["moyenne"]],
            text=[f"coef. {c:g}  ·  {T.nombre(t, 0)} % ≥ 10" for c, t in zip(v["coefficient"], v["taux_validation"])],
            textposition="outside", cliponaxis=False, hovertemplate="%{y} : %{x:.2f}/20<extra></extra>"))
        fig.update_layout(title=f"Moyenne par module, {sem}", height=60 + 52 * len(v), showlegend=False,
                          xaxis=dict(range=[0, 20], title="moyenne sur 20", showgrid=True, gridcolor="#EEF1F5"),
                          yaxis=dict(gridcolor="rgba(0,0,0,0)"))
        T.seuil(fig, "x")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    cols = [c for c in ("code", "intitule", "coefficient", "volume_horaire", "enseignant", "effectif_etudiants",
                        "moyenne", "mediane", "taux_validation", "absences_moyennes") if c in df.columns]
    tableau(df[cols], cfg={"code": st.column_config.TextColumn("Code", width="small"),
                           "intitule": st.column_config.TextColumn("Module"),
                           "coefficient": st.column_config.NumberColumn("Coef.", format="%g", width="small"),
                           "volume_horaire": st.column_config.NumberColumn("Heures", format="%d h", width="small"),
                           "enseignant": st.column_config.TextColumn("Enseignant")})


# ------------------------------------------------------------------ modèle
def page_modele() -> None:
    T.entete("Validation du modèle")
    ev = data(api("GET", "/api/v1/modele/evaluation"))
    if not ev:
        return
    dec, mo, ba = ev["decoupage"], ev["modele"], ev["baseline"]
    cm, cb = mo["matrice_confusion"], ba["matrice_confusion"]
    fleche = lambda t: T.esc(t.replace("->", " → "))  # noqa: E731
    st.markdown(f'<p class="rn-intro">Entraîné sur les passages {fleche(dec["entrainement"])} '
                f'({dec["n_train"]} observations), évalué sur {fleche(dec["test"])} '
                f'({dec["n_test"]} observations jamais vues). Comparé à une règle simple : '
                f'« à risque si la moyenne est sous 10 ».</p>', unsafe_allow_html=True)
    T.releve([
        (f"{cm[1][0]}", f" sur {cm[1][0] + cm[1][1]}", f"étudiants en difficulté manqués (règle simple : {cb[1][0]})", False),
        (T.nombre(mo["rappel"] * 100, 0), "%", "rappel", False),
        (T.nombre(mo["precision"] * 100, 0), "%", "précision", False),
        (T.nombre(mo["roc_auc"], 3), "", "aire sous la courbe ROC", False),
        (T.nombre(mo["brier"], 3), "", "score de Brier (plus bas = mieux calibré)", False),
    ])
    met = [("precision", "Précision"), ("rappel", "Rappel"), ("f1", "F1"), ("f2", "F2"), ("roc_auc", "ROC-AUC")]
    c1, c2 = st.columns([1.2, 1], gap="large")
    fig = go.Figure()
    fig.add_trace(go.Bar(name="Règle simple (moyenne < 10)", x=[l for _, l in met],
                         y=[ba[k] for k, _ in met], marker_color=T.GRIS))
    fig.add_trace(go.Bar(name="Régression logistique", x=[l for _, l in met],
                         y=[mo[k] for k, _ in met], marker_color=T.ENCRE,
                         text=[T.nombre(mo[k], 2) for k, _ in met], textposition="outside"))
    fig.update_layout(title="Comparaison sur le jeu de test", barmode="group", height=360,
                      yaxis=dict(range=[0.6, 1.02], tickformat=".2f"))
    c1.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    cal = ev["calibration"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name="calibration parfaite",
                             line=dict(dash="dot", color=T.GRIS, width=1.5)))
    fig.add_trace(go.Scatter(x=cal["proba_moyenne_predite"], y=cal["frequence_observee"],
                             mode="lines+markers", name="modèle", line=dict(color=T.ENCRE, width=2.5),
                             marker=dict(size=9)))
    fig.update_layout(title="Calibration", height=360, xaxis=dict(title="probabilité prédite", range=[0, 1]),
                      yaxis=dict(title="fréquence observée", range=[0, 1]))
    c2.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    c1, c2 = st.columns([1, 1.2], gap="large")
    with c1:
        T.section("Matrice de confusion")
        tab = pd.DataFrame({"": ["Réellement validé", "Réellement non validé"],
                            "Prédit sans risque": [cm[0][0], cm[1][0]],
                            "Prédit à risque": [cm[0][1], cm[1][1]]})
        st.dataframe(tab, hide_index=True, width="stretch")
        st.caption(f"Seuil de signalement : {round(ev['seuil_decision'] * 100)} %. "
                   f"Variables retenues : {', '.join(ev['features'])}.")
    with c2:
        T.section("Garde-fous")
        T.note(f"<b>Variables jamais utilisées :</b> {T.esc(', '.join(ev['variables_exclues']))}.<br>"
               f"<b>Sélection :</b> {fleche(ev['selection']['methode'])}.<br>"
               f"<b>Limite :</b> {T.esc(ev['avertissement'])}")


# ------------------------------------------------------------------ rapports
def page_rapports() -> None:
    T.entete("Rapports", perimetre_html(),
             "Rapports agrégés, sans aucun identifiant d'étudiant. Chaque téléchargement est enregistré.")
    ref = referentiel(st.session_state.token)
    c1, _ = st.columns([1, 3.4])
    sem = c1.selectbox("Semestre", ref["semestres"], index=max(len(ref["semestres"]) - 1, 0))
    d = data(api("GET", "/api/v1/rapports/semestre", params={"semestre": sem}))
    if not d:
        return
    g = d["global"]
    T.releve([(str(g["effectif_etudiants"]), "", "étudiants", False),
              (T.nombre(g["moyenne"], 2), "/20", "moyenne", g["moyenne"] < 10),
              (T.nombre(g["taux_validation"], 0), "%", "notes à 10 ou plus", False),
              (T.nombre(g["taux_reussite_semestre"], 0), "%", "semestres validés", False)])
    tableau(tableau_comparaison(d["par_matiere"], "matiere"))
    T.section("Télécharger")
    st.markdown('<p class="rn-legende" style="margin-top:0">Le rapport PDF est mis en page pour être '
                'imprimé ou transmis : synthèse rédigée, graphiques, tableaux par module et par groupe, '
                'évolution, risque agrégé et fiabilité du modèle.</p>', unsafe_allow_html=True)
    c1, c2, c3, _ = st.columns([1.3, 1, 1, 1.6])
    if c1.button("Préparer le rapport PDF", type="primary", icon=":material/picture_as_pdf:",
                 width="stretch"):
        with st.spinner("Mise en page du rapport…"):
            r = api("GET", "/api/v1/rapports/semestre", params={"semestre": sem, "format": "pdf"})
        if r.ok:
            st.session_state[f"pdf_{sem}"] = r.content
        else:
            erreur(r)
    if st.session_state.get(f"pdf_{sem}"):
        c1.download_button("Télécharger le PDF", st.session_state[f"pdf_{sem}"],
                           f"rapport_{sem}.pdf", "application/pdf", icon=":material/download:",
                           width="stretch")
    r = api("GET", "/api/v1/rapports/semestre", params={"semestre": sem, "format": "csv"})
    if r.ok:
        c2.download_button("CSV", r.content, f"rapport_{sem}.csv", "text/csv",
                           icon=":material/download:", width="stretch")
    c3.download_button("JSON", json.dumps(d, ensure_ascii=False, indent=2),
                       f"rapport_{sem}.json", "application/json", icon=":material/download:",
                       width="stretch")


# ------------------------------------------------------------------ import
def page_import() -> None:
    T.entete("Importer des notes",
             intro="Fichier CSV en UTF-8, 2 Mo au maximum, avec les colonnes etudiant_id, groupe, "
                   "semestre, matiere, note_cc, note_examen, absences, taux_devoirs.")
    f = st.file_uploader("Fichier CSV", type=["csv"], label_visibility="collapsed")
    if f:
        contenu = f.getvalue()
        try:
            T.section("Aperçu")
            st.dataframe(pd.read_csv(io.BytesIO(contenu), nrows=10), width="stretch", hide_index=True)
        except Exception:
            T.note("Aperçu impossible : le fichier ne semble pas être un CSV valide.")
        c1, c2, _ = st.columns([1.1, 1.1, 2])
        actions = [(c1, True, "Vérifier sans importer", "secondary"),
                   (c2, False, "Importer les lignes valides", "primary")]
        for col, sim, lib, typ in actions:
            if col.button(lib, type=typ, width="stretch"):
                r = api("POST", "/api/v1/imports/notes", params={"simulation": str(sim).lower()},
                        files={"fichier": (f.name, contenu, "text/csv")})
                d = data(r)
                if d:
                    if not sim:
                        st.success(f"Import terminé : {d['lignes_valides']} lignes ajoutées.",
                                   icon=":material/check_circle:")
                        referentiel.clear()
                    T.releve([(str(d["lignes_total"]), "", "lignes lues", False),
                              (str(d["lignes_valides"]), "", "valides" if sim else "importées", False),
                              (str(d["lignes_rejetees"]), "", "rejetées", d["lignes_rejetees"] > 0)])
                    if d["rejets"]:
                        T.section("Lignes à corriger")
                        st.dataframe(pd.DataFrame([{"ligne": x["ligne"], "etudiant": x["etudiant_id"],
                                                    "erreurs": " ; ".join(x["erreurs"])} for x in d["rejets"]]),
                                     hide_index=True, width="stretch", column_config={
                                         "ligne": st.column_config.NumberColumn("Ligne", format="%d"),
                                         "etudiant": "Étudiant", "erreurs": "À corriger"})
    hist = data(api("GET", "/api/v1/imports"))
    if hist:
        T.section("Imports précédents")
        st.dataframe(pd.DataFrame(hist)[["date_import", "fichier", "utilisateur", "lignes_valides",
                                         "lignes_rejetees"]],
                     hide_index=True, width="stretch", column_config={
                         "date_import": "Date", "fichier": "Fichier", "utilisateur": "Par",
                         "lignes_valides": "Importées", "lignes_rejetees": "Rejetées"})


# ------------------------------------------------------------------ audit
ACTIONS = {"LOGIN_OK": "Connexion", "LOGIN_ECHEC": "Connexion refusée", "IMPORT_NOTES": "Import de notes",
           "CONSULTATION_FICHE": "Consultation de fiche", "EVALUATION_RISQUE": "Estimation individuelle",
           "EVALUATION_RISQUE_LOT": "Estimation d'un groupe", "EXPORT_RAPPORT": "Téléchargement de rapport",
           "CREATION_COMPTE": "Création de compte"}


def page_audit() -> None:
    T.entete("Journal d'activité", intro="Opérations sensibles enregistrées par le serveur, les plus récentes en premier.")
    c1, _ = st.columns([1.2, 3.2])
    action = c1.selectbox("Type d'opération", ["Toutes"] + list(ACTIONS),
                          format_func=lambda a: ACTIONS.get(a, a))
    d = data(api("GET", "/api/v1/audit",
                 params={"limite": 500} | ({} if action == "Toutes" else {"action": action})))
    if d:
        df = pd.DataFrame(d)
        df["action"] = df["action"].map(lambda a: ACTIONS.get(a, a))
        st.dataframe(df[["horodatage", "utilisateur", "action", "details"]], hide_index=True,
                     width="stretch", height=520, column_config={
                         "horodatage": "Date (UTC)", "utilisateur": "Utilisateur",
                         "action": "Opération", "details": "Détails"})


# ------------------------------------------------------------------ navigation
PAGES: dict[str, st.Page] = {}


def main() -> None:
    if "token" not in st.session_state:
        st.navigation([st.Page(page_connexion, title="Connexion", url_path="connexion")],
                      position="hidden").run()
        return
    user = st.session_state.user
    PAGES.update({
        "tdb": st.Page(page_tableau_de_bord, title="Tableau de bord", icon=":material/space_dashboard:",
                       url_path="tableau-de-bord", default=True),
        "fiche": st.Page(page_fiche_etudiant, title="Fiche étudiant", icon=":material/person:",
                         url_path="fiche"),
        "cours": st.Page(page_cours, title="Modules", icon=":material/menu_book:", url_path="modules"),
        "risque": st.Page(page_risque, title="Risque pédagogique", icon=":material/insights:",
                          url_path="risque"),
        "rapports": st.Page(page_rapports, title="Rapports", icon=":material/description:",
                            url_path="rapports"),
        "modele": st.Page(page_modele, title="Validation du modèle", icon=":material/fact_check:",
                          url_path="modele"),
    })
    nav = {"Suivi": [PAGES[k] for k in ("tdb", "fiche", "cours", "risque", "rapports")],
           "Modèle": [PAGES["modele"]]}
    if user["role"] == "admin":
        PAGES["import"] = st.Page(page_import, title="Importer des notes", icon=":material/upload_file:",
                                  url_path="import")
        PAGES["audit"] = st.Page(page_audit, title="Journal d'activité", icon=":material/history:",
                                 url_path="audit")
        nav["Administration"] = [PAGES["import"], PAGES["audit"]]
    roles = {"admin": "Administrateur", "responsable": "Responsable pédagogique", "enseignant": "Enseignant"}
    with st.sidebar:
        st.markdown(f'<div class="rn-utilisateur"><b>{T.esc(user["username"])}</b>'
                    f'<span>{roles.get(user["role"], user["role"])}</span></div>', unsafe_allow_html=True)
    page = st.navigation(nav, position="sidebar")
    with st.sidebar:
        st.divider()
        if st.button("Se déconnecter", icon=":material/logout:", width="stretch"):
            st.session_state.clear()
            st.rerun()
    page.run()


main()
