"""Initialise l'environnement de démonstration.

1. Crée la base SQLite et le schéma.
2. Crée les comptes de démo (mots de passe lus dans .env, jamais codés en dur).
3. Importe data/notes_demo.csv (données synthétiques).
4. Entraîne le modèle si absent (ou si --retrain).

Les noms d'étudiants et d'enseignants sont FICTIFS (générés par data/generate_data.py).

Usage : python -m scripts.init_demo [--reset] [--retrain]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.ai import train  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.database import init_db, session  # noqa: E402
from backend.app.security import hash_password  # noqa: E402
from backend.app.services.validation import lire_csv, valider  # noqa: E402

COMPTES = [
    ("admin", "admin", "DEMO_ADMIN_PASSWORD", []),
    ("responsable", "responsable", "DEMO_RESPONSABLE_PASSWORD", []),
    ("prof_a", "enseignant", "DEMO_ENSEIGNANT_PASSWORD", ["G1", "G2"]),
    ("prof_b", "enseignant", "DEMO_ENSEIGNANT_PASSWORD", ["G3", "G4"]),
]


def charger_referentiels(db) -> None:
    """Étudiants (noms fictifs) et catalogue des modules."""
    import csv
    if db.execute("SELECT COUNT(*) FROM cours").fetchone()[0] == 0:
        with (ROOT / "data" / "cours.csv").open(encoding="utf-8") as f:
            lignes = list(csv.DictReader(f))
        db.executemany("INSERT INTO cours (code, intitule, semestre, coefficient, volume_horaire, "
                       "enseignant, domaine) VALUES (:code, :intitule, :semestre, :coefficient, "
                       ":volume_horaire, :enseignant, :domaine)", lignes)
        print(f"[+] {len(lignes)} modules")
    if db.execute("SELECT COUNT(*) FROM etudiants").fetchone()[0] == 0:
        with (ROOT / "data" / "etudiants.csv").open(encoding="utf-8") as f:
            lignes = list(csv.DictReader(f))
        db.executemany("INSERT INTO etudiants (etudiant_id, nom, prenom, groupe, annee_entree) "
                       "VALUES (:etudiant_id, :nom, :prenom, :groupe, :annee_entree)", lignes)
        print(f"[+] {len(lignes)} étudiants (noms fictifs)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="supprimer la base existante")
    ap.add_argument("--retrain", action="store_true", help="ré-entraîner le modèle")
    args = ap.parse_args()

    s = get_settings()
    db_path = Path(s.database_path)
    if args.reset and db_path.exists():
        db_path.unlink()
    init_db()

    with session() as db:
        for username, role, env_var, groupes in COMPTES:
            pwd = os.getenv(env_var)
            if not pwd:
                print(f"[!] {env_var} non défini dans .env : compte '{username}' ignoré")
                continue
            if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                continue
            cur = db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                             (username, hash_password(pwd), role))
            for g in groupes:
                db.execute("INSERT INTO enseignant_groupes VALUES (?, ?)", (cur.lastrowid, g))
            print(f"[+] compte {username} ({role}{' ' + ','.join(groupes) if groupes else ''})")

        charger_referentiels(db)
        n = db.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
        if n == 0:
            csv_path = ROOT / "data" / "notes_demo.csv"
            valides, rejets = valider(lire_csv(csv_path.read_bytes()))
            cur = db.execute("INSERT INTO imports (fichier, utilisateur, lignes_total, lignes_valides,"
                             " lignes_rejetees) VALUES (?, 'init_demo', ?, ?, ?)",
                             (csv_path.name, len(valides) + len(rejets), len(valides), len(rejets)))
            db.executemany(
                "INSERT INTO notes (etudiant_id, groupe, semestre, matiere, note_cc, note_examen, "
                "note_finale, absences, taux_devoirs, import_id) VALUES (:etudiant_id, :groupe, "
                ":semestre, :matiere, :note_cc, :note_examen, :note_finale, :absences, "
                ":taux_devoirs, :import_id)", [{**v, "import_id": cur.lastrowid} for v in valides])
            print(f"[+] {len(valides)} notes importées ({len(rejets)} rejets)")

    model_path = s.model_dir / "model.joblib"
    if args.retrain or not model_path.exists():
        m, r = train.entrainer(train.charger_notes(ROOT / "data" / "notes_demo.csv"))
        train.sauvegarder(m, r, s.model_dir)
        print(f"[+] modèle entraîné : F1={r['modele']['f1']} rappel={r['modele']['rappel']}")
    print("Initialisation terminée.")


if __name__ == "__main__":
    main()
