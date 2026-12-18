"""Клиент: адреса, заказы, оплата, отслеживание, отзыв. Общий эндпоинт перехода статуса."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Address, Order, OrderStatus as S, OrderStatusHistory, PaymentMethod, Restaurant,
    Review, Role, User,
)
from ..schemas import AddressIn, OrderIn, PayIn, ReasonIn, ReviewIn, TransitionIn
from ..security import current_user, require
from ..serializers import address_out, history_out, order_out
from ..services import orders as svc
from ..services import status_machine as sm
from ..services.courier_assign import assign_courier
from ..services.geo import road_km

router = APIRouter(prefix="/api", tags=["Клиент и заказы"])
customer_only = require(Role.customer)


# --- адреса ---------------------------------------------------------------------
@router.get("/me/addresses")
def my_addresses(restaurant_id: int | None = None, user: User = Depends(customer_only),
                 db: Session = Depends(get_db)):
    r = db.get(Restaurant, restaurant_id) if restaurant_id else None
    return [address_out(a, road_km(r.lat, r.lng, a.lat, a.lng) if r else None) for a in user.addresses]


@router.post("/me/addresses", status_code=201)
def add_address(body: AddressIn, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    a = Address(user_id=user.id, **body.model_dump())
    db.add(a)
    db.commit()
    return address_out(a)


@router.delete("/me/addresses/{aid}", status_code=204)
def delete_address(aid: int, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    a = db.get(Address, aid)
    if a is None or a.user_id != user.id:
        raise HTTPException(404, "Адрес не найден")
    db.delete(a)
    db.commit()


# --- доступ к заказу ---------------------------------------------------------------
def get_order_for(db: Session, oid: int, user: User) -> Order:
    o = db.get(Order, oid)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    ok = (
        user.role == Role.admin
        or (user.role == Role.customer and o.customer_id == user.id)
        or (user.role == Role.restaurant and o.restaurant_id == user.restaurant_id)
        or (user.role == Role.courier and user.courier and o.courier_id == user.courier.id)
    )
    if not ok:
        raise HTTPException(404, "Заказ не найден")
    return o


# --- заказы клиента -----------------------------------------------------------------
@router.post("/orders", status_code=201)
def create_order(body: OrderIn, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    order = svc.create_order(
        db, user, restaurant_id=body.restaurant_id,
        items=[(i.menu_item_id, i.quantity) for i in body.items],
        address_id=body.address_id, payment_method=body.payment_method,
        promo_code=body.promo_code, scheduled_for=body.scheduled_for, comment=body.comment,
    )
    payment_error = None
    if body.payment_method == PaymentMethod.card and body.card_number:
        try:
            svc.pay_order(db, order, user, body.card_number)
        except HTTPException as e:
            payment_error = e.detail
    db.refresh(order)
    out = order_out(db, order, full=True)
    out["payment_error"] = payment_error
    return out


@router.post("/orders/{oid}/pay")
def pay(oid: int, body: PayIn, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    order = get_order_for(db, oid, user)
    svc.pay_order(db, order, user, body.card_number)
    db.refresh(order)
    return order_out(db, order, full=True)


@router.get("/orders")
def my_orders(scope: str = Query("all", pattern="^(all|active|done)$"),
              user: User = Depends(customer_only), db: Session = Depends(get_db)):
    stmt = select(Order).where(Order.customer_id == user.id).order_by(Order.id.desc())
    if scope == "active":
        stmt = stmt.where(Order.status.not_in(sm.TERMINAL))
    elif scope == "done":
        stmt = stmt.where(Order.status.in_(sm.TERMINAL))
    return [order_out(db, o) for o in db.scalars(stmt.limit(100))]


@router.get("/orders/{oid}")
def get_order(oid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return order_out(db, get_order_for(db, oid, user), full=True)


@router.get("/orders/{oid}/history")
def order_history(oid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_order_for(db, oid, user)
    rows = db.scalars(select(OrderStatusHistory).where(OrderStatusHistory.order_id == oid)
                      .order_by(OrderStatusHistory.id))
    return [history_out(h) for h in rows]


@router.post("/orders/{oid}/cancel")
def customer_cancel(oid: int, body: ReasonIn, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    order = get_order_for(db, oid, user)
    svc.cancel(db, order, Role.customer, user, body.reason or "Отменён клиентом")
    return order_out(db, order, full=True)


@router.post("/orders/{oid}/review", status_code=201)
def review(oid: int, body: ReviewIn, user: User = Depends(customer_only), db: Session = Depends(get_db)):
    order = get_order_for(db, oid, user)
    if order.status != S.delivered:
        raise HTTPException(409, "Отзыв можно оставить только после доставки")
    if db.scalar(select(Review.id).where(Review.order_id == oid)):
        raise HTTPException(409, "Отзыв уже оставлен")
    db.add(Review(order_id=oid, customer_id=user.id, restaurant_id=order.restaurant_id,
                  courier_id=order.courier_id, restaurant_rating=body.restaurant_rating,
                  courier_rating=body.courier_rating if order.courier_id else None, comment=body.comment))
    db.commit()
    return order_out(db, order, full=True)


# --- общий переход статуса (вкладка «Журнал и API») ------------------------------------
@router.post("/orders/{oid}/transition")
def generic_transition(oid: int, body: TransitionIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    """Перевести заказ в статус от имени текущего пользователя.

    Любая запрещённая попытка возвращает 409/403 и записывается в журнал как rejected.
    """
    order = db.get(Order, oid)
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    to, role = body.to_status, user.role
    if to == S.accepted and role == Role.restaurant:
        svc.restaurant_accept(db, order, user, body.cook_minutes or 25)
    elif to == S.cooking and role == Role.restaurant:
        svc.restaurant_start_cooking(db, order, user)
    elif to == S.ready and role == Role.restaurant:
        svc.restaurant_ready(db, order, user)
    elif to == S.picked_up and role == Role.courier:
        svc.courier_pickup(db, order, user)
    elif to == S.delivered and role == Role.courier:
        svc.courier_deliver(db, order, user)
    elif to == S.cancelled:
        svc.cancel(db, order, role, user, body.reason or f"Отменён ({role.value})")
    elif to == S.courier_assigned and role == Role.admin and order.status == S.ready:
        if assign_courier(db, order) is None:
            raise HTTPException(409, "Нет свободного курьера в радиусе 5 км")
    else:
        sm.transition(db, order, to, role, user)
    db.refresh(order)
    return order_out(db, order, full=True)
