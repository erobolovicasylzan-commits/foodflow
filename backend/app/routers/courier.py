"""Мобильный кабинет курьера."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Courier, Order, OrderStatus as S, Role, User
from ..schemas import LocationIn, ShiftIn
from ..security import require
from ..serializers import courier_out, order_out
from ..services import orders as svc
from ..services import status_machine as sm
from .partner import day_start_utc

router = APIRouter(prefix="/api/courier", tags=["Курьер"])
courier_role = require(Role.courier)


def _courier(user: User) -> Courier:
    if user.courier is None:
        raise HTTPException(403, "Аккаунт не привязан к курьеру")
    return user.courier


def _order(db: Session, oid: int, c: Courier) -> Order:
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    return o  # чужой заказ отклонит автомат статусов (с записью в журнал)


@router.get("/me")
def me(user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = _courier(user)
    active = db.scalars(select(Order).where(Order.courier_id == c.id, Order.status.in_(sm.ACTIVE_COURIER_STATUSES))
                        .order_by(Order.id)).all()
    today = db.scalars(select(Order).where(Order.courier_id == c.id, Order.status == S.delivered,
                                           Order.delivered_at >= day_start_utc())).all()
    return {
        "courier": courier_out(c, len(active)),
        "active_orders": [order_out(db, o) for o in active],
        "today": {"deliveries": len(today), "earnings": sum(o.courier_earning or 0 for o in today),
                  "distance_km": round(sum(o.distance_km for o in today), 1)},
    }


@router.post("/shift")
def shift(body: ShiftIn, user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = svc.courier_set_shift(db, _courier(user), body.on)
    return courier_out(c)


@router.post("/location")
def location(body: LocationIn, user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = _courier(user)
    c.lat, c.lng = body.lat, body.lng
    db.commit()
    return courier_out(c)


@router.post("/orders/{oid}/pickup")
def pickup(oid: int, user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = _courier(user)
    return order_out(db, svc.courier_pickup(db, _order(db, oid, c), user))


@router.post("/orders/{oid}/deliver")
def deliver(oid: int, user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = _courier(user)
    return order_out(db, svc.courier_deliver(db, _order(db, oid, c), user))


@router.get("/history")
def history(user: User = Depends(courier_role), db: Session = Depends(get_db)):
    c = _courier(user)
    rows = db.scalars(select(Order).where(Order.courier_id == c.id, Order.status == S.delivered)
                      .order_by(Order.delivered_at.desc()).limit(100)).all()
    return [order_out(db, o) for o in rows]
