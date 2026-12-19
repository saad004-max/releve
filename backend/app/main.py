"""Point d'entrée de l'API — Tableau de bord intelligent d'analyse des performances académiques.

Lancement : uvicorn backend.app.main:app --reload
Documentation OpenAPI : http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request

from backend.ai.model import get_modele

from .config import get_settings
from .database import init_db
from .errors import ok, register_handlers
from .routes import auth, etudiants, imports, rapports, risque, statistiques
from .security import rate_limit_general


def _configurer_logs() -> None:
    s = get_settings()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    logger = logging.getLogger("api")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        for h in (logging.StreamHandler(), logging.FileHandler(s.log_file, encoding="utf-8")):
            h.setFormatter(fmt)
            logger.addHandler(h)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configurer_logs()
    init_db()
    get_modele()
    yield


app = FastAPI(
    title="API — Tableau de bord intelligent des performances académiques",
    version="1.0.0",
    description=("Mini-projet 10 (EMSI 5IIR). Analyse descriptive et estimation indicative du "
                 "risque pédagogique sur données **synthétiques pseudonymisées**. "
                 "Une prédiction n'est pas une décision académique."),
    lifespan=lifespan,
    dependencies=[Depends(rate_limit_general)],
)
register_handlers(app)
logger = logging.getLogger("api")


@app.middleware("http")
async def journal_requetes(request: Request, call_next):
    """Journalise méthode, chemin, code et durée — jamais les en-têtes ni les corps (secrets)."""
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    debut = time.perf_counter()
    response = await call_next(request)
    duree = (time.perf_counter() - debut) * 1000
    response.headers["X-Request-ID"] = rid
    response.headers["X-Response-Time-ms"] = f"{duree:.1f}"
    logger.info("rid=%s %s %s -> %s (%.1f ms)", rid, request.method, request.url.path,
                response.status_code, duree)
    return response


for r in (auth, imports, etudiants, statistiques, risque, rapports):
    app.include_router(r.router)


@app.get("/api/v1/health", tags=["Santé"], summary="État du service")
def health():
    m = get_modele()
    return ok({"statut": "ok" if m.disponible else "degrade", "modele_charge": m.disponible,
               "version_modele": m.version if m.disponible else None, "version_api": app.version})
