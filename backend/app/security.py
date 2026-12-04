"""
Password hashing, token issuance and verification.

We deliberately avoid hand-rolled crypto: argon2-cffi for password hashing
(argon2id, the OWASP-recommended variant) and PyJWT (HMAC-SHA256) for
session tokens. Email-verification tokens are opaque random
strings (secrets.token_urlsafe) whose SHA-256 hash is stored, so a DB leak
never yields a usable token.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Response

from app.config import get_settings

settings = get_settings()

_hasher = PasswordHasher()  # argon2id by default in argon2-cffi >= 21


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def new_opaque_token() -> tuple[str, str]:
    """Returns (raw_token_to_send_to_user, sha256_hash_to_store)."""
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_access_token(subject: str, kind: str = "access") -> str:
    """A signed session token. `kind` keeps a researcher token ("access") and an
    admin token ("admin") from being accepted in place of each other."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": kind,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, kind: str = "access") -> dict | None:
    """The token's claims (`sub`, `exp` = expiry as a Unix time), or None if invalid or of another kind."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("type") == kind and payload.get("sub") else None


def set_session_cookie(response: Response, subject: str, kind: str = "access", cookie: str = "access_token") -> None:
    response.set_cookie(
        cookie,
        create_access_token(subject, kind),
        max_age=settings.access_token_ttl_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        domain=settings.cookie_domain,
        path="/",
    )
