from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query

from ..config import get_settings
from ..database import get_db
from ..errors import ok
from ..security import CurrentUser, get_current_user, verifier_acces_groupe
from ..services import stats

router = APIRouter(prefix="/api/v1", tags=["Statistiques"])


@router.get("/statistiques", summary="Indicateurs agrégés filtrables")
def statistiques(semestre: str | None = Query(None, pattern=r"^S[1-6]$"),
                 matiere: str | None = Query(None, max_length=60),
                 groupe: str | None = Query(None, pattern=r"^G\d{1,2}$"),
                 db: sqlite3.Connection = Depends(get_db),
                 user: CurrentUser = Depends(get_current_user)):
    verifier_acces_groupe(user, groupe)
    df = stats.charger_notes(db, semestre, matiere, groupe, user.groupes_autorises())
    k = get_settings().min_group_size
    return ok({
        "filtres": {"semestre": semestre, "matiere": matiere, "groupe": groupe},
        "perimetre": user.groupes_autorises() or "tous les groupes",
        "indicateurs": stats.indicateurs(df),
        "taux_reussite_semestre": stats.taux_reussite_semestre(df),
        "distribution": stats.distribution(df),
        "par_matiere": stats.comparaison(df, "matiere", k),
        "par_groupe": stats.comparaison(df, "groupe", k),
        "par_semestre": stats.comparaison(df, "semestre", k),
    })


@router.get("/statistiques/comparaison", summary="Comparer matières, groupes ou semestres")
def comparer(dimension: Literal["matiere", "groupe", "semestre"],
             semestre: str | None = Query(None, pattern=r"^S[1-6]$"),
             matiere: str | None = Query(None, max_length=60),
             groupe: str | None = Query(None, pattern=r"^G\d{1,2}$"),
             db: sqlite3.Connection = Depends(get_db),
             user: CurrentUser = Depends(get_current_user)):
    verifier_acces_groupe(user, groupe)
    df = stats.charger_notes(db, semestre, matiere, groupe, user.groupes_autorises())
    return ok({"dimension": dimension,
               "resultats": stats.comparaison(df, dimension, get_settings().min_group_size)})


@router.get("/referentiel", summary="Valeurs disponibles pour les filtres")
def referentiel(db: sqlite3.Connection = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    df = stats.charger_notes(db, groupes_autorises=user.groupes_autorises())
    return ok({"semestres": sorted(df["semestre"].unique().tolist()),
               "matieres": sorted(df["matiere"].unique().tolist()),
               "groupes": sorted(df["groupe"].unique().tolist())})


@router.get("/cours", summary="Catalogue des modules avec leurs indicateurs")
def cours(semestre: str | None = Query(None, pattern=r"^S[1-6]$"),
          groupe: str | None = Query(None, pattern=r"^G\d{1,2}$"),
          db: sqlite3.Connection = Depends(get_db),
          user: CurrentUser = Depends(get_current_user)):
    verifier_acces_groupe(user, groupe)
    sql, params = "SELECT * FROM cours", []
    if semestre:
        sql += " WHERE semestre = ?"; params.append(semestre)
    catalogue = [dict(r) for r in db.execute(sql + " ORDER BY semestre, code", params)]
    df = stats.charger_notes(db, semestre, None, groupe, user.groupes_autorises())
    k = get_settings().min_group_size
    res = {r["matiere"]: r for r in stats.comparaison(df, "matiere", k)} if not df.empty else {}
    for c in catalogue:
        r = res.get(c["intitule"])
        if df.empty or r is None:
            c.update({"effectif_etudiants": 0, "moyenne": None, "taux_validation": None, "masque": False})
        elif r.get("masque"):
            c.update({"masque": True})
        else:
            c.update({k2: r[k2] for k2 in ("effectif_etudiants", "moyenne", "mediane",
                                           "taux_validation", "absences_moyennes")} | {"masque": False})
    return ok({"semestre": semestre, "cours": catalogue})
