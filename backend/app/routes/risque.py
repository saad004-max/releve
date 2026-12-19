from __future__ import annotations

import sqlite3

import pandas as pd

from fastapi import APIRouter, Depends, Query

from backend.ai.features import FEATURES, agreger_semestres
from backend.ai.model import AVERTISSEMENT, ModeleIndisponible, get_modele

from ..database import get_db
from ..errors import ApiError, ok
from ..schemas import RisqueRequest
from ..security import (CurrentUser, audit, get_current_user, rate_limit_risque,
                        verifier_acces_groupe)
from ..services import stats

router = APIRouter(prefix="/api/v1", tags=["Risque pédagogique (IA)"])


def _modele():
    m = get_modele()
    if not m.disponible:
        raise ApiError(503, "Service de prédiction indisponible (modèle non chargé)")
    return m


def _noms(db, ids: list[str]) -> dict[str, str]:
    """Noms fictifs des étudiants demandés (appelé uniquement après le contrôle des droits)."""
    if not ids:
        return {}
    rows = db.execute(f"SELECT etudiant_id, prenom, nom FROM etudiants WHERE etudiant_id IN "
                      f"({','.join('?' * len(ids))})", ids).fetchall()
    return {r["etudiant_id"]: f"{r['prenom']} {r['nom']}" for r in rows}


def _indicateurs_etudiant(db, etudiant_id: str, semestre: str | None) -> tuple[dict, str, str]:
    rows = db.execute(
        "SELECT n.etudiant_id, n.groupe, n.semestre, n.note_finale, n.absences, n.taux_devoirs, "
        "COALESCE(c.coefficient, 1) AS coefficient FROM notes n "
        "LEFT JOIN cours c ON c.intitule = n.matiere AND c.semestre = n.semestre "
        "WHERE n.etudiant_id = ?", (etudiant_id,)).fetchall()
    if not rows:
        raise ApiError(404, f"Étudiant {etudiant_id} introuvable")
    agg = agreger_semestres(pd.DataFrame([dict(r) for r in rows]))
    if semestre:
        agg = agg[agg["semestre"] == semestre]
        if agg.empty:
            raise ApiError(404, f"Aucune note pour {etudiant_id} au semestre {semestre}")
    ligne = agg.iloc[-1]
    return {f: float(ligne[f]) for f in FEATURES}, str(ligne["groupe"]), str(ligne["semestre"])


@router.post("/evaluation-risque", summary="Estimer le risque pédagogique (indicatif)",
             dependencies=[Depends(rate_limit_risque)])
def evaluation_risque(body: RisqueRequest, db: sqlite3.Connection = Depends(get_db),
                      user: CurrentUser = Depends(get_current_user)):
    modele = _modele()
    if body.etudiant_id:
        ind, groupe, sem = _indicateurs_etudiant(db, body.etudiant_id, body.semestre)
        verifier_acces_groupe(user, groupe)
    else:
        ind, groupe, sem = body.indicateurs.model_dump(), None, body.semestre
    try:
        res = modele.predire(ind)
    except ModeleIndisponible as e:
        raise ApiError(503, str(e))
    db.execute("INSERT INTO predictions (etudiant_id, semestre_reference, probabilite, niveau, "
               "version_modele, utilisateur) VALUES (?, ?, ?, ?, ?, ?)",
               (body.etudiant_id, sem, res["probabilite"], res["niveau"], res["version_modele"],
                user.username))
    audit(db, user.username, "EVALUATION_RISQUE",
          {"etudiant_id": body.etudiant_id, "semestre": sem, "niveau": res["niveau"]})
    nom = _noms(db, [body.etudiant_id]).get(body.etudiant_id) if body.etudiant_id else None
    return ok({"etudiant_id": body.etudiant_id, "nom_complet": nom, "groupe": groupe,
               "semestre_reference": sem,
               "indicateurs": {k: round(v, 2) for k, v in ind.items()}, **res},
              "Estimation calculée — à interpréter par l'équipe pédagogique")


@router.get("/risques", summary="Vue d'ensemble des niveaux de risque d'un périmètre",
            dependencies=[Depends(rate_limit_risque)])
def risques(semestre: str = Query(..., pattern=r"^S[1-6]$"),
            groupe: str | None = Query(None, pattern=r"^G\d{1,2}$"),
            db: sqlite3.Connection = Depends(get_db),
            user: CurrentUser = Depends(get_current_user)):
    verifier_acces_groupe(user, groupe)
    modele = _modele()
    df = stats.charger_notes(db, None, None, groupe, user.groupes_autorises())
    if df.empty:
        return ok({"semestre": semestre, "repartition": {}, "etudiants": []})
    agg = agreger_semestres(df)
    agg = agg[agg["semestre"] == semestre]
    items = []
    noms = _noms(db, agg["etudiant_id"].tolist())
    for _, r in agg.iterrows():
        p = modele.predire({f: r[f] for f in FEATURES})
        aggravants = [f for f in p["facteurs"] if f["contribution"] > 0]
        items.append({"etudiant_id": r["etudiant_id"], "nom_complet": noms.get(r["etudiant_id"]),
                      "groupe": r["groupe"],
                      "moyenne": round(float(r["moyenne"]), 2), "probabilite": p["probabilite"],
                      "niveau": p["niveau"],
                      "facteur_principal": aggravants[0]["libelle"] if aggravants else "—"})
    items.sort(key=lambda x: x["probabilite"], reverse=True)
    rep = {n: sum(1 for i in items if i["niveau"] == n) for n in ("faible", "modéré", "élevé")}
    audit(db, user.username, "EVALUATION_RISQUE_LOT", {"semestre": semestre, "groupe": groupe,
                                                       "n": len(items)})
    return ok({"semestre": semestre, "groupe": groupe, "repartition": rep, "etudiants": items,
               "avertissement": AVERTISSEMENT})


@router.get("/modele/evaluation", summary="Rapport de validation du modèle")
def evaluation_modele(_: CurrentUser = Depends(get_current_user)):
    m = _modele()
    return ok(m.evaluation)
