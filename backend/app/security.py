"""Authentification JWT, mots de passe hachés (bcrypt), RBAC, limitation de débit, audit."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings
from .database import get_db
from .errors import ApiError

ROLES = ("admin", "responsable", "enseignant")
bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------- mots de passe
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# ---------------------------------------------------------------- JWT
def create_token(username: str, role: str) -> tuple[str, int]:
    s = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=s.jwt_expire_minutes)
    payload = {"sub": username, "role": role, "exp": expire, "iat": datetime.now(timezone.utc)}
    return jwt.encode(payload, s.secret_key, algorithm=s.jwt_algorithm), s.jwt_expire_minutes * 60


@dataclass
class CurrentUser:
    id: int
    username: str
    role: str
    groupes: list[str] = field(default_factory=list)

    def groupes_autorises(self) -> list[str] | None:
        """None = accès à tous les groupes (admin / responsable)."""
        return None if self.role in ("admin", "responsable") else self.groupes


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: sqlite3.Connection = Depends(get_db),
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise ApiError(401, "Authentification requise", headers={"WWW-Authenticate": "Bearer"})
    s = get_settings()
    try:
        payload = jwt.decode(creds.credentials, s.secret_key, algorithms=[s.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "Jeton expiré", code="TOKEN_EXPIRED")
    except jwt.PyJWTError:
        raise ApiError(401, "Jeton invalide", code="TOKEN_INVALID")
    row = db.execute("SELECT id, username, role, actif FROM users WHERE username = ?",
                     (payload.get("sub"),)).fetchone()
    if row is None or not row["actif"]:
        raise ApiError(401, "Compte inexistant ou désactivé")
    groupes = [r["groupe"] for r in db.execute(
        "SELECT groupe FROM enseignant_groupes WHERE user_id = ? ORDER BY groupe", (row["id"],))]
    return CurrentUser(row["id"], row["username"], row["role"], groupes)


def require_roles(*roles: str):
    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ApiError(403, f"Rôle '{user.role}' non autorisé pour cette opération")
        return user
    return checker


def verifier_acces_groupe(user: CurrentUser, groupe: str | None) -> None:
    autorises = user.groupes_autorises()
    if autorises is not None and groupe is not None and groupe not in autorises:
        raise ApiError(403, f"Accès refusé au groupe {groupe}")


# ---------------------------------------------------------------- limitation de débit
class RateLimiter:
    """Fenêtre glissante en mémoire (suffisant pour un prototype mono-processus)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                retry = int(window - (now - q[0])) + 1
                raise ApiError(429, "Limite de requêtes dépassée, réessayez plus tard",
                               headers={"Retry-After": str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def _client_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            sub = jwt.decode(auth[7:], options={"verify_signature": False}).get("sub")
            if sub:
                return f"user:{sub}"
        except jwt.PyJWTError:
            pass
    return f"ip:{request.client.host if request.client else 'inconnu'}"


def rate_limit_general(request: Request) -> None:
    limiter.check(f"gen:{_client_key(request)}", get_settings().rate_limit_per_minute)


def rate_limit_risque(request: Request) -> None:
    limiter.check(f"risk:{_client_key(request)}", get_settings().risk_rate_limit_per_minute)


class LoginGuard:
    """Protection contre la force brute : blocage temporaire après N échecs."""

    def __init__(self) -> None:
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, username: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._fails[username]
            while q and now - q[0] > 300:
                q.popleft()
            if len(q) >= get_settings().login_max_failures:
                raise ApiError(429, "Trop de tentatives échouées. Compte bloqué 5 minutes.",
                               headers={"Retry-After": "300"})

    def fail(self, username: str) -> None:
        with self._lock:
            self._fails[username].append(time.monotonic())

    def success(self, username: str) -> None:
        with self._lock:
            self._fails.pop(username, None)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


login_guard = LoginGuard()


# ---------------------------------------------------------------- audit
def audit(db: sqlite3.Connection, utilisateur: str | None, action: str, details: dict | None = None) -> None:
    """Journalise une opération sensible. Ne jamais y mettre de mot de passe ni de jeton."""
    db.execute("INSERT INTO audit_log (utilisateur, action, details) VALUES (?, ?, ?)",
               (utilisateur, action, json.dumps(details or {}, ensure_ascii=False)))
