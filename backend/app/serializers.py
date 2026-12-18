"""Преобразование моделей в JSON для API."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import COURIER_MIN_PER_KM, COURIER_PICKUP_MIN
from .models import (
    Address, Courier, MenuItem, Order, OrderStatusHistory, Payment, PromoCode,
    Restaurant, Review, User,
)
from .services import status_machine as sm
from .services.orders import restaurant_open_state
from .services.timeutil import aware, iso, now_utc


def user_out(u: User) -> dict:
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name, "phone": u.phone,
        "role": u.role.value, "restaurant_id": u.restaurant_id,
        "courier_id": u.courier.id if u.courier else None,
    }


def address_out(a: Address, distance_km: float | None = None) -> dict:
    d = {
        "id": a.id, "label": a.label, "street": a.street, "apartment": a.apartment,
        "entrance": a.entrance, "floor": a.floor, "courier_comment": a.courier_comment,
        "lat": a.lat, "lng": a.lng,
    }
    if distance_km is not None:
        d["distance_km"] = distance_km
    return d


def delivery_window(r: Restaurant, distance_km: float | None) -> tuple[int, int]:
    travel = (distance_km if distance_km is not None else 3.0) * COURIER_MIN_PER_KM + COURIER_PICKUP_MIN
    lo = int(round((r.avg_cook_min + travel) / 5) * 5)
    return lo, lo + 10


def restaurant_card(r: Restaurant, distance_km: float | None = None, at: datetime | None = None,
                    matched: list[MenuItem] | None = None) -> dict:
    is_open, label = restaurant_open_state(r, at)
    lo, hi = delivery_window(r, distance_km)
    d = {
        "id": r.id, "name": r.name, "slug": r.slug, "cuisine": r.cuisine, "description": r.description,
        "address": r.address, "lat": r.lat, "lng": r.lng, "rating": r.rating,
        "min_order": r.min_order, "free_delivery_from": r.free_delivery_from,
        "opens_at": r.opens_at, "closes_at": r.closes_at, "state": r.state.value,
        "is_open": is_open, "open_label": label, "color": r.color,
        "delivery_min": lo, "delivery_max": hi, "distance_km": distance_km,
    }
    if matched is not None:
        d["matched_items"] = [menu_item_out(m) for m in matched]
    return d


def menu_item_out(m: MenuItem) -> dict:
    return {
        "id": m.id, "restaurant_id": m.restaurant_id, "category_id": m.category_id,
        "category": m.category.name if m.category else None,
        "name": m.name, "description": m.description, "price": m.price,
        "weight_g": m.weight_g, "is_available": m.is_available,
    }


def restaurant_full(r: Restaurant, distance_km: float | None = None) -> dict:
    d = restaurant_card(r, distance_km)
    d["categories"] = [
        {"id": c.id, "name": c.name,
         "items": [menu_item_out(m) for m in sorted(c.items, key=lambda x: x.id)]}
        for c in r.categories
    ]
    return d


def promo_out(p: PromoCode) -> dict:
    return {
        "id": p.id, "code": p.code, "description": p.description,
        "discount_type": p.discount_type.value, "value": p.value, "max_discount": p.max_discount,
        "min_order": p.min_order, "usage_limit": p.usage_limit, "used_count": p.used_count,
        "is_active": p.is_active,
    }


def courier_out(c: Courier, active: int | None = None) -> dict:
    d = {
        "id": c.id, "user_id": c.user_id, "name": c.user.full_name, "phone": c.user.phone,
        "transport": c.transport, "rating": c.rating, "is_on_shift": c.is_on_shift,
        "lat": c.lat, "lng": c.lng, "shift_started_at": iso(c.shift_started_at),
    }
    if active is not None:
        d["active_orders"] = active
    return d


def history_out(h: OrderStatusHistory) -> dict:
    return {
        "id": h.id, "order_id": h.order_id,
        "from_status": h.from_status.value if h.from_status else None,
        "to_status": h.to_status.value, "result": h.result.value,
        "changed_by_role": h.changed_by_role.value, "changed_by_user_id": h.changed_by_user_id,
        "note": h.note, "created_at": iso(h.created_at),
    }


def payment_out(p: Payment) -> dict:
    return {
        "id": p.id, "method": p.method.value, "amount": p.amount, "status": p.status.value,
        "provider": p.provider, "card_last4": p.card_last4, "error": p.error, "created_at": iso(p.created_at),
    }


def order_out(db: Session, o: Order, full: bool = False) -> dict:
    now = now_utc()
    d = {
        "id": o.id, "status": o.status.value, "status_label": sm.STATUS_LABELS[o.status],
        "restaurant": {"id": o.restaurant.id, "name": o.restaurant.name, "address": o.restaurant.address,
                       "lat": o.restaurant.lat, "lng": o.restaurant.lng},
        "customer": {"id": o.customer.id, "name": o.customer.full_name, "phone": o.customer.phone},
        "items": [{"name": i.name, "price": i.price, "quantity": i.quantity, "sum": i.price * i.quantity}
                  for i in o.items],
        "items_count": sum(i.quantity for i in o.items),
        "address_text": o.address_text, "address_lat": o.address_lat, "address_lng": o.address_lng,
        "courier_comment": o.courier_comment, "customer_comment": o.customer_comment,
        "distance_km": o.distance_km, "items_total": o.items_total, "discount": o.discount,
        "promo_code": o.promo_code.code if o.promo_code else None,
        "delivery_fee": o.delivery_fee, "total": o.total, "is_peak": o.is_peak,
        "payment_method": o.payment_method.value,
        "scheduled_for": iso(o.scheduled_for), "cook_minutes": o.cook_minutes,
        "ready_eta": iso(o.ready_eta), "delivery_eta": iso(o.delivery_eta),
        "accept_deadline": iso(o.accept_deadline),
        "accept_seconds_left": (
            max(0, int((aware(o.accept_deadline) - now).total_seconds()))
            if o.accept_deadline and o.status.value == "paid" else None
        ),
        "courier": None, "courier_score": o.courier_score, "courier_earning": o.courier_earning,
        "cancel_reason": o.cancel_reason,
        "created_at": iso(o.created_at), "delivered_at": iso(o.delivered_at),
        "allowed_next": [s.value for s in sm.allowed_next(o.status)],
    }
    if o.courier:
        d["courier"] = {"id": o.courier.id, "name": o.courier.user.full_name, "phone": o.courier.user.phone,
                        "rating": o.courier.rating, "transport": o.courier.transport,
                        "lat": o.courier.lat, "lng": o.courier.lng}
    hist = db.scalars(select(OrderStatusHistory).where(OrderStatusHistory.order_id == o.id)
                      .order_by(OrderStatusHistory.id)).all()
    # Время каждого этапа для шкалы клиента
    d["timeline"] = {h.to_status.value: iso(h.created_at) for h in hist if h.result.value == "ok"}
    if full:
        d["history"] = [history_out(h) for h in hist]
        d["payments"] = [payment_out(p) for p in
                         db.scalars(select(Payment).where(Payment.order_id == o.id).order_by(Payment.id))]
        rv = db.scalar(select(Review).where(Review.order_id == o.id))
        d["review"] = ({"restaurant_rating": rv.restaurant_rating, "courier_rating": rv.courier_rating,
                        "comment": rv.comment} if rv else None)
    return d
