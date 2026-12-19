from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse

from backend.ai.features import FEATURES, agreger_semestres
from backend.ai.model import get_modele

from ..config import get_settings
from ..database import get_db
from ..errors import ApiError, ok
from ..security import CurrentUser, audit, get_current_user, require_roles
from ..services import stats
from ..services.rapport_pdf import fr, generer_pdf

router = APIRouter(prefix="/api/v1", tags=["Rapports & audit"])


@router.get("/rapports/semestre",
            summary="Rapport agrégé de semestre (JSON, CSV ou PDF, sans identifiant)")
def rapport_semestre(semestre: str = Query(..., pattern=r"^S[1-6]$"),
                     format: Literal["json", "csv", "pdf"] = "json",
                     db: sqlite3.Connection = Depends(get_db),
                     user: CurrentUser = Depends(get_current_user)):
    df = stats.charger_notes(db, semestre=semestre, groupes_autorises=user.groupes_autorises())
    if df.empty:
        raise ApiError(404, f"Aucune donnée pour le semestre {semestre} dans votre périmètre")
    k = get_settings().min_group_size
    rapport = {
        "semestre": semestre,
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "genere_par_role": user.role,
        "perimetre": user.groupes_autorises() or "tous les groupes",
        "global": {**stats.indicateurs(df), "taux_reussite_semestre": stats.taux_reussite_semestre(df)},
        "par_matiere": stats.comparaison(df, "matiere", k),
        "par_groupe": stats.comparaison(df, "groupe", k),
        "distribution": stats.distribution(df),
        "note": "Rapport agrégé : aucune donnée identifiante. Cellules < "
                f"{k} étudiants masquées.",
    }
    audit(db, user.username, "EXPORT_RAPPORT", {"semestre": semestre, "format": format})
    if format == "json":
        return ok(rapport, "Rapport généré")
    if format == "pdf":
        contenu = generer_pdf(_contexte_pdf(db, user, semestre, df, rapport, k))
        return Response(contenu, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="rapport_{semestre}.pdf"'})

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["niveau", "valeur", "effectif_etudiants", "moyenne", "mediane", "ecart_type",
                "taux_validation_%", "absences_moyennes"])
    g = rapport["global"]
    w.writerow(["global", semestre, g["effectif_etudiants"], g["moyenne"], g["mediane"],
                g["ecart_type"], g["taux_validation"], g["absences_moyennes"]])
    for dim in ("matiere", "groupe"):
        for r in rapport[f"par_{dim}"]:
            if r["masque"]:
                w.writerow([dim, r[dim], "masqué", "", "", "", "", ""])
            else:
                w.writerow([dim, r[dim], r["effectif_etudiants"], r["moyenne"], r["mediane"],
                            r["ecart_type"], r["taux_validation"], r["absences_moyennes"]])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="rapport_{semestre}.csv"'})


def _contexte_pdf(db, user: CurrentUser, semestre: str, df, rapport: dict, k: int) -> dict:
    """Assemble uniquement des agrégats : aucun identifiant ni nom n'entre dans le PDF."""
    autorises = user.groupes_autorises()
    g = rapport["global"]

    # Modules : catalogue + indicateurs du semestre
    cat = {c["intitule"]: dict(c) for c in db.execute(
        "SELECT code, intitule, coefficient, enseignant FROM cours WHERE semestre = ?", (semestre,))}
    modules = []
    for m in rapport["par_matiere"]:
        info = cat.get(m["matiere"], {"code": None, "coefficient": None, "enseignant": None})
        modules.append({**info, "intitule": m["matiere"], **{x: m.get(x) for x in (
            "masque", "effectif_etudiants", "moyenne", "mediane", "taux_validation", "absences_moyennes")}})

    # Évolution sur tous les semestres du périmètre
    tout = stats.charger_notes(db, groupes_autorises=autorises)
    evolution = stats.comparaison(tout, "semestre", k)
    for e in evolution:
        if not e.get("masque"):
            e["reussite"] = stats.taux_reussite_semestre(tout[tout["semestre"] == e["semestre"]])

    # Risque agrégé par groupe (effectifs uniquement)
    risque = None
    modele = get_modele()
    if modele.disponible:
        agg = agreger_semestres(tout)
        agg = agg[agg["semestre"] == semestre]
        par_groupe = []
        total = {"n": 0, "faible": 0, "modéré": 0, "élevé": 0}
        for grp, sous in agg.groupby("groupe"):
            if len(sous) < k:
                continue
            compte = {"faible": 0, "modéré": 0, "élevé": 0}
            for _, r in sous.iterrows():
                compte[modele.predire({f: r[f] for f in FEATURES})["niveau"]] += 1
            par_groupe.append({"groupe": grp, **compte})
            total["n"] += len(sous)
            for n_ in compte:
                total[n_] += compte[n_]
        risque = {"par_groupe": par_groupe, "total": total}

    # Synthèse rédigée automatiquement à partir des chiffres
    synthese = [f"La moyenne des notes s'établit à <b>{fr(g['moyenne'], 2)}/20</b> "
                f"(médiane {fr(g['mediane'], 2)}) ; <b>{fr(g['taux_validation'], 0, ' %')}</b> des notes "
                f"de module atteignent 10 et <b>{fr(g['taux_reussite_semestre'], 0, ' %')}</b> des "
                f"étudiants valident le semestre."]
    vis = sorted([m for m in modules if not m.get("masque") and m.get("moyenne") is not None],
                 key=lambda m: m["moyenne"])
    if len(vis) >= 2:
        synthese.append(f"Module le plus difficile : <b>{vis[0]['intitule']}</b> "
                        f"({fr(vis[0]['moyenne'], 2)}/20, {fr(vis[0]['taux_validation'], 0, ' %')} de "
                        f"notes à 10 ou plus). Le plus réussi : <b>{vis[-1]['intitule']}</b> "
                        f"({fr(vis[-1]['moyenne'], 2)}/20).")
    gv = sorted([x for x in rapport["par_groupe"] if not x.get("masque")], key=lambda x: x["moyenne"])
    if len(gv) >= 2:
        synthese.append(f"Écart entre groupes : de {fr(gv[0]['moyenne'], 2)} ({gv[0]['groupe']}) à "
                        f"{fr(gv[-1]['moyenne'], 2)} ({gv[-1]['groupe']}), soit "
                        f"{fr(gv[-1]['moyenne'] - gv[0]['moyenne'], 2)} point(s).")
    sems = [e for e in evolution if not e.get("masque")]
    idx = [e["semestre"] for e in sems]
    if semestre in idx and idx.index(semestre) > 0:
        prec = sems[idx.index(semestre) - 1]
        cur = sems[idx.index(semestre)]
        delta = cur["moyenne"] - prec["moyenne"]
        sens = "en hausse" if delta > 0.05 else "en baisse" if delta < -0.05 else "stable"
        synthese.append(f"Par rapport à {prec['semestre']}, la moyenne est <b>{sens}</b> "
                        f"({'+' if delta >= 0 else ''}{fr(delta, 2)} point) et la part de semestres "
                        f"validés passe de {fr(prec['reussite'], 0, ' %')} à {fr(cur['reussite'], 0, ' %')}.")
    if risque and risque["total"]["n"]:
        t = risque["total"]
        synthese.append(f"<b>{t['élevé']}</b> étudiant(s) sur {t['n']} présentent un risque élevé de ne "
                        f"pas valider le semestre suivant : à prioriser pour un entretien de suivi.")

    ev = modele.evaluation if modele.disponible else None
    promo = db.execute("SELECT MIN(annee_entree) AS a FROM etudiants").fetchone()
    return {"semestre": semestre, "role": user.role, "min_effectif": k,
            "perimetre": ", ".join(autorises) if autorises else "tous les groupes",
            "promotion": promo["a"] if promo else None,
            "global": g, "distribution": rapport["distribution"], "modules": modules,
            "groupes": rapport["par_groupe"], "evolution": evolution, "risque": risque,
            "synthese": synthese, "modele": ev}


@router.get("/audit", summary="Journal d'audit (admin)")
def journal(limite: int = Query(100, ge=1, le=1000), action: str | None = None,
            db: sqlite3.Connection = Depends(get_db),
            _: CurrentUser = Depends(require_roles("admin"))):
    sql, params = "SELECT * FROM audit_log", []
    if action:
        sql += " WHERE action = ?"; params.append(action)
    sql += " ORDER BY id DESC LIMIT ?"; params.append(limite)
    return ok([dict(r) for r in db.execute(sql, params)])
