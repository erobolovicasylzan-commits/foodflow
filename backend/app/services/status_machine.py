"""Автомат статусов заказа.

* Для каждого статуса задано, куда можно перейти дальше и какая роль это делает.
* Принять заказ может только ресторан этого заказа, забрать — только назначенный курьер.
* Запрещённый переход → 409 (неверный переход) или 403 (не та роль / чужой заказ),
  но попытка всё равно пишется в order_status_history с result = rejected.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import (
    Order, OrderStatus as S, OrderStatusHistory, Role, TransitionResult, User,
)

# статус → {куда: {кто может}}
TRANSITIONS: dict[S, dict[S, set[Role]]] = {
    S.created: {S.paid: {Role.system}, S.cancelled: {Role.customer, Role.admin, Role.system}},
    S.paid: {S.accepted: {Role.restaurant}, S.cancelled: {Role.restaurant, Role.admin, Role.system}},
    S.accepted: {S.cooking: {Role.restaurant}, S.cancelled: {Role.admin}},
    S.cooking: {S.ready: {Role.restaurant}},
    S.ready: {S.courier_assigned: {Role.system, Role.admin}},
    S.courier_assigned: {S.picked_up: {Role.courier}},
    S.picked_up: {S.delivered: {Role.courier}},
    S.delivered: {},
    S.cancelled: {},
}

# Основной путь — 8 статусов (для шкалы на фронтенде)
MAIN_PATH: list[S] = [
    S.created, S.paid, S.accepted, S.cooking, S.ready, S.courier_assigned, S.picked_up, S.delivered,
]
ACTIVE_COURIER_STATUSES = (S.courier_assigned, S.picked_up)
TERMINAL = (S.delivered, S.cancelled)

STATUS_LABELS = {
    S.created: "Создан", S.paid: "Оплачен", S.accepted: "Принят", S.cooking: "Готовится",
    S.ready: "Готов", S.courier_assigned: "Курьер назначен", S.picked_up: "У курьера",
    S.delivered: "Доставлен", S.cancelled: "Отменён",
}


class TransitionError(HTTPException):
    def __init__(self, status_code: int, detail: str):
        super().__init__(status_code=status_code, detail=detail)


def allowed_next(status: S) -> dict[S, set[Role]]:
    return TRANSITIONS.get(status, {})


def can_transition(frm: S, to: S, role: Role) -> bool:
    return role in TRANSITIONS.get(frm, {}).get(to, set())


def _owns(order: Order, role: Role, user: User | None) -> bool:
    """Проверка, что пользователь — участник именно этого заказа."""
    if role in (Role.system, Role.admin):
        return True
    if user is None:
        return False
    if role == Role.customer:
        return order.customer_id == user.id
    if role == Role.restaurant:
        return user.restaurant_id == order.restaurant_id
    if role == Role.courier:
        return user.courier is not None and order.courier_id == user.courier.id
    return False


def log(db: Session, order: Order, frm: S | None, to: S, result: TransitionResult,
        role: Role, user: User | None, note: str | None = None) -> OrderStatusHistory:
    row = OrderStatusHistory(
        order_id=order.id, from_status=frm, to_status=to, result=result,
        changed_by_role=role, changed_by_user_id=user.id if user else None, note=note,
    )
    db.add(row)
    return row


def transition(db: Session, order: Order, to: S, role: Role, user: User | None = None,
               note: str | None = None, commit: bool = True) -> Order:
    """Переводит заказ в новый статус или пишет отклонённую попытку и бросает 409/403."""
    frm = order.status
    if to not in TRANSITIONS.get(frm, {}):
        _reject(db, order, frm, to, role, user,
                f"Переход «{STATUS_LABELS[frm]}» → «{STATUS_LABELS[to]}» запрещён", 409)
    if role not in TRANSITIONS[frm][to]:
        _reject(db, order, frm, to, role, user,
                f"Роль {role.value} не может перевести заказ в «{STATUS_LABELS[to]}»", 409)
    if not _owns(order, role, user):
        _reject(db, order, frm, to, role, user, "Это чужой заказ", 403)

    order.status = to
    log(db, order, frm, to, TransitionResult.ok, role, user, note)
    if commit:
        db.commit()
    else:
        db.flush()
    return order


def _reject(db: Session, order: Order, frm: S, to: S, role: Role, user: User | None,
            msg: str, code: int):
    # Откатываем незафиксированные изменения заказа, но журналируем попытку
    db.rollback()
    log(db, order, frm, to, TransitionResult.rejected, role, user, msg)
    db.commit()
    raise TransitionError(code, msg)
