"""Назначение курьера по Score.

Score = 0,60 · близость к ресторану + 0,25 · рейтинг + 0,15 · свободность
  близость    = 1 − расстояние / 5 км   (дальше 5 км — не кандидат)
  рейтинг     = rating / 5
  свободность = 1 − активных_заказов / 2 (2 заказа — не кандидат)
Назначение выполняется под блокировкой (Redis или локальной).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import (
    COURIER_MAX_ACTIVE, COURIER_MIN_PER_KM, COURIER_PAY_BASE, COURIER_PAY_PER_KM,
    COURIER_SEARCH_RADIUS_KM, SCORE_W_DISTANCE, SCORE_W_FREE, SCORE_W_RATING,
)
from ..models import Courier, Order, OrderStatus, Restaurant, Role
from . import status_machine as sm
from .geo import road_km
from .locks import assignment_lock
from .timeutil import aware, now_utc


@dataclass
class Candidate:
    courier: Courier
    distance_km: float
    active: int
    score: float

    def as_dict(self) -> dict:
        return {
            "courier_id": self.courier.id,
            "name": self.courier.user.full_name,
            "distance_km": self.distance_km,
            "active_orders": self.active,
            "rating": self.courier.rating,
            "score": self.score,
        }


def score(distance_km: float, rating: float, active: int) -> float | None:
    """None — курьер не подходит (далеко или уже везёт максимум)."""
    if distance_km > COURIER_SEARCH_RADIUS_KM or active >= COURIER_MAX_ACTIVE:
        return None
    proximity = 1 - distance_km / COURIER_SEARCH_RADIUS_KM
    rating_n = max(0.0, min(rating, 5.0)) / 5
    free = 1 - active / COURIER_MAX_ACTIVE
    raw = SCORE_W_DISTANCE * proximity + SCORE_W_RATING * rating_n + SCORE_W_FREE * free
    return math.floor(raw * 100 + 1e-9) / 100  # 2 знака, без округления вверх


def active_counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(Order.courier_id, func.count())
        .where(Order.courier_id.is_not(None), Order.status.in_(sm.ACTIVE_COURIER_STATUSES))
        .group_by(Order.courier_id)
    ).all()
    return {cid: n for cid, n in rows}


def rank_candidates(db: Session, restaurant: Restaurant) -> list[Candidate]:
    counts = active_counts(db)
    out: list[Candidate] = []
    for c in db.scalars(select(Courier).where(Courier.is_on_shift.is_(True))):
        d = road_km(c.lat, c.lng, restaurant.lat, restaurant.lng)
        active = counts.get(c.id, 0)
        s = score(d, c.rating, active)
        if s is not None:
            out.append(Candidate(c, d, active, s))
    out.sort(key=lambda x: (-x.score, x.distance_km, x.courier.id))
    return out


def courier_earning(distance_km: float) -> int:
    return int(COURIER_PAY_BASE + COURIER_PAY_PER_KM * distance_km) // 10 * 10


def assign_courier(db: Session, order: Order) -> Candidate | None:
    """Назначает лучшего курьера заказу в статусе «Готов». None — свободных нет, повторим позже."""
    with assignment_lock():
        db.refresh(order)
        if order.status != OrderStatus.ready or order.courier_id is not None:
            return None
        candidates = rank_candidates(db, order.restaurant)
        if not candidates:
            return None
        best = candidates[0]
        order.courier_id = best.courier.id
        order.courier_score = best.score
        order.courier_earning = courier_earning(order.distance_km)
        now = now_utc()
        to_restaurant = now + timedelta(minutes=best.distance_km * COURIER_MIN_PER_KM)
        ready = aware(order.ready_eta) or now
        start = max(to_restaurant, ready)
        order.delivery_eta = start + timedelta(minutes=order.distance_km * COURIER_MIN_PER_KM)
        sm.transition(
            db, order, OrderStatus.courier_assigned, Role.system,
            note=f"{best.courier.user.full_name}, {best.distance_km} км, Score {best.score:.2f}",
        )
        return best


def assign_waiting(db: Session) -> int:
    """Пробует назначить курьеров всем «Готовым» заказам без курьера (самые старые первыми)."""
    n = 0
    ready = db.scalars(
        select(Order).where(Order.status == OrderStatus.ready, Order.courier_id.is_(None)).order_by(Order.id)
    ).all()
    for o in ready:
        if assign_courier(db, o):
            n += 1
    return n
