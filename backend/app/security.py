"""Password hashing, JWT session cookies, and SME/role access guards."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

import bcrypt
import jwt
from fastapi import Cookie, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuditLog, Document, SME, User

COOKIE_NAME = "sezlink_session"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def create_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "sme_id": user.sme_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.access_token_minutes)).timestamp()),
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    s = get_settings()
    try:
        return jwt.decode(token, s.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def set_session_cookie(response: Response, user: User) -> str:
    token = create_token(user)
    s = get_settings()
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=s.access_token_minutes * 60,
        path="/",
    )
    return token


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")


def get_optional_user(
    request: Request,
    sezlink_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    token = sezlink_session
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1].strip()
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    try:
        uid = int(payload["sub"])
    except (KeyError, ValueError, TypeError):
        return None
    return db.get(User, uid)


def current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Sign in to continue."})
    return user


def require_roles(*roles: str) -> Callable:
    def _guard(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=403,
                detail={"code": "forbidden", "message": f"This action requires one of these roles: {', '.join(roles)}."},
            )
        return user

    return _guard


def assert_sme_read(user: User, sme_id: int) -> None:
    if user.role in ("admin", "viewer"):
        return
    if user.sme_id != sme_id:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "You can only open your own business profile."})


def assert_sme_write(user: User, sme_id: int) -> None:
    if user.role == "admin":
        return
    if user.role == "owner" and user.sme_id == sme_id:
        return
    raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Only the business owner or an administrator can edit this profile."})


def assert_document_read(user: User, doc: Document) -> None:
    if doc.document_type == "procurement" and doc.sme_id is None:
        return
    if user.role == "admin":
        return
    if doc.sme_id is not None and user.sme_id == doc.sme_id:
        return
    if user.role == "viewer" and doc.is_demo and doc.document_type == "procurement":
        return
    raise HTTPException(
        status_code=403,
        detail={"code": "forbidden", "message": "Evidence documents are private to the SME that uploaded them."},
    )


def default_sme_for(db: Session, user: User | None) -> SME | None:
    if user and user.sme_id:
        sme = db.get(SME, user.sme_id)
        if sme:
            return sme
    return db.query(SME).filter(SME.code == "SME-0142").first() or db.query(SME).order_by(SME.id).first()


def record_audit(
    db: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: str | int,
    detail: dict | None = None,
    sme_id: int | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            sme_id=sme_id if sme_id is not None else (actor.sme_id if actor else None),
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            detail=detail,
        )
    )
