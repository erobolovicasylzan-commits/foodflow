"""Блокировка назначения курьера.

С Redis — распределённая блокировка (несколько воркеров/серверов).
Без Redis (локальная разработка, тесты) — обычный threading.Lock.
Под блокировкой двум заказам один курьер не достанется.
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

from ..config import settings

log = logging.getLogger("foodflow.locks")

LOCK_KEY = "foodflow:lock:courier-assign"
_local_lock = threading.Lock()
_redis = None
_redis_checked = False


def _get_redis():
    global _redis, _redis_checked
    if _redis_checked:
        return _redis
    _redis_checked = True
    if not settings.redis_url:
        return None
    try:
        import redis
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        client.ping()
        _redis = client
        log.info("Redis подключён: %s", settings.redis_url)
    except Exception as exc:  # pragma: no cover - зависит от окружения
        log.warning("Redis недоступен (%s), блокировка внутри процесса", exc)
        _redis = None
    return _redis


def lock_backend() -> str:
    return "redis" if _get_redis() is not None else "local"


@contextmanager
def assignment_lock(timeout: float = 10.0, wait: float = 5.0):
    r = _get_redis()
    if r is not None:
        lock = r.lock(LOCK_KEY, timeout=timeout, blocking_timeout=wait)
        if not lock.acquire():
            raise TimeoutError("Не удалось получить блокировку назначения курьера")
        try:
            yield
        finally:
            try:
                lock.release()
            except Exception:  # истёк timeout — блокировку уже сняли
                pass
    else:
        if not _local_lock.acquire(timeout=wait):
            raise TimeoutError("Не удалось получить блокировку назначения курьера")
        try:
            yield
        finally:
            _local_lock.release()
