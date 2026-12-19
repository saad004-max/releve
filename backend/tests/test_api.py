"""Tests d'intégration des endpoints, de sécurité, du service IA et de performance."""
from __future__ import annotations

import statistics
import time
from datetime import datetime, timedelta, timezone

import jwt

from .conftest import ROOT

import pandas as pd

ERREURS_CSV = (ROOT / "data" / "notes_erreurs.csv").read_bytes()
# Valeurs attendues calculées directement depuis les fichiers générés (indépendantes de l'API)
DF = pd.read_csv(ROOT / "data" / "notes_demo.csv")
ETUDIANTS = pd.read_csv(ROOT / "data" / "etudiants.csv")
N_NOTES = len(DF)
N_ETU = DF["etudiant_id"].nunique()
N_ETU_G12 = DF[DF.groupe.isin(["G1", "G2"])]["etudiant_id"].nunique()
ETU_G3 = DF[DF.groupe == "G3"]["etudiant_id"].min()


def upload(client, headers, contenu, nom="notes.csv", simulation=False, ctype="text/csv"):
    return client.post(f"/api/v1/imports/notes?simulation={str(simulation).lower()}",
                       headers=headers, files={"fichier": (nom, contenu, ctype)})


# ------------------------------------------------------------------ santé & format
def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True and body["data"]["modele_charge"] is True
    assert "X-Request-ID" in r.headers


def test_format_erreur_homogene(client, tokens):
    r = client.get("/api/v1/etudiants/ETU-9999/resultats", headers=tokens["admin"])
    assert r.status_code == 404
    assert r.json() == {"success": False, "error": {"code": "NOT_FOUND",
                        "message": "Étudiant ETU-9999 introuvable", "details": []}}


# ------------------------------------------------------------------ authentification
def test_sans_jeton_401(client):
    assert client.get("/api/v1/statistiques").status_code == 401


def test_jeton_invalide_401(client):
    r = client.get("/api/v1/statistiques", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_INVALID"


def test_jeton_expire_401(client):
    from backend.app.config import get_settings
    tok = jwt.encode({"sub": "admin", "role": "admin",
                      "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                     get_settings().secret_key, algorithm="HS256")
    r = client.get("/api/v1/statistiques", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_jeton_signature_falsifiee_401(client):
    tok = jwt.encode({"sub": "admin", "role": "admin"}, "x" * 40, algorithm="HS256")
    assert client.get("/api/v1/statistiques",
                      headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_login_invalide_puis_blocage_force_brute(client):
    for _ in range(5):
        assert client.post("/api/v1/auth/login",
                           json={"username": "prof_b", "password": "mauvais"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"username": "prof_b", "password": "Test-Prof-123"})
    assert r.status_code == 429


def test_me(client, tokens):
    d = client.get("/api/v1/auth/me", headers=tokens["prof_a"]).json()["data"]
    assert d == {"username": "prof_a", "role": "enseignant", "groupes": ["G1", "G2"]}


# ------------------------------------------------------------------ import
def test_import_reserve_admin(client, tokens):
    assert upload(client, tokens["prof_a"], ERREURS_CSV).status_code == 403
    assert upload(client, tokens["responsable"], ERREURS_CSV).status_code == 403


def test_import_valeurs_hors_echelle_et_doublons(client, tokens):
    r = upload(client, tokens["admin"], ERREURS_CSV, simulation=True)
    assert r.status_code == 201
    d = r.json()["data"]
    assert d["lignes_total"] == 8 and d["lignes_valides"] == 1 and d["lignes_rejetees"] == 7
    erreurs = " ".join(e for rej in d["rejets"] for e in rej["erreurs"])
    assert "hors échelle" in erreurs and "doublon" in erreurs and "manquante" in erreurs


def test_import_extension_taille_et_contenu(client, tokens):
    assert upload(client, tokens["admin"], b"x", nom="notes.xlsx").status_code == 415
    assert upload(client, tokens["admin"], b"a,b\n1,2\n").status_code == 400
    gros = b"a" * (3 * 1024 * 1024)
    assert upload(client, tokens["admin"], gros).status_code == 413


def test_import_complet_et_doublon_en_base(client, tokens, donnees_importees):
    assert donnees_importees["lignes_valides"] == N_NOTES
    assert donnees_importees["lignes_rejetees"] == 0
    # Ré-import du même fichier : toutes les lignes sont des doublons
    contenu = (ROOT / "data" / "notes_demo.csv").read_bytes()
    d = upload(client, tokens["admin"], contenu, simulation=True).json()["data"]
    assert d["lignes_valides"] == 0 and d["lignes_rejetees"] == N_NOTES


# ------------------------------------------------------------------ indicateurs & filtres
def test_statistiques_coherentes_avec_pandas(client, tokens, donnees_importees):
    import pandas as pd
    df = pd.read_csv(ROOT / "data" / "notes_demo.csv")
    df["note_finale"] = (0.4 * df.note_cc + 0.6 * df.note_examen).round(2)
    sub = df[(df.semestre == "S2") & (df.matiere == "Analyse 2")]
    d = client.get("/api/v1/statistiques", params={"semestre": "S2", "matiere": "Analyse 2"},
                   headers=tokens["responsable"]).json()["data"]
    assert d["indicateurs"]["effectif_etudiants"] == sub.etudiant_id.nunique()
    assert d["indicateurs"]["moyenne"] == round(sub.note_finale.mean(), 2)
    assert d["indicateurs"]["mediane"] == round(sub.note_finale.median(), 2)
    assert d["indicateurs"]["taux_validation"] == round((sub.note_finale >= 10).mean() * 100, 2)
    assert sum(b["effectif"] for b in d["distribution"]) == len(sub)


def test_filtres_et_agregations(client, tokens, donnees_importees):
    h = tokens["responsable"]
    tout = client.get("/api/v1/statistiques", headers=h).json()["data"]
    assert tout["indicateurs"]["nb_notes"] == N_NOTES
    g1 = client.get("/api/v1/statistiques?groupe=G1", headers=h).json()["data"]
    assert g1["indicateurs"]["nb_notes"] == int((DF.groupe == "G1").sum())
    assert {r["groupe"] for r in g1["par_groupe"]} == {"G1"}
    somme = sum(r["effectif_etudiants"] for r in tout["par_groupe"])
    assert somme == tout["indicateurs"]["effectif_etudiants"] == N_ETU
    comp = client.get("/api/v1/statistiques/comparaison?dimension=semestre", headers=h).json()
    assert [r["semestre"] for r in comp["data"]["resultats"]] == ["S1", "S2", "S3", "S4"]


def test_parametres_invalides_422(client, tokens):
    h = tokens["admin"]
    assert client.get("/api/v1/statistiques?semestre=S9", headers=h).status_code == 422
    assert client.get("/api/v1/statistiques/comparaison?dimension=age", headers=h).status_code == 422
    assert client.get("/api/v1/etudiants/abc/resultats", headers=h).status_code == 422


# ------------------------------------------------------------------ contrôle d'accès par groupe
def test_enseignant_groupe_non_autorise_403(client, tokens, donnees_importees):
    h = tokens["prof_a"]   # G1, G2
    assert client.get("/api/v1/statistiques?groupe=G3", headers=h).status_code == 403
    assert client.get(f"/api/v1/etudiants/{ETU_G3}/resultats", headers=h).status_code == 403  # G3
    assert client.post("/api/v1/evaluation-risque", json={"etudiant_id": ETU_G3},
                       headers=h).status_code == 403
    assert client.get("/api/v1/risques?semestre=S4&groupe=G4", headers=h).status_code == 403


def test_enseignant_perimetre_restreint(client, tokens, donnees_importees):
    d = client.get("/api/v1/statistiques", headers=tokens["prof_a"]).json()["data"]
    assert d["indicateurs"]["effectif_etudiants"] == N_ETU_G12
    assert {r["groupe"] for r in d["par_groupe"]} == {"G1", "G2"}
    lst = client.get("/api/v1/etudiants?taille=200", headers=tokens["prof_a"]).json()["data"]
    assert lst["total"] == N_ETU_G12 and all(e["groupe"] in ("G1", "G2") for e in lst["items"])


def test_fiche_autorisee(client, tokens, donnees_importees):
    r = client.get("/api/v1/etudiants/ETU-0001/resultats", headers=tokens["prof_a"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["groupe"] == "G1" and len(d["semestres"]) == 4
    assert len(d["semestres"][0]["notes"]) == 6
    attendu = ETUDIANTS.set_index("etudiant_id").loc["ETU-0001"]
    assert (d["nom"], d["prenom"]) == (attendu["nom"], attendu["prenom"])
    assert d["semestres"][0]["notes"][0]["coefficient"] > 0


def test_audit_reserve_admin(client, tokens, donnees_importees):
    assert client.get("/api/v1/audit", headers=tokens["prof_a"]).status_code == 403
    logs = client.get("/api/v1/audit", headers=tokens["admin"]).json()["data"]
    actions = {l["action"] for l in logs}
    assert "IMPORT_NOTES" in actions and "LOGIN_OK" in actions


# ------------------------------------------------------------------ service IA
def test_prediction_par_etudiant(client, tokens, donnees_importees):
    r = client.post("/api/v1/evaluation-risque", json={"etudiant_id": "ETU-0001"},
                    headers=tokens["prof_a"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert 0 <= d["probabilite"] <= 1
    assert d["niveau"] in ("faible", "modéré", "élevé")
    assert d["semestre_reference"] == "S4"
    assert d["facteurs"] and "avertissement" in d and "pas une décision" in d["avertissement"]


def test_prediction_indicateurs_cas_extremes(client, tokens):
    h = tokens["responsable"]
    fort = {"moyenne": 16, "note_min": 13, "nb_echecs": 0, "absences_total": 2,
            "taux_devoirs_moyen": 1.0, "evolution": 1}
    faible = {"moyenne": 6, "note_min": 2, "nb_echecs": 5, "absences_total": 40,
              "taux_devoirs_moyen": 0.3, "evolution": -3}
    p_fort = client.post("/api/v1/evaluation-risque", json={"indicateurs": fort}, headers=h).json()["data"]
    p_faible = client.post("/api/v1/evaluation-risque", json={"indicateurs": faible}, headers=h).json()["data"]
    assert p_fort["niveau"] == "faible" and p_faible["niveau"] == "élevé"
    assert p_faible["probabilite"] > p_fort["probabilite"]
    assert any("absences" in p.lower() or "assiduité" in p.lower() for p in p_faible["pistes_soutien"])


def test_prediction_monotone_sur_la_moyenne(client, tokens):
    base = {"note_min": 5, "nb_echecs": 2, "absences_total": 10, "taux_devoirs_moyen": 0.7,
            "evolution": 0}
    probas = [client.post("/api/v1/evaluation-risque",
                          json={"indicateurs": {**base, "moyenne": m}},
                          headers=tokens["admin"]).json()["data"]["probabilite"]
              for m in (6, 9, 12, 15)]
    assert probas == sorted(probas, reverse=True)


def test_prediction_entree_non_exploitable(client, tokens):
    h = tokens["admin"]
    assert client.post("/api/v1/evaluation-risque", json={}, headers=h).status_code == 422
    assert client.post("/api/v1/evaluation-risque",
                       json={"indicateurs": {"moyenne": 25}}, headers=h).status_code == 422
    incoherent = {"moyenne": 8, "note_min": 12, "nb_echecs": 0, "absences_total": 0,
                  "taux_devoirs_moyen": 0.5}
    assert client.post("/api/v1/evaluation-risque", json={"indicateurs": incoherent},
                       headers=h).status_code == 422
    assert client.post("/api/v1/evaluation-risque", json={"etudiant_id": "ETU-9999"},
                       headers=h).status_code == 404


def test_evaluation_jeu_separe(client, tokens):
    ev = client.get("/api/v1/modele/evaluation", headers=tokens["responsable"]).json()["data"]
    assert ev["decoupage"]["test"] == "S3->S4"
    assert ev["modele"]["rappel"] >= 0.8
    assert ev["modele"]["roc_auc"] >= 0.9
    assert ev["modele"]["f2"] >= ev["baseline"]["f2"]     # le modèle doit battre la baseline
    for sensible in ("sexe", "âge", "origine"):
        assert sensible not in ev["features"]


def test_vue_risques_lot(client, tokens, donnees_importees):
    d = client.get("/api/v1/risques?semestre=S4", headers=tokens["prof_a"]).json()["data"]
    n_s4 = DF[(DF.semestre == "S4") & DF.groupe.isin(["G1", "G2"])]["etudiant_id"].nunique()
    assert len(d["etudiants"]) == n_s4
    assert sum(d["repartition"].values()) == n_s4
    assert all(e["nom_complet"] for e in d["etudiants"])
    probas = [e["probabilite"] for e in d["etudiants"]]
    assert probas == sorted(probas, reverse=True)


def test_modele_indisponible_503(client, tokens):
    from backend.ai import model as mod
    inst = mod.get_modele()
    sauvegarde, inst._model = inst._model, None
    try:
        r = client.post("/api/v1/evaluation-risque", json={"etudiant_id": "ETU-0001"},
                        headers=tokens["admin"])
        assert r.status_code == 503
        assert client.get("/api/v1/health").json()["data"]["statut"] == "degrade"
    finally:
        inst._model = sauvegarde


# ------------------------------------------------------------------ export
def test_export_sans_donnees_identifiantes(client, tokens, donnees_importees):
    r = client.get("/api/v1/rapports/semestre?semestre=S4&format=csv", headers=tokens["responsable"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "ETU-" not in r.text
    js = client.get("/api/v1/rapports/semestre?semestre=S4", headers=tokens["responsable"]).text
    assert "ETU-" not in js
    logs = client.get("/api/v1/audit?action=EXPORT_RAPPORT", headers=tokens["admin"]).json()["data"]
    assert len(logs) >= 2


def test_export_perimetre_enseignant(client, tokens, donnees_importees):
    d = client.get("/api/v1/rapports/semestre?semestre=S1", headers=tokens["prof_b"]).json()["data"]
    assert {r["groupe"] for r in d["par_groupe"]} == {"G3", "G4"}


# ------------------------------------------------------------------ quotas
def test_quota_depasse_429(client, tokens, monkeypatch):
    from backend.app.config import get_settings
    monkeypatch.setattr(get_settings(), "risk_rate_limit_per_minute", 3)
    body = {"indicateurs": {"moyenne": 10, "note_min": 8, "nb_echecs": 1, "absences_total": 5,
                            "taux_devoirs_moyen": 0.8}}
    codes = [client.post("/api/v1/evaluation-risque", json=body, headers=tokens["admin"]).status_code
             for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# ------------------------------------------------------------------ secrets
def test_aucun_secret_dans_les_logs(client, tokens, env):
    contenu = (env / "test.log").read_text(encoding="utf-8")
    assert "Bearer" not in contenu and "Test-Admin-123" not in contenu
    logs = client.get("/api/v1/audit?limite=1000", headers=tokens["admin"]).text
    assert "Test-Admin-123" not in logs and "eyJ" not in logs


# ------------------------------------------------------------------ performance
def test_temps_de_reponse(client, tokens, donnees_importees):
    def mesurer(fn, n=30):
        t = []
        for _ in range(n):
            d = time.perf_counter(); fn(); t.append((time.perf_counter() - d) * 1000)
        t.sort()
        return statistics.mean(t), t[int(0.95 * len(t)) - 1]

    h = tokens["responsable"]
    moy_s, p95_s = mesurer(lambda: client.get("/api/v1/statistiques?semestre=S4", headers=h))
    moy_r, p95_r = mesurer(lambda: client.post("/api/v1/evaluation-risque",
                                               json={"etudiant_id": "ETU-0010"}, headers=h))
    print(f"\n[perf] statistiques : moy {moy_s:.1f} ms, p95 {p95_s:.1f} ms")
    print(f"[perf] evaluation-risque : moy {moy_r:.1f} ms, p95 {p95_r:.1f} ms")
    assert p95_s < 500 and p95_r < 500


# ------------------------------------------------------------------ noms fictifs : jamais hors des vues autorisées
def test_noms_absents_des_exports_et_du_journal(client, tokens, donnees_importees):
    noms = set(ETUDIANTS["nom"])
    for fmt in ("csv", "json"):
        txt = client.get(f"/api/v1/rapports/semestre?semestre=S4&format={fmt}",
                         headers=tokens["responsable"]).text
        assert not any(n in txt for n in noms)
    client.get("/api/v1/etudiants/ETU-0001/resultats", headers=tokens["admin"])
    journal = client.get("/api/v1/audit?limite=1000", headers=tokens["admin"]).text
    assert not any(n in journal for n in noms)


def test_liste_enseignant_ne_montre_que_ses_etudiants(client, tokens, donnees_importees):
    items = client.get("/api/v1/etudiants?taille=200", headers=tokens["prof_a"]).json()["data"]["items"]
    autorises = set(ETUDIANTS[ETUDIANTS.groupe.isin(["G1", "G2"])]["nom"])
    assert all(i["nom"] in autorises for i in items)


def test_catalogue_des_cours(client, tokens, donnees_importees):
    d = client.get("/api/v1/cours?semestre=S1", headers=tokens["prof_a"]).json()["data"]
    assert len(d["cours"]) == 6
    c = d["cours"][0]
    assert {"code", "intitule", "coefficient", "enseignant", "moyenne"} <= set(c)
    assert all(x["effectif_etudiants"] == N_ETU_G12 for x in d["cours"])


# ------------------------------------------------------------------ rapport PDF
def test_export_pdf_agrege_sans_identifiant(client, tokens, donnees_importees):
    import io

    from pypdf import PdfReader
    r = client.get("/api/v1/rapports/semestre?semestre=S4&format=pdf", headers=tokens["responsable"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"
    pdf = PdfReader(io.BytesIO(r.content))
    texte = " ".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages) >= 3
    assert "Synthèse" in texte and "Résultats par module" in texte and "Risque pédagogique" in texte
    assert "ETU-" not in texte
    assert not any(n in texte for n in set(ETUDIANTS["nom"]))
    logs = client.get("/api/v1/audit?action=EXPORT_RAPPORT", headers=tokens["admin"]).text
    assert '"format": "pdf"' in logs or "pdf" in logs


def test_export_pdf_perimetre_enseignant(client, tokens, donnees_importees):
    import io

    from pypdf import PdfReader
    r = client.get("/api/v1/rapports/semestre?semestre=S2&format=pdf", headers=tokens["prof_a"])
    texte = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "G1, G2" in texte and "G3" not in texte and "G4" not in texte
