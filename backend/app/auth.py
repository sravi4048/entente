import hashlib
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from fastapi import Cookie, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import COOKIE_SECURE, SESSION_DAYS
from .db import AuthSession, PasswordReset, User, get_db, utcnow

COOKIE_NAME = "entente_session"
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,20}$")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token=token, user_id=user.id, expires_at=utcnow() + timedelta(days=SESSION_DAYS)))
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


def destroy_session(db: Session, token: Optional[str], response: Response) -> None:
    if token:
        s = db.get(AuthSession, token)
        if s:
            db.delete(s)
            db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")


def user_from_token(db: Session, token: Optional[str]) -> Optional[User]:
    if not token:
        return None
    s = db.execute(select(AuthSession).where(AuthSession.token == token)).scalar_one_or_none()
    if not s or s.expires_at < utcnow():
        return None
    return s.user


def current_user(
    db: Session = Depends(get_db),
    entente_session: Optional[str] = Cookie(default=None),
) -> User:
    user = user_from_token(db, entente_session)
    if not user:
        raise HTTPException(401, "Not signed in")
    return user


# ============================================================ password resets
# No email on accounts: a site admin makes a one-time link and sends it to the person however they like.

RESET_HOURS = 24


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_reset_token(db: Session, user: User, admin: User) -> tuple[str, datetime]:
    """A new link replaces any earlier one for the same user."""
    db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
    token = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(hours=RESET_HOURS)
    db.add(PasswordReset(token_hash=_token_hash(token), user_id=user.id, created_by_id=admin.id, expires_at=expires))
    db.commit()
    return token, expires


def reset_for_token(db: Session, token: str) -> Optional[PasswordReset]:
    r = db.get(PasswordReset, _token_hash(token))
    if not r or r.expires_at < utcnow():
        return None
    return r


def set_password(db: Session, user: User, password: str, keep_session: Optional[str] = None) -> None:
    """Change the password and sign the user out everywhere (except keep_session); spends any pending reset link."""
    user.password_hash = hash_password(password)
    q = delete(AuthSession).where(AuthSession.user_id == user.id)
    if keep_session:
        q = q.where(AuthSession.token != keep_session)
    db.execute(q)
    db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
    db.commit()
