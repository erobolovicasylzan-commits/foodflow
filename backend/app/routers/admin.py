"""Панель администратора и служебные эндпоинты."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import Base, get_db
from ..models import (
    Courier, Order, OrderStatus as S, OrderStatusHistory, PromoCode, Restaurant, Role,
    TransitionResult, User,
)
from ..schemas import PromoIn, PromoPatch, ReasonIn, RestaurantStatePatch, ShiftIn
from ..security import require
from ..serializers import courier_out, history_out, order_out, promo_out, restaurant_card
from ..services import orders as svc
from ..services import status_machine as sm
from ..services.courier_assign import active_counts, assign_courier
from ..services.locks import lock_backend
from ..services.timeutil import aware
from .partner import day_start_utc

router = APIRouter(prefix="/api/admin", tags=["Администратор"])
admin = require(Role.admin)

PAID_STATUSES = [S.paid, S.accepted, S.cooking, S.ready, S.courier_assigned, S.picked_up, S.delivered]


@router.get("/dashboard")
def dashboard(user: User = Depends(admin), db: Session = Depends(get_db)):
    since = day_start_utc()
    today = db.scalars(select(Order).where(Order.created_at >= since)).all()
    paid = [o for o in today if o.status in PAID_STATUSES]
    delivered = [o for o in today if o.status == S.delivered and o.delivered_at]
    times = [(aware(o.delivered_at) - aware(o.created_at)).total_seconds() / 60 for o in delivered]
    rejected = db.scalar(select(func.count()).select_from(OrderStatusHistory).where(
        OrderStatusHistory.created_at >= since, OrderStatusHistory.result == TransitionResult.rejected))
    metrics = {
        "orders": len(paid) + len([o for o in today if o.status == S.cancelled]),
        "turnover": sum(o.total for o in paid),
        "avg_check": round(sum(o.total for o in paid) / len(paid)) if paid else 0,
        "avg_delivery_min": round(sum(times) / len(times)) if times else None,
        "couriers_on_shift": db.scalar(select(func.count()).select_from(Courier).where(Courier.is_on_shift.is_(True))),
        "cancelled": len([o for o in today if o.status == S.cancelled]),
        "active": len([o for o in today if o.status not in sm.TERMINAL and o.status != S.created]),
        "rejected_attempts": rejected,
    }
    by_rest = {}
    for o in paid:
        e = by_rest.setdefault(o.restaurant_id, {"restaurant_id": o.restaurant_id, "name": o.restaurant.name,
                                                  "orders": 0, "revenue": 0})
        e["orders"] += 1
        e["revenue"] += o.items_total - o.discount
    return {
        "metrics": metrics,
        "by_restaurant": sorted(by_rest.values(), key=lambda x: -x["orders"]),
        "events": events(limit=30, user=user, db=db),
    }


@router.get("/events")
def events(since_id: int = 0, limit: int = Query(50, le=500), user: User = Depends(admin),
           db: Session = Depends(get_db)):
    rows = db.execute(
        select(OrderStatusHistory, Restaurant.name)
        .join(Order, Order.id == OrderStatusHistory.order_id)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(OrderStatusHistory.id > since_id)
        .order_by(OrderStatusHistory.id.desc()).limit(limit)
    ).all()
    return [{**history_out(h), "restaurant": name} for h, name in rows]


# --- заказы ----------------------------------------------------------------------
@router.get("/orders")
def all_orders(scope: str = Query("active", pattern="^(active|all|delivered|cancelled)$"),
               restaurant_id: int | None = None, user: User = Depends(admin), db: Session = Depends(get_db)):
    stmt = select(Order).order_by(Order.id.desc())
    if scope == "active":
        stmt = stmt.where(Order.status.not_in(sm.TERMINAL))
    elif scope == "delivered":
        stmt = stmt.where(Order.status == S.delivered)
    elif scope == "cancelled":
        stmt = stmt.where(Order.status == S.cancelled)
    if restaurant_id:
        stmt = stmt.where(Order.restaurant_id == restaurant_id)
    return [order_out(db, o) for o in db.scalars(stmt.limit(300))]


@router.post("/orders/{oid}/cancel")
def cancel_order(oid: int, body: ReasonIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    svc.cancel(db, o, Role.admin, user, body.reason or "Отменён администратором")
    return order_out(db, o, full=True)


@router.post("/orders/{oid}/assign")
def assign(oid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    if o.status != S.ready:
        raise HTTPException(409, "Назначить курьера можно только готовому заказу")
    c = assign_courier(db, o)
    if c is None:
        raise HTTPException(409, "Нет свободного курьера в радиусе 5 км")
    return order_out(db, o, full=True)


# --- рестораны -------------------------------------------------------------------------
@router.get("/restaurants")
def restaurants(user: User = Depends(admin), db: Session = Depends(get_db)):
    since = day_start_utc()
    out = []
    for r in db.scalars(select(Restaurant).order_by(Restaurant.id)):
        orders = db.scalars(select(Order).where(Order.restaurant_id == r.id, Order.created_at >= since,
                                                Order.status.in_(PAID_STATUSES))).all()
        card = restaurant_card(r)
        card["orders_today"] = len(orders)
        card["revenue_today"] = sum(o.items_total - o.discount for o in orders if o.status == S.delivered)
        out.append(card)
    return out


@router.patch("/restaurants/{rid}")
def set_restaurant_state(rid: int, body: RestaurantStatePatch, user: User = Depends(admin),
                         db: Session = Depends(get_db)):
    r = db.get(Restaurant, rid)
    if r is None:
        raise HTTPException(404, "Ресторан не найден")
    r.state = body.state
    db.commit()
    return restaurant_card(r)


# --- курьеры ---------------------------------------------------------------------------
@router.get("/couriers")
def couriers(user: User = Depends(admin), db: Session = Depends(get_db)):
    counts = active_counts(db)
    since = day_start_utc()
    out = []
    for c in db.scalars(select(Courier).order_by(Courier.id)):
        done = db.scalars(select(Order).where(Order.courier_id == c.id, Order.status == S.delivered,
                                              Order.delivered_at >= since)).all()
        d = courier_out(c, counts.get(c.id, 0))
        d["deliveries_today"] = len(done)
        d["earnings_today"] = sum(o.courier_earning or 0 for o in done)
        out.append(d)
    return out


@router.patch("/couriers/{cid}/shift")
def courier_shift(cid: int, body: ShiftIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    c = db.get(Courier, cid)
    if c is None:
        raise HTTPException(404, "Курьер не найден")
    return courier_out(svc.courier_set_shift(db, c, body.on))


# --- промокоды -------------------------------------------------------------------------
@router.get("/promo-codes")
def promos(user: User = Depends(admin), db: Session = Depends(get_db)):
    return [promo_out(p) for p in db.scalars(select(PromoCode).order_by(PromoCode.id))]


@router.post("/promo-codes", status_code=201)
def create_promo(body: PromoIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    if db.scalar(select(PromoCode.id).where(PromoCode.code == body.code)):
        raise HTTPException(409, "Такой промокод уже есть")
    if body.discount_type.value == "percent" and body.value > 100:
        raise HTTPException(422, "Скидка не больше 100 %")
    p = PromoCode(**body.model_dump())
    db.add(p)
    db.commit()
    return promo_out(p)


@router.patch("/promo-codes/{pid}")
def patch_promo(pid: int, body: PromoPatch, user: User = Depends(admin), db: Session = Depends(get_db)):
    p = db.get(PromoCode, pid)
    if p is None:
        raise HTTPException(404, "Промокод не найден")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    db.commit()
    return promo_out(p)


# --- служебное ---------------------------------------------------------------------------
@router.get("/tables")
def table_counts(user: User = Depends(admin), db: Session = Depends(get_db)):
    """Число строк во всех 12 таблицах — как на слайде «База данных»."""
    return [{"table_name": t, "rows": db.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar()}
            for t in Base.metadata.tables]


@router.post("/reset-demo")
def reset_demo(user: User = Depends(admin), db: Session = Depends(get_db)):
    if not settings.demo_mode:
        raise HTTPException(404, "Демо-режим выключен")
    from ..seed import reset_and_seed
    db.close()
    reset_and_seed()
    return {"ok": True}


@router.get("/system")
def system(user: User = Depends(admin)):
    return {"lock_backend": lock_backend(), "database": settings.database_url.split("://")[0]}
