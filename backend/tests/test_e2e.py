"""Группа 5 — сквозные сценарии через HTTP API (3 теста)."""
from datetime import timedelta

from sqlalchemy import select

from app.models import Order, PromoCode
from app.services.orders import run_housekeeping
from app.services.timeutil import now_utc

from .conftest import item, login, rest


def _addr(client, h):
    return client.get("/api/me/addresses", headers=h).json()[0]["id"]


def test_full_card_order_from_customer_to_door(client, db):
    c = login(client, "aidana@foodflow.kz")
    besh, tea = item(db, "dastarkhan", "Бешбармак"), item(db, "dastarkhan", "Чай с молоком")
    # Поиск «манты» находит все рестораны с этим блюдом
    names = {r["name"] for r in client.get("/api/restaurants", params={"q": "манты"}).json()}
    assert names == {"Дастархан", "Самбі", "Тары"}

    body = {"restaurant_id": rest(db, "dastarkhan").id, "address_id": _addr(client, c),
            "items": [{"menu_item_id": besh.id, "quantity": 1}, {"menu_item_id": tea.id, "quantity": 2}],
            "promo_code": "student10", "payment_method": "card", "card_number": "4242 4242 4242 4242"}
    q = client.post("/api/cart/quote", json=body, headers=c).json()
    r = client.post("/api/orders", json=body, headers=c)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "paid" and o["total"] == q["total"] and o["discount"] == 348
    oid = o["id"]

    p = login(client, "dastarkhan@foodflow.kz")
    assert [x["id"] for x in client.get("/api/partner/orders?scope=new", headers=p).json()] == [oid]
    assert client.post(f"/api/partner/orders/{oid}/accept", json={"cook_minutes": 15}, headers=p).status_code == 200
    assert client.post(f"/api/partner/orders/{oid}/start", headers=p).status_code == 200
    ready = client.post(f"/api/partner/orders/{oid}/ready", headers=p).json()
    assert ready["status"] == "courier_assigned" and ready["courier"]["name"] == "Алишер Касымов"

    k = login(client, "alisher@foodflow.kz")
    me = client.get("/api/courier/me", headers=k).json()
    assert [x["id"] for x in me["active_orders"]] == [oid]
    assert "214К" in me["active_orders"][0]["courier_comment"]
    assert client.post(f"/api/courier/orders/{oid}/pickup", headers=k).json()["status"] == "picked_up"
    assert client.post(f"/api/courier/orders/{oid}/deliver", headers=k).json()["status"] == "delivered"
    assert client.get("/api/courier/me", headers=k).json()["today"]["deliveries"] == 1

    full = client.get(f"/api/orders/{oid}", headers=c).json()
    assert len(full["timeline"]) == 8 and full["courier_score"] == 0.93
    assert client.post(f"/api/orders/{oid}/review", json={"restaurant_rating": 5, "courier_rating": 5},
                       headers=c).status_code == 201

    a = login(client, "admin@foodflow.kz")
    dash = client.get("/api/admin/dashboard", headers=a).json()
    assert dash["metrics"]["orders"] == 1 and dash["metrics"]["turnover"] == o["total"]
    tables = {t["table_name"]: t["rows"] for t in client.get("/api/admin/tables", headers=a).json()}
    assert len(tables) == 12 and tables["menu_items"] == 53 and tables["reviews"] == 1


def test_cash_order_rejected_by_restaurant_returns_promo(client, db):
    c = login(client, "aidana@foodflow.kz")
    burger = item(db, "burger-loft", "Бургер с беконом")
    body = {"restaurant_id": rest(db, "burger-loft").id, "address_id": _addr(client, c),
            "items": [{"menu_item_id": burger.id, "quantity": 2}], "promo_code": "WELCOME500",
            "payment_method": "cash"}
    o = client.post("/api/orders", json=body, headers=c).json()
    assert o["status"] == "paid" and o["discount"] == 500
    assert db.scalar(select(PromoCode.used_count).where(PromoCode.code == "WELCOME500")) == 1

    p = login(client, "burger-loft@foodflow.kz")
    r = client.post(f"/api/partner/orders/{o['id']}/reject", json={"reason": "Закончилась говядина"}, headers=p)
    assert r.json()["status"] == "cancelled"
    full = client.get(f"/api/orders/{o['id']}", headers=c).json()
    assert full["payments"][0]["status"] == "failed"
    db.expire_all()
    assert db.scalar(select(PromoCode.used_count).where(PromoCode.code == "WELCOME500")) == 0
    # Стоп-лист: казы заказать нельзя
    kazy = item(db, "dastarkhan", "Казы")
    bad = {**body, "restaurant_id": rest(db, "dastarkhan").id, "promo_code": None,
           "items": [{"menu_item_id": kazy.id, "quantity": 1}]}
    assert client.post("/api/orders", json=bad, headers=c).status_code == 422


def test_declined_card_and_2_minute_restaurant_timer(client, db):
    c = login(client, "aidana@foodflow.kz")
    besh = item(db, "dastarkhan", "Бешбармак")
    body = {"restaurant_id": rest(db, "dastarkhan").id, "address_id": _addr(client, c),
            "items": [{"menu_item_id": besh.id, "quantity": 1}], "payment_method": "card"}
    o = client.post("/api/orders", json=body, headers=c).json()
    assert o["status"] == "created"
    r = client.post(f"/api/orders/{o['id']}/pay", json={"card_number": "4000 0000 0000 0002"}, headers=c)
    assert r.status_code == 402
    r = client.post(f"/api/orders/{o['id']}/pay", json={"card_number": "4242 4242 4242 4242"}, headers=c)
    assert r.json()["status"] == "paid" and 0 < r.json()["accept_seconds_left"] <= 120

    # Ресторан молчит больше 2 минут — система отменяет заказ и возвращает деньги
    res = run_housekeeping(db, now=now_utc() + timedelta(minutes=3))
    assert res["expired"] == 1
    full = client.get(f"/api/orders/{o['id']}", headers=c).json()
    assert full["status"] == "cancelled" and full["cancel_reason"] == "Ресторан не ответил за 2 минуты"
    assert [p["status"] for p in full["payments"]] == ["failed", "refunded"]
