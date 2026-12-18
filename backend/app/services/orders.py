"""Сценарии заказа: создание, оплата, действия ресторана и курьера, отмена, фоновые проверки."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import (
    COOKING_TIME_OPTIONS, COURIER_MIN_PER_KM, COURIER_PICKUP_MIN, LOCAL_TZ,
    RESTAURANT_ACCEPT_TIMEOUT_SEC,
)
from ..models import (
    Address, Courier, MenuItem, Order, OrderItem, OrderStatus as S, OrderStatusHistory, Payment,
    PaymentMethod, PaymentStatus, PromoCode, Restaurant, RestaurantState, Role,
    TransitionResult, User,
)
from . import status_machine as sm
from .courier_assign import assign_courier, assign_waiting
from .geo import road_km
from .payments import gateway
from .pricing import PricingError, Quote, build_quote
from .timeutil import aware, local, now_utc

UNPAID_TTL_MIN = 15


# --- ресторан открыт? ---------------------------------------------------------
def restaurant_open_state(r: Restaurant, at: datetime | None = None) -> tuple[bool, str]:
    """(открыт?, подпись для карточки)."""
    at = at or now_utc()
    if r.state == RestaurantState.closed:
        return False, "Закрыт"
    if r.state == RestaurantState.paused:
        return False, "Приём заказов на паузе"
    h = local(at).hour
    if r.opens_at <= h < r.closes_at or (r.opens_at == 0 and r.closes_at >= 24):
        return True, "Открыт"
    return False, f"Закрыт до {r.opens_at:02d}:00"


# --- корзина ------------------------------------------------------------------
def load_promo(db: Session, code: str | None) -> PromoCode | None:
    if not code:
        return None
    promo = db.scalar(select(PromoCode).where(PromoCode.code == code.strip().upper()))
    if promo is None:
        raise PricingError(f"Промокод {code.strip().upper()} не найден")
    return promo


def quote_for(db: Session, restaurant_id: int, items: list[tuple[int, int]],
              lat: float, lng: float, promo_code: str | None,
              at: datetime | None = None) -> tuple[Restaurant, Quote]:
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(404, "Ресторан не найден")
    ids = [i for i, _ in items]
    menu = {m.id: m for m in db.scalars(select(MenuItem).where(MenuItem.id.in_(ids)))}
    pairs = []
    for mid, qty in items:
        if mid not in menu:
            raise PricingError(f"Блюдо #{mid} не найдено")
        pairs.append((menu[mid], qty))
    dist = road_km(r.lat, r.lng, lat, lng)
    return r, build_quote(r, pairs, dist, at or now_utc(), load_promo(db, promo_code))


# --- создание и оплата ----------------------------------------------------------
def create_order(db: Session, customer: User, *, restaurant_id: int, items: list[tuple[int, int]],
                 address_id: int, payment_method: PaymentMethod, promo_code: str | None = None,
                 scheduled_for: datetime | None = None, comment: str | None = None,
                 at: datetime | None = None) -> Order:
    at = at or now_utc()
    addr = db.get(Address, address_id)
    if addr is None or addr.user_id != customer.id:
        raise HTTPException(404, "Адрес не найден")
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(404, "Ресторан не найден")
    is_open, label = restaurant_open_state(r, at)
    if not is_open:
        raise HTTPException(409, f"«{r.name}»: {label.lower()}")
    if scheduled_for is not None:
        scheduled_for = aware(scheduled_for).astimezone(timezone.utc)
        if scheduled_for < at + timedelta(minutes=30):
            raise HTTPException(422, "Доставка ко времени — не раньше чем через 30 минут")
        if scheduled_for.astimezone(LOCAL_TZ).minute % 30 != 0:
            raise HTTPException(422, "Время доставки выбирается интервалами по 30 минут")
    try:
        r, q = quote_for(db, restaurant_id, items, addr.lat, addr.lng, promo_code, at)
    except PricingError as e:
        raise HTTPException(422, str(e))

    parts = [addr.street]
    if addr.apartment:
        parts.append(f"кв. {addr.apartment}")
    if addr.entrance:
        parts.append(f"подъезд {addr.entrance}")
    if addr.floor:
        parts.append(f"{addr.floor} этаж")
    promo = load_promo(db, promo_code)
    order = Order(
        customer_id=customer.id, restaurant_id=r.id, status=S.created,
        promo_code_id=promo.id if promo else None,
        address_text=", ".join(parts), address_lat=addr.lat, address_lng=addr.lng,
        courier_comment=addr.courier_comment, customer_comment=comment,
        distance_km=q.distance_km, items_total=q.items_total, discount=q.discount,
        delivery_fee=q.delivery_fee, total=q.total, is_peak=q.is_peak,
        payment_method=payment_method, scheduled_for=scheduled_for, created_at=at,
    )
    order.items = [OrderItem(menu_item_id=l.menu_item_id, name=l.name, price=l.price, quantity=l.quantity)
                   for l in q.lines]
    db.add(order)
    db.flush()
    sm.log(db, order, None, S.created, TransitionResult.ok, Role.customer, customer)
    db.commit()

    if payment_method == PaymentMethod.cash:
        # Наличные курьеру: платёж ожидает, заказ сразу уходит ресторану
        db.add(Payment(order_id=order.id, method=PaymentMethod.cash, amount=order.total,
                       status=PaymentStatus.pending, provider="cash"))
        _mark_paid(db, order, "Оплата наличными курьеру")
    return order


def _mark_paid(db: Session, order: Order, note: str) -> None:
    if order.promo_code_id:
        promo = db.get(PromoCode, order.promo_code_id)
        promo.used_count += 1
    order.accept_deadline = now_utc() + timedelta(seconds=RESTAURANT_ACCEPT_TIMEOUT_SEC)
    sm.transition(db, order, S.paid, Role.system, note=note)


def pay_order(db: Session, order: Order, customer: User, card_number: str) -> Payment:
    if order.customer_id != customer.id:
        raise HTTPException(404, "Заказ не найден")
    if order.payment_method != PaymentMethod.card:
        raise HTTPException(409, "Заказ оплачивается наличными")
    if order.status != S.created:
        raise HTTPException(409, "Заказ уже оплачен или отменён")
    res = gateway.charge(order.total, card_number)
    pay = Payment(order_id=order.id, method=PaymentMethod.card, amount=order.total,
                  provider=gateway.name, provider_ref=res.ref, card_last4=res.last4,
                  status=PaymentStatus.succeeded if res.ok else PaymentStatus.failed, error=res.error)
    db.add(pay)
    db.commit()
    if not res.ok:
        raise HTTPException(402, res.error or "Платёж отклонён")
    _mark_paid(db, order, f"Карта •• {res.last4}")
    return pay


# --- ресторан -----------------------------------------------------------------
def restaurant_accept(db: Session, order: Order, user: User, cook_minutes: int) -> Order:
    if cook_minutes not in COOKING_TIME_OPTIONS:
        raise HTTPException(422, f"Время готовки: {', '.join(map(str, COOKING_TIME_OPTIONS))} минут")
    now = now_utc()
    if order.status == S.paid and order.accept_deadline and aware(order.accept_deadline) < now:
        expire_one(db, order)
        raise HTTPException(409, "Время на принятие заказа истекло")
    order.cook_minutes = cook_minutes
    start = now
    if order.scheduled_for:
        # к нужному времени: начать так, чтобы успеть приготовить и довезти
        travel = order.distance_km * COURIER_MIN_PER_KM + COURIER_PICKUP_MIN
        start = max(now, aware(order.scheduled_for) - timedelta(minutes=cook_minutes + travel))
    order.ready_eta = start + timedelta(minutes=cook_minutes)
    order.delivery_eta = order.ready_eta + timedelta(
        minutes=order.distance_km * COURIER_MIN_PER_KM + COURIER_PICKUP_MIN)
    return sm.transition(db, order, S.accepted, Role.restaurant, user, note=f"Готовка {cook_minutes} мин")


def restaurant_start_cooking(db: Session, order: Order, user: User) -> Order:
    if order.status == S.accepted and order.cook_minutes:
        order.ready_eta = now_utc() + timedelta(minutes=order.cook_minutes)
        order.delivery_eta = order.ready_eta + timedelta(
            minutes=order.distance_km * COURIER_MIN_PER_KM + COURIER_PICKUP_MIN)
    return sm.transition(db, order, S.cooking, Role.restaurant, user)


def restaurant_ready(db: Session, order: Order, user: User) -> Order:
    if order.status == S.cooking:
        order.ready_eta = now_utc()
    sm.transition(db, order, S.ready, Role.restaurant, user)
    assign_courier(db, order)  # система сразу ищет курьера
    db.refresh(order)
    return order


def restaurant_reject(db: Session, order: Order, user: User, reason: str | None) -> Order:
    order.cancel_reason = reason or "Ресторан отклонил заказ"
    sm.transition(db, order, S.cancelled, Role.restaurant, user, note=order.cancel_reason, commit=False)
    _refund(db, order)
    db.commit()
    return order


# --- курьер -------------------------------------------------------------------
def courier_pickup(db: Session, order: Order, user: User) -> Order:
    sm.transition(db, order, S.picked_up, Role.courier, user, commit=False)
    if user.courier:
        user.courier.lat, user.courier.lng = order.restaurant.lat, order.restaurant.lng
    order.delivery_eta = now_utc() + timedelta(minutes=order.distance_km * COURIER_MIN_PER_KM)
    db.commit()
    return order


def courier_deliver(db: Session, order: Order, user: User) -> Order:
    sm.transition(db, order, S.delivered, Role.courier, user, commit=False)
    order.delivered_at = now_utc()
    if user.courier:
        user.courier.lat, user.courier.lng = order.address_lat, order.address_lng
    for p in db.scalars(select(Payment).where(Payment.order_id == order.id)):
        if p.method == PaymentMethod.cash and p.status == PaymentStatus.pending:
            p.status = PaymentStatus.succeeded
    db.commit()
    assign_waiting(db)  # курьер освободился — пробуем ждущие заказы
    return order


def courier_set_shift(db: Session, courier: Courier, on: bool) -> Courier:
    if not on:
        busy = db.scalar(select(Order.id).where(Order.courier_id == courier.id,
                                                Order.status.in_(sm.ACTIVE_COURIER_STATUSES)))
        if busy:
            raise HTTPException(409, "Нельзя закончить смену с заказами на руках")
    courier.is_on_shift = on
    courier.shift_started_at = now_utc() if on else None
    db.commit()
    if on:
        assign_waiting(db)
    return courier


# --- отмена ---------------------------------------------------------------------
def cancel(db: Session, order: Order, role: Role, user: User | None, reason: str) -> Order:
    order.cancel_reason = reason
    sm.transition(db, order, S.cancelled, role, user, note=reason, commit=False)
    _refund(db, order)
    db.commit()
    return order


def _refund(db: Session, order: Order) -> None:
    for p in db.scalars(select(Payment).where(Payment.order_id == order.id)):
        if p.status == PaymentStatus.succeeded and p.method == PaymentMethod.card:
            gateway.refund(p.provider_ref or "", p.amount)
            p.status = PaymentStatus.refunded
        elif p.status == PaymentStatus.pending:
            p.status = PaymentStatus.failed
            p.error = "Заказ отменён"
    if order.promo_code_id and order.status == S.cancelled:
        # промокод возвращается, если заказ был оплачен
        was_paid = db.scalar(select(OrderStatusHistory.id).where(
            OrderStatusHistory.order_id == order.id, OrderStatusHistory.to_status == S.paid,
            OrderStatusHistory.result == TransitionResult.ok))
        if was_paid:
            promo = db.get(PromoCode, order.promo_code_id)
            promo.used_count = max(0, promo.used_count - 1)


# --- фоновые проверки -----------------------------------------------------------
def expire_one(db: Session, order: Order) -> None:
    cancel(db, order, Role.system, None, "Ресторан не ответил за 2 минуты")


def run_housekeeping(db: Session, now: datetime | None = None) -> dict:
    now = now or now_utc()
    expired = unpaid = 0
    for o in db.scalars(select(Order).where(Order.status == S.paid)).all():
        if o.accept_deadline and aware(o.accept_deadline) < now:
            expire_one(db, o)
            expired += 1
    for o in db.scalars(select(Order).where(Order.status == S.created)).all():
        if aware(o.created_at) < now - timedelta(minutes=UNPAID_TTL_MIN):
            cancel(db, o, Role.system, None, "Заказ не оплачен за 15 минут")
            unpaid += 1
    assigned = assign_waiting(db)
    return {"expired": expired, "unpaid_cancelled": unpaid, "assigned": assigned}
