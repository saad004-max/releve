"""Fixtures : base SQLite temporaire, comptes de test, client HTTP."""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

PASSWORDS = {"admin": "Test-Admin-123", "responsable": "Test-Resp-123",
             "prof_a": "Test-Prof-123", "prof_b": "Test-Prof-123"}


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("data")
    os.environ.update({
        "SECRET_KEY": secrets.token_urlsafe(48),
        "DATABASE_PATH": str(tmp / "test.db"),
        "LOG_FILE": str(tmp / "test.log"),
        "RATE_LIMIT_PER_MINUTE": "10000",
        "RISK_RATE_LIMIT_PER_MINUTE": "1000",
        "MIN_GROUP_SIZE": "5",
    })
    from backend.app.config import get_settings
    get_settings.cache_clear()
    return tmp


@pytest.fixture(scope="session")
def app(env):
    from backend.ai import train
    from backend.ai.model import reset_modele
    from backend.app.config import get_settings
    from backend.app.database import init_db, session
    from backend.app.security import hash_password

    # Modèle entraîné dans un dossier temporaire (n'écrase pas celui du projet)
    model_dir = env / "model"
    os.environ["MODEL_DIR"] = str(model_dir)
    get_settings.cache_clear()
    m, r = train.entrainer(train.charger_notes(ROOT / "data" / "notes_demo.csv"))
    train.sauvegarder(m, r, model_dir)
    reset_modele()

    init_db()
    from scripts.init_demo import charger_referentiels
    with session() as db:
        charger_referentiels(db)
        for user, role, groupes in [("admin", "admin", []), ("responsable", "responsable", []),
                                    ("prof_a", "enseignant", ["G1", "G2"]),
                                    ("prof_b", "enseignant", ["G3", "G4"])]:
            cur = db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                             (user, hash_password(PASSWORDS[user]), role))
            for g in groupes:
                db.execute("INSERT INTO enseignant_groupes VALUES (?, ?)", (cur.lastrowid, g))
    from backend.app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture(scope="session")
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def tokens(client):
    out = {}
    for u, p in PASSWORDS.items():
        r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
        assert r.status_code == 200, r.text
        out[u] = {"Authorization": f"Bearer {r.json()['data']['access_token']}"}
    return out


@pytest.fixture(scope="session")
def donnees_importees(client, tokens):
    """Importe le jeu de démonstration complet une fois pour toute la session."""
    contenu = (ROOT / "data" / "notes_demo.csv").read_bytes()
    r = client.post("/api/v1/imports/notes", headers=tokens["admin"],
                    files={"fichier": ("notes_demo.csv", contenu, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()["data"]


@pytest.fixture(autouse=True)
def reset_limiteurs():
    from backend.app.security import limiter, login_guard
    limiter.reset()
    login_guard.reset()
    yield
