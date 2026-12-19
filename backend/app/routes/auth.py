from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from ..database import get_db
from ..errors import ApiError, ok
from ..schemas import LoginRequest, UtilisateurCreate
from ..security import (CurrentUser, audit, create_token, get_current_user, hash_password,
                        login_guard, require_roles, verify_password)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification"])


@router.post("/login", summary="Obtenir un jeton JWT")
def login(body: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    login_guard.check(body.username)
    row = db.execute("SELECT username, password_hash, role, actif FROM users WHERE username = ?",
                     (body.username,)).fetchone()
    if row is None or not row["actif"] or not verify_password(body.password, row["password_hash"]):
        login_guard.fail(body.username)
        audit(db, body.username, "LOGIN_ECHEC")
        raise ApiError(401, "Identifiants invalides")
    login_guard.success(body.username)
    token, expires = create_token(row["username"], row["role"])
    audit(db, row["username"], "LOGIN_OK")
    return ok({"access_token": token, "token_type": "bearer", "expires_in": expires,
               "role": row["role"]}, "Authentification réussie")


@router.get("/me", summary="Profil de l'utilisateur connecté")
def me(user: CurrentUser = Depends(get_current_user)):
    return ok({"username": user.username, "role": user.role,
               "groupes": user.groupes if user.role == "enseignant" else "tous"})


@router.post("/utilisateurs", status_code=201, summary="Créer un compte (admin)")
def creer_utilisateur(body: UtilisateurCreate, db: sqlite3.Connection = Depends(get_db),
                      admin: CurrentUser = Depends(require_roles("admin"))):
    if db.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
        raise ApiError(409, "Nom d'utilisateur déjà utilisé")
    cur = db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                     (body.username, hash_password(body.password), body.role))
    for g in body.groupes:
        db.execute("INSERT INTO enseignant_groupes (user_id, groupe) VALUES (?, ?)", (cur.lastrowid, g))
    audit(db, admin.username, "CREATION_COMPTE", {"compte": body.username, "role": body.role})
    return ok({"id": cur.lastrowid, "username": body.username, "role": body.role}, "Compte créé")
