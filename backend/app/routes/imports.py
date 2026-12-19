from __future__ import annotations

import sqlite3
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Query, UploadFile

from ..config import get_settings
from ..database import get_db
from ..errors import ApiError, ok
from ..security import CurrentUser, audit, require_roles
from ..services.validation import FichierInvalide, lire_csv, valider

router = APIRouter(prefix="/api/v1/imports", tags=["Imports"])
TYPES_ACCEPTES = {"text/csv", "application/vnd.ms-excel", "text/plain", "application/octet-stream"}


@router.post("/notes", status_code=201, summary="Importer un fichier académique CSV (admin)")
async def importer_notes(
    fichier: UploadFile = File(..., description="CSV UTF-8 : etudiant_id, groupe, semestre, matiere, "
                                                "note_cc, note_examen, absences, taux_devoirs"),
    simulation: bool = Query(False, description="true = valider sans enregistrer (aperçu)"),
    db: sqlite3.Connection = Depends(get_db),
    user: CurrentUser = Depends(require_roles("admin")),
):
    nom = PurePath(fichier.filename or "").name
    if not nom.lower().endswith(".csv"):
        raise ApiError(415, "Seuls les fichiers .csv sont acceptés")
    if fichier.content_type and fichier.content_type not in TYPES_ACCEPTES:
        raise ApiError(415, f"Type de contenu non accepté : {fichier.content_type}")
    max_octets = int(get_settings().max_upload_mb * 1024 * 1024)
    contenu = await fichier.read(max_octets + 1)
    if len(contenu) > max_octets:
        raise ApiError(413, f"Fichier trop volumineux (max {get_settings().max_upload_mb:g} Mo)")

    try:
        df = lire_csv(contenu)
    except FichierInvalide as e:
        raise ApiError(400, e.message, details=e.details)

    existantes = {(r[0], r[1], r[2]) for r in
                  db.execute("SELECT etudiant_id, semestre, matiere FROM notes")}
    valides, rejets = valider(df, existantes)
    resume = {"fichier": nom, "lignes_total": len(df), "lignes_valides": len(valides),
              "lignes_rejetees": len(rejets), "rejets": rejets[:200], "simulation": simulation,
              "apercu": valides[:10]}
    if simulation:
        return ok(resume, "Validation effectuée (aucune donnée enregistrée)")

    cur = db.execute("INSERT INTO imports (fichier, utilisateur, lignes_total, lignes_valides, "
                     "lignes_rejetees) VALUES (?, ?, ?, ?, ?)",
                     (nom, user.username, len(df), len(valides), len(rejets)))
    import_id = cur.lastrowid
    db.executemany(
        "INSERT INTO notes (etudiant_id, groupe, semestre, matiere, note_cc, note_examen, "
        "note_finale, absences, taux_devoirs, import_id) VALUES "
        "(:etudiant_id, :groupe, :semestre, :matiere, :note_cc, :note_examen, :note_finale, "
        ":absences, :taux_devoirs, :import_id)",
        [{**v, "import_id": import_id} for v in valides])
    audit(db, user.username, "IMPORT_NOTES",
          {"import_id": import_id, "fichier": nom, "valides": len(valides), "rejets": len(rejets)})
    resume["import_id"] = import_id
    return ok(resume, f"{len(valides)} ligne(s) importée(s), {len(rejets)} rejetée(s)")


@router.get("", summary="Historique des imports (admin)")
def historique(db: sqlite3.Connection = Depends(get_db),
               _: CurrentUser = Depends(require_roles("admin"))):
    rows = db.execute("SELECT * FROM imports ORDER BY id DESC LIMIT 100").fetchall()
    return ok([dict(r) for r in rows])
