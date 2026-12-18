@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
if not exist env\Scripts\python.exe (
  echo Создаю виртуальное окружение env ...
  python -m venv env || py -m venv env
  env\Scripts\python -m pip install --upgrade pip
  env\Scripts\python -m pip install -r requirements.txt
)
env\Scripts\python run.py
pause
