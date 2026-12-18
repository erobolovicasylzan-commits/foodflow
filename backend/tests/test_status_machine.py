"""Группа 1 — автомат статусов (8 тестов)."""
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import OrderStatus as S, OrderStatusHistory, Role, TransitionResult
from app.services import orders as svc
from app.services import status_machine as sm

from .conftest import login, make_order, make_ready, user


def _history(db, oid):
    return db.scalars(select(OrderStatusHistory).where(OrderStatusHistory.order_id == oid)
                      .order_by(OrderStatusHistory.id)).all()


def test_main_path_roles():
    expected = [(S.created, S.paid, Role.system), (S.paid, S.accepted, Role.restaurant),
                (S.accepted, S.cooking, Role.restaurant), (S.cooking, S.ready, Role.restaurant),
                (S.ready, S.courier_assigned, Role.system), (S.courier_assigned, S.picked_up, Role.courier),
                (S.picked_up, S.delivered, Role.courier)]
    assert len(sm.MAIN_PATH) == 8
    for frm, to, role in expected:
        assert sm.can_transition(frm, to, role)
    assert not sm.can_transition(S.paid, S.accepted, Role.customer)
    assert not sm.can_transition(S.courier_assigned, S.picked_up, Role.restaurant)


def test_skip_status_is_rejected_409_and_logged(db):
    o = make_order(db, pay=False)
    with pytest.raises(HTTPException) as e:
        sm.transition(db, o, S.accepted, Role.restaurant, user(db, "dastarkhan@foodflow.kz"))
    assert e.value.status_code == 409
    db.refresh(o)
    assert o.status == S.created
    last = _history(db, o.id)[-1]
    assert (last.from_status, last.to_status, last.result) == (S.created, S.accepted, TransitionResult.rejected)


def test_only_own_restaurant_can_accept(db):
    o = make_order(db)
    with pytest.raises(HTTPException) as e:
        svc.restaurant_accept(db, o, user(db, "burger-loft@foodflow.kz"), 15)
    assert e.value.status_code == 403
    db.refresh(o)
    assert o.status == S.paid and o.cook_minutes is None
    assert _history(db, o.id)[-1].result == TransitionResult.rejected


def test_only_assigned_courier_can_pick_up(db):
    o = make_ready(db)
    assert o.status == S.courier_assigned
    other = user(db, "dana@foodflow.kz") if o.courier.user.email != "dana@foodflow.kz" else user(db, "alisher@foodflow.kz")
    with pytest.raises(HTTPException) as e:
        svc.courier_pickup(db, o, other)
    assert e.value.status_code == 403
    db.refresh(o)
    assert o.status == S.courier_assigned


def test_customer_accepting_delivered_order_gets_409(db, client):
    o = make_ready(db)
    svc.courier_pickup(db, o, o.courier.user)
    svc.courier_deliver(db, o, o.courier.user)
    h = login(client, "aidana@foodflow.kz")
    r = client.post(f"/api/orders/{o.id}/transition", json={"to_status": "accepted"}, headers=h)
    assert r.status_code == 409
    hist = client.get(f"/api/orders/{o.id}/history", headers=h).json()
    assert [x["result"] for x in hist].count("ok") == 8
    assert hist[-1] == {**hist[-1], "from_status": "delivered", "to_status": "accepted",
                        "result": "rejected", "changed_by_role": "customer"}
    assert client.get(f"/api/orders/{o.id}", headers=h).json()["status"] == "delivered"


def test_terminal_statuses_have_no_exits():
    for st in (S.delivered, S.cancelled):
        assert sm.allowed_next(st) == {}
        for to in S:
            for role in Role:
                assert not sm.can_transition(st, to, role)


def test_admin_cancel_only_before_cooking(db):
    admin = user(db, "admin@foodflow.kz")
    o1 = make_order(db)
    svc.restaurant_accept(db, o1, user(db, "dastarkhan@foodflow.kz"), 25)
    svc.cancel(db, o1, Role.admin, admin, "тест")
    assert o1.status == S.cancelled

    o2 = make_order(db)
    p = user(db, "dastarkhan@foodflow.kz")
    svc.restaurant_accept(db, o2, p, 25)
    svc.restaurant_start_cooking(db, o2, p)
    with pytest.raises(HTTPException) as e:
        svc.cancel(db, o2, Role.admin, admin, "поздно")
    assert e.value.status_code == 409
    db.refresh(o2)
    assert o2.status == S.cooking


def test_every_step_is_logged_with_role(db):
    o = make_ready(db)
    roles = [(h.from_status, h.to_status, h.changed_by_role) for h in _history(db, o.id)]
    assert roles == [
        (None, S.created, Role.customer), (S.created, S.paid, Role.system),
        (S.paid, S.accepted, Role.restaurant), (S.accepted, S.cooking, Role.restaurant),
        (S.cooking, S.ready, Role.restaurant), (S.ready, S.courier_assigned, Role.system),
    ]
    assert all(h.created_at is not None for h in _history(db, o.id))
