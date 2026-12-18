"""Настройки FoodFlow. Всё читается из переменных окружения (см. .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    # По умолчанию — SQLite, чтобы проект запускался без установки PostgreSQL.
    # В docker-compose подставляется postgresql+psycopg://...
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./foodflow.db"))
    # Пусто — Redis не используется, блокировка работает внутри процесса.
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", ""))
    secret_key: str = field(default_factory=lambda: _env("SECRET_KEY", "dev-secret-change-me"))
    token_ttl_hours: int = field(default_factory=lambda: int(_env("TOKEN_TTL_HOURS", "72")))
    # Сид демо-данных при старте, если база пустая
    seed_on_start: bool = field(default_factory=lambda: _env("SEED_ON_START", "1") == "1")
    # Демо-режим: список демо-аккаунтов и кнопка «Сбросить данные»
    demo_mode: bool = field(default_factory=lambda: _env("DEMO_MODE", "1") == "1")
    # Фоновая задача (таймер ресторана, повторное назначение курьера)
    background_jobs: bool = field(default_factory=lambda: _env("BACKGROUND_JOBS", "1") == "1")
    frontend_dir: str = field(
        default_factory=lambda: _env(
            "FRONTEND_DIR",
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "frontend"),
        )
    )


settings = Settings()

# Астана: UTC+5 (единый часовой пояс Казахстана с 2024 г.)
LOCAL_TZ = timezone(timedelta(hours=5), "Asia/Astana")

# --- Бизнес-константы со слайдов ---------------------------------------------
DELIVERY_BASE = 200            # ₸
DELIVERY_PER_KM = 47           # ₸ за км
DELIVERY_ROUND_TO = 10         # округление стоимости доставки
PEAK_FROM_HOUR = 18            # с 18:00
PEAK_TO_HOUR = 21              # до 21:00
PEAK_MULTIPLIER = 1.5
ROAD_FACTOR = 1.3              # расстояние = по прямой × 1,3

COURIER_SEARCH_RADIUS_KM = 5.0
COURIER_MAX_ACTIVE = 2
SCORE_W_DISTANCE = 0.60
SCORE_W_RATING = 0.25
SCORE_W_FREE = 0.15

RESTAURANT_ACCEPT_TIMEOUT_SEC = 120   # таймер 2 минуты
COOKING_TIME_OPTIONS = (15, 25, 35)   # минут
COURIER_MIN_PER_KM = 3                # скорость курьера для ETA
COURIER_PICKUP_MIN = 5                # время на подход/выдачу

COURIER_PAY_BASE = 300                # заработок курьера за заказ
COURIER_PAY_PER_KM = 60
