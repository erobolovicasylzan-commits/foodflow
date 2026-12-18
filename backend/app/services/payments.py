"""Тестовый платёжный шлюз — заглушка без списания денег.

Чтобы подключить настоящий эквайринг, достаточно заменить класс TestGateway
на клиент банка с тем же методом charge().

Тестовые карты:
  4242 4242 4242 4242 — успешно
  4000 0000 0000 0002 — отказ банка
  любая другая корректная (по Луну) карта — успешно
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass
class ChargeResult:
    ok: bool
    ref: str | None
    last4: str | None
    error: str | None = None


def luhn_ok(number: str) -> bool:
    digits = [int(c) for c in number]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


class TestGateway:
    name = "test-gateway"

    def charge(self, amount: int, card_number: str) -> ChargeResult:
        num = "".join(c for c in (card_number or "") if c.isdigit())
        if len(num) < 13 or len(num) > 19 or not luhn_ok(num):
            return ChargeResult(False, None, num[-4:] or None, "Неверный номер карты")
        if amount <= 0:
            return ChargeResult(False, None, num[-4:], "Неверная сумма")
        if num.endswith("0002"):
            return ChargeResult(False, None, num[-4:], "Банк отклонил платёж (тестовая карта)")
        return ChargeResult(True, f"tst_{uuid.uuid4().hex[:16]}", num[-4:])

    def refund(self, ref: str, amount: int) -> bool:
        return True


gateway = TestGateway()
