from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Path, Query

from ..database import get_db
from ..errors import ApiError, ok
from ..security import CurrentUser, audit, get_current_user, verifier_acces_groupe
from ..services.stats import SEUIL

router = APIRouter(prefix="/api/v1/etudiants", tags=["Étudiants"])


@router.get("", summary="Lister les étudiants accessibles (noms fictifs, selon les droits)")
def lister(groupe: str | None = Query(None, pattern=r"^G\d{1,2}$"),
           page: int = Query(1, ge=1), taille: int = Query(50, ge=1, le=200),
           db: sqlite3.Connection = Depends(get_db),
           user: CurrentUser = Depends(get_current_user)):
    verifier_acces_groupe(user, groupe)
    sql = ("SELECT n.etudiant_id, n.groupe, e.nom, e.prenom, COUNT(DISTINCT n.semestre) AS nb_semestres "
           "FROM notes n LEFT JOIN etudiants e ON e.etudiant_id = n.etudiant_id WHERE 1=1")
    params: list = []
    if groupe:
        sql += " AND n.groupe = ?"; params.append(groupe)
    autorises = user.groupes_autorises()
    if autorises is not None:
        sql += f" AND n.groupe IN ({','.join('?' * len(autorises)) or 'NULL'})"; params.extend(autorises)
    sql += " GROUP BY n.etudiant_id, n.groupe ORDER BY e.nom, e.prenom, n.etudiant_id"
    rows = [dict(r) for r in db.execute(sql, params)]
    total = len(rows)
    debut = (page - 1) * taille
    return ok({"total": total, "page": page, "taille": taille, "items": rows[debut:debut + taille]})


@router.get("/{etudiant_id}/resultats", summary="Résultats détaillés d'un étudiant (selon les droits)")
def resultats(etudiant_id: str = Path(pattern=r"^ETU-\d{4}$"),
              semestre: str | None = Query(None, pattern=r"^S[1-6]$"),
              db: sqlite3.Connection = Depends(get_db),
              user: CurrentUser = Depends(get_current_user)):
    rows = db.execute(
        "SELECT n.*, c.code, COALESCE(c.coefficient, 1) AS coefficient, c.enseignant "
        "FROM notes n LEFT JOIN cours c ON c.intitule = n.matiere AND c.semestre = n.semestre "
        "WHERE n.etudiant_id = ? ORDER BY n.semestre, c.code, n.matiere", (etudiant_id,)).fetchall()
    if not rows:
        raise ApiError(404, f"Étudiant {etudiant_id} introuvable")
    groupe = rows[0]["groupe"]
    verifier_acces_groupe(user, groupe)
    ident = db.execute("SELECT nom, prenom, annee_entree FROM etudiants WHERE etudiant_id = ?",
                       (etudiant_id,)).fetchone()
    notes = [dict(r) for r in rows if semestre is None or r["semestre"] == semestre]
    par_sem: dict[str, list] = {}
    for n in notes:
        par_sem.setdefault(n["semestre"], []).append(n)
    semestres = []
    for sem, ns in sorted(par_sem.items()):
        coefs = sum(x["coefficient"] for x in ns)
        moy = round(sum(x["note_finale"] * x["coefficient"] for x in ns) / coefs, 2)
        semestres.append({
            "semestre": sem, "moyenne_generale": moy, "valide": moy >= SEUIL,
            "matieres_non_validees": [x["matiere"] for x in ns if x["note_finale"] < SEUIL],
            "absences_total": sum(x["absences"] for x in ns),
            "notes": [{k: x[k] for k in ("code", "matiere", "coefficient", "enseignant", "note_cc",
                                          "note_examen", "note_finale", "absences", "taux_devoirs")}
                      for x in ns],
        })
    audit(db, user.username, "CONSULTATION_FICHE", {"etudiant_id": etudiant_id})
    return ok({"etudiant_id": etudiant_id, "groupe": groupe,
               "nom": ident["nom"] if ident else None, "prenom": ident["prenom"] if ident else None,
               "annee_entree": ident["annee_entree"] if ident else None, "semestres": semestres})
