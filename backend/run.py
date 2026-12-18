"""Точка запуска для Visual Studio (F5) и для запуска двойным кликом.

Поднимает сервер FoodFlow на http://localhost:8000 и открывает браузер.
"""
import os
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

try:
    import fastapi  # noqa: F401
    import sqlalchemy  # noqa: F401
    import uvicorn
except ImportError as exc:
    print("Не установлены зависимости:", exc)
    print("В Visual Studio: Обозреватель решений → Окружения Python → правый клик →")
    print("«Установить из requirements.txt». Или в терминале: pip install -r requirements.txt")
    input("Нажмите Enter, чтобы закрыть…")
    sys.exit(1)

if __name__ == "__main__":
    url = f"http://localhost:{PORT}"
    print(f"FoodFlow: {url}   ·   Swagger: {url}/docs   ·   остановка: Ctrl+C")
    if os.getenv("NO_BROWSER") != "1":
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info")
