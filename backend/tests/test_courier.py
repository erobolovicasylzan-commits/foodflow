"""Группа 4 — назначение курьера по Score (7 тестов)."""
import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import Courier, OrderStatus as S, User
from app.services import orders as svc
from app.services.courier_assign import courier_earning, score
from app.services.locks import assignment_lock

from .conftest import make_ready, rest, user


def courier(db, email) -> Courier:
    return db.scalar(select(Courier).join(User).where(User.email == email))


def only_on_shift(db, *emails):
    for c in db.scalars(select(Courier)):
        c.is_on_shift = c.user.email in emails
    db.commit()


def test_score_matches_slide():
    # 60 % близость, 25 % рейтинг, 15 % свободность
    assert score(0.5, 4.9, 0) == 0.93   # Алишер — назначен
    assert score(1.2, 4.7, 0) == 0.84   # Дана


def test_outside_5km_radius_not_candidate():
    assert score(5.1, 5.0, 0) is None
    assert score(5.0, 5.0, 0) is not None


def test_max_two_orders_and_free_factor():
    assert score(1.0, 4.8, 2) is None
    assert score(1.0, 4.8, 1) < score(1.0, 4.8, 0)
    # один заказ на руках отнимает 0,15 × 0,5 = 0,075 (± усечение до сотых)
    assert score(1.0, 4.8, 0) - score(1.0, 4.8, 1) == pytest.approx(0.075, abs=0.006)


def test_best_courier_is_assigned(db):
    o = make_ready(db)
    assert o.status == S.courier_assigned
    assert o.courier.user.full_name == "Алишер Касымов"
    assert o.courier_score == 0.93
    assert o.courier_earning == courier_earning(o.distance_km)


def test_waits_without_couriers_then_assigned_on_shift_start(db):
    only_on_shift(db)  # никого на смене
    o = make_ready(db)
    assert o.status == S.ready and o.courier_id is None
    erlan = courier(db, "erlan@foodflow.kz")
    erlan.lat, erlan.lng = rest(db, "dastarkhan").lat, rest(db, "dastarkhan").lng
    svc.courier_set_shift(db, erlan, True)
    db.refresh(o)
    assert o.status == S.courier_assigned and o.courier_id == erlan.id


def test_courier_gets_at_most_two_orders(db):
    only_on_shift(db, "alisher@foodflow.kz")
    orders = [make_ready(db) for _ in range(3)]
    assert [o.status for o in orders] == [S.courier_assigned, S.courier_assigned, S.ready]
    # Курьер доставил первый — третий заказ сразу назначается ему же
    a = orders[0].courier.user
    svc.courier_pickup(db, orders[0], a)
    svc.courier_deliver(db, orders[0], a)
    db.refresh(orders[2])
    assert orders[2].status == S.courier_assigned


def test_lock_is_exclusive_and_shift_end_guard(db):
    got = []
    with assignment_lock():
        t = threading.Thread(target=lambda: got.append(_try_lock()))
        t.start()
        t.join()
    assert got == [False]   # пока блокировка занята, второй поток её не получит

    o = make_ready(db)
    with pytest.raises(HTTPException) as e:
        svc.courier_set_shift(db, o.courier, False)
    assert e.value.status_code == 409


def _try_lock():
    try:
        with assignment_lock(wait=0.2):
            return True
    except TimeoutError:
        return False
