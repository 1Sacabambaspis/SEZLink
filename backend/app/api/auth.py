"""Authentication endpoints: sign in, demo quick-login, sign out, session check."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import SME, User
from ..security import (
    clear_session_cookie,
    get_optional_user,
    record_audit,
    set_session_cookie,
    verify_password,
)
from .deps import sme_summary, user_summary

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1)


class DemoLoginRequest(BaseModel):
    role: str = Field(default="owner", pattern="^(owner|admin|viewer)$")


@router.get("/me")
def me(user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    if user is None:
        return {"authenticated": False, "user": None, "sme": None}
    sme = db.get(SME, user.sme_id) if user.sme_id else db.query(SME).filter(SME.code == "SME-0142").first()
    return {
        "authenticated": True,
        "user": user_summary(user),
        "sme": sme_summary(sme) if sme else None,
    }


@router.post("/login")
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"code": "invalid_credentials", "message": "Email or password did not match."})
    token = set_session_cookie(response, user)
    record_audit(db, user, "login", "user", user.id, {"method": "password"})
    db.commit()
    sme = db.get(SME, user.sme_id) if user.sme_id else db.query(SME).filter(SME.code == "SME-0142").first()
    return {"user": user_summary(user), "sme": sme_summary(sme) if sme else None, "token": token}


@router.post("/demo-login")
def demo_login(body: DemoLoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.role == body.role, User.is_demo == True).first()  # noqa: E712
    if not user:
        raise HTTPException(status_code=404, detail={"code": "demo_user_missing", "message": "Demo account not found. Reseed demo data in Settings."})
    token = set_session_cookie(response, user)
    record_audit(db, user, "demo_login", "user", user.id, {"role": body.role})
    db.commit()
    sme = db.get(SME, user.sme_id) if user.sme_id else db.query(SME).filter(SME.code == "SME-0142").first()
    return {"user": user_summary(user), "sme": sme_summary(sme) if sme else None, "token": token}


@router.post("/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"ok": True}
