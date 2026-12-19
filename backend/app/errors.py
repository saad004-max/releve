"""Format de réponse homogène (Annexe A.2) et gestion centralisée des erreurs."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("api")

CODES = {
    400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE", 422: "VALIDATION_ERROR", 429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR", 503: "SERVICE_UNAVAILABLE",
}


class ApiError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None,
                 details: list | None = None, headers: dict | None = None) -> None:
        self.status = status
        self.message = message
        self.code = code or CODES.get(status, "ERROR")
        self.details = details or []
        self.headers = headers


def ok(data: Any = None, message: str = "OK") -> dict:
    return {"success": True, "data": data, "message": message}


def _err(status: int, code: str, message: str, details: list | None = None,
         headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"success": False, "error": {"code": code, "message": message,
                                             "details": details or []}},
        headers=headers,
    )


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        return _err(exc.status, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        msg = exc.detail if isinstance(exc.detail, str) else "Erreur HTTP"
        return _err(exc.status_code, CODES.get(exc.status_code, "ERROR"), msg,
                    headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        details = [{"champ": ".".join(str(p) for p in e["loc"] if p != "body"),
                    "message": e["msg"]} for e in exc.errors()]
        return _err(422, "VALIDATION_ERROR", "Données invalides", details)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        logger.exception("Erreur interne non prévue: %s", type(exc).__name__)
        return _err(500, "INTERNAL_ERROR", "Erreur interne du serveur")
