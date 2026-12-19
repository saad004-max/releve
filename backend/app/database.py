"""Accès SQLite : schéma, connexion et initialisation."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .config import get_settings

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'responsable', 'enseignant')),
    actif INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS enseignant_groupes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    groupe TEXT NOT NULL,
    PRIMARY KEY (user_id, groupe)
);

CREATE TABLE IF NOT EXISTS etudiants (
    etudiant_id TEXT PRIMARY KEY,
    nom TEXT NOT NULL,
    prenom TEXT NOT NULL,
    groupe TEXT NOT NULL,
    annee_entree INTEGER
);

CREATE TABLE IF NOT EXISTS cours (
    code TEXT PRIMARY KEY,
    intitule TEXT NOT NULL,
    semestre TEXT NOT NULL,
    coefficient REAL NOT NULL DEFAULT 1 CHECK (coefficient > 0),
    volume_horaire INTEGER,
    enseignant TEXT,
    domaine TEXT,
    UNIQUE (intitule, semestre)
);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fichier TEXT NOT NULL,
    utilisateur TEXT NOT NULL,
    date_import TEXT NOT NULL DEFAULT (datetime('now')),
    lignes_total INTEGER NOT NULL,
    lignes_valides INTEGER NOT NULL,
    lignes_rejetees INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    etudiant_id TEXT NOT NULL,
    groupe TEXT NOT NULL,
    semestre TEXT NOT NULL CHECK (semestre IN ('S1','S2','S3','S4','S5','S6')),
    matiere TEXT NOT NULL,
    note_cc REAL NOT NULL CHECK (note_cc BETWEEN 0 AND 20),
    note_examen REAL NOT NULL CHECK (note_examen BETWEEN 0 AND 20),
    note_finale REAL NOT NULL CHECK (note_finale BETWEEN 0 AND 20),
    absences INTEGER NOT NULL CHECK (absences >= 0),
    taux_devoirs REAL NOT NULL CHECK (taux_devoirs BETWEEN 0 AND 1),
    import_id INTEGER REFERENCES imports(id),
    UNIQUE (etudiant_id, semestre, matiere)
);
CREATE INDEX IF NOT EXISTS idx_notes_filtres ON notes (semestre, matiere, groupe);
CREATE INDEX IF NOT EXISTS idx_notes_etu ON notes (etudiant_id);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    etudiant_id TEXT,
    semestre_reference TEXT,
    probabilite REAL NOT NULL,
    niveau TEXT NOT NULL,
    version_modele TEXT NOT NULL,
    utilisateur TEXT NOT NULL,
    date_prediction TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    horodatage TEXT NOT NULL DEFAULT (datetime('now')),
    utilisateur TEXT,
    action TEXT NOT NULL,
    details TEXT
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().database_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db() -> Iterator[sqlite3.Connection]:
    """Dépendance FastAPI : une connexion par requête."""
    with session() as conn:
        yield conn
