"""Accounts (admin / tester) with PBKDF2-hashed passwords and signed session cookies."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import settings

ROLES = ("admin", "tester")
_signer = URLSafeTimedSerializer(settings.SECRET_KEY, salt="session")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)).split("$")[2], digest)


def load_users() -> dict[str, dict]:
    if not settings.USERS_FILE.exists():
        shutil.copy(settings.USERS_FILE.with_name("users.example.json"), settings.USERS_FILE)
    data = json.loads(settings.USERS_FILE.read_text())
    return {u["username"]: u for u in data["users"]}


def authenticate(username: str, password: str) -> dict | None:
    user = load_users().get(username)
    if user and verify_password(password, user["password_hash"]):
        return {"username": username, "role": user["role"]}
    return None


def make_session(user: dict) -> str:
    return _signer.dumps(user)


def current_user(request: Request) -> dict | None:
    cookie = request.cookies.get("session")
    if not cookie:
        return None
    try:
        return _signer.loads(cookie, max_age=settings.SESSION_HOURS * 3600)
    except (BadSignature, SignatureExpired):
        return None


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(401, "login required")
    return user


def require_admin(request: Request) -> dict:
    user = require_user(request)
    if user["role"] != "admin":
        raise HTTPException(403, "admin only")
    return user
