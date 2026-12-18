"""Кабинет ресторана (партнёра)."""
from __future__ import annotations

from datetime import datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import COOKING_TIME_OPTIONS, LOCAL_TZ
from ..db import get_db
from ..models import Category, MenuItem, Order, OrderStatus as S, Restaurant, Role, User
from ..schemas import AcceptIn, MenuItemCreate, MenuItemPatch, ReasonIn
from ..security import require
from ..serializers import menu_item_out, order_out, restaurant_card
from ..services import orders as svc
from ..services.timeutil import now_utc

router = APIRouter(prefix="/api/partner", tags=["Ресторан"])
partner = require(Role.restaurant)


def _restaurant(user: User, db: Session) -> Restaurant:
    if user.restaurant_id is None:
        raise HTTPException(403, "Аккаунт не привязан к ресторану")
    return db.get(Restaurant, user.restaurant_id)


def _order(db: Session, oid: int, user: User) -> Order:
    o = db.get(Order, oid)
    if o is None or o.restaurant_id != user.restaurant_id:
        raise HTTPException(404, "Заказ не найден")
    return o


def day_start_utc(now: datetime | None = None) -> datetime:
    local_now = (now or now_utc()).astimezone(LOCAL_TZ)
    return datetime.combine(local_now.date(), time(0), LOCAL_TZ).astimezone(timezone.utc)


@router.get("/restaurant")
def my_restaurant(user: User = Depends(partner), db: Session = Depends(get_db)):
    r = _restaurant(user, db)
    d = restaurant_card(r)
    d["cook_time_options"] = list(COOKING_TIME_OPTIONS)
    return d


@router.get("/orders")
def orders(scope: str = Query("new", pattern="^(new|active|done|all)$"),
           user: User = Depends(partner), db: Session = Depends(get_db)):
    r = _restaurant(user, db)
    stmt = select(Order).where(Order.restaurant_id == r.id)
    if scope == "new":
        stmt = stmt.where(Order.status == S.paid).order_by(Order.id)
    elif scope == "active":
        stmt = stmt.where(Order.status.in_([S.accepted, S.cooking, S.ready, S.courier_assigned])).order_by(Order.id)
    elif scope == "done":
        stmt = stmt.where(Order.status.in_([S.picked_up, S.delivered, S.cancelled]),
                          Order.created_at >= day_start_utc()).order_by(Order.id.desc())
    else:
        stmt = stmt.order_by(Order.id.desc()).limit(200)
    return [order_out(db, o) for o in db.scalars(stmt)]


@router.post("/orders/{oid}/accept")
def accept(oid: int, body: AcceptIn, user: User = Depends(partner), db: Session = Depends(get_db)):
    o = svc.restaurant_accept(db, _order(db, oid, user), user, body.cook_minutes)
    return order_out(db, o)


@router.post("/orders/{oid}/reject")
def reject(oid: int, body: ReasonIn, user: User = Depends(partner), db: Session = Depends(get_db)):
    o = svc.restaurant_reject(db, _order(db, oid, user), user, body.reason)
    return order_out(db, o)


@router.post("/orders/{oid}/start")
def start(oid: int, user: User = Depends(partner), db: Session = Depends(get_db)):
    return order_out(db, svc.restaurant_start_cooking(db, _order(db, oid, user), user))


@router.post("/orders/{oid}/ready")
def ready(oid: int, user: User = Depends(partner), db: Session = Depends(get_db)):
    return order_out(db, svc.restaurant_ready(db, _order(db, oid, user), user))


@router.get("/menu")
def menu(user: User = Depends(partner), db: Session = Depends(get_db)):
    r = _restaurant(user, db)
    cats = db.scalars(select(Category).where(Category.restaurant_id == r.id).order_by(Category.position)).all()
    items = db.scalars(select(MenuItem).where(MenuItem.restaurant_id == r.id).order_by(MenuItem.id)).all()
    return {"categories": [{"id": c.id, "name": c.name} for c in cats], "items": [menu_item_out(m) for m in items]}


@router.patch("/menu/{item_id}")
def patch_item(item_id: int, body: MenuItemPatch, user: User = Depends(partner), db: Session = Depends(get_db)):
    m = db.get(MenuItem, item_id)
    if m is None or m.restaurant_id != user.restaurant_id:
        raise HTTPException(404, "Блюдо не найдено")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(m, k, v)
    db.commit()
    return menu_item_out(m)


@router.post("/menu", status_code=201)
def add_item(body: MenuItemCreate, user: User = Depends(partner), db: Session = Depends(get_db)):
    r = _restaurant(user, db)
    if body.category_id is not None:
        c = db.get(Category, body.category_id)
        if c is None or c.restaurant_id != r.id:
            raise HTTPException(404, "Категория не найдена")
    m = MenuItem(restaurant_id=r.id, **body.model_dump())
    db.add(m)
    db.commit()
    return menu_item_out(m)


@router.get("/stats")
def stats(user: User = Depends(partner), db: Session = Depends(get_db)):
    r = _restaurant(user, db)
    since = day_start_utc()
    base = select(Order).where(Order.restaurant_id == r.id, Order.created_at >= since)
    orders_today = db.scalars(base).all()
    delivered = [o for o in orders_today if o.status == S.delivered]
    return {
        "orders_today": len([o for o in orders_today if o.status not in (S.created,)]),
        "delivered_today": len(delivered),
        "cancelled_today": len([o for o in orders_today if o.status == S.cancelled]),
        # выручка ресторана — стоимость блюд за вычетом скидки
        "revenue_today": sum(o.items_total - o.discount for o in delivered),
        "in_progress": len([o for o in orders_today if o.status in (S.accepted, S.cooking, S.ready)]),
        "stop_list": db.scalar(select(func.count()).select_from(MenuItem).where(
            MenuItem.restaurant_id == r.id, MenuItem.is_available.is_(False))),
    }
