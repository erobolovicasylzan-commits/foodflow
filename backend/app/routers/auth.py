from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Role, User
from ..schemas import LoginIn, RegisterIn
from ..security import create_token, current_user, hash_password, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/api/auth", tags=["Авторизация"])


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Неверный email или пароль")
    return {"token": create_token(user), "user": user_out(user)}


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(409, "Пользователь с таким email уже есть")
    user = User(email=body.email, password_hash=hash_password(body.password),
                full_name=body.full_name.strip(), phone=body.phone, role=Role.customer)
    db.add(user)
    db.commit()
    return {"token": create_token(user), "user": user_out(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    """Демо-аккаунты для кабинетов (только в демо-режиме). Пароль у всех: demo123."""
    if not settings.demo_mode:
        raise HTTPException(404, "Демо-режим выключен")
    users = db.scalars(select(User).order_by(User.role, User.id)).all()
    return [{"email": u.email, "password": "demo123", **user_out(u)} for u in users]
