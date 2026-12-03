#!/usr/bin/env bash
# Linux / macOS: установка и запуск одной командой (./start.sh)
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
pip install --disable-pip-version-check -q -r requirements.txt
python scripts/init_env.py
python manage.py migrate --noinput
python manage.py seed_demo
echo "Сервер: http://127.0.0.1:8000/  (Ctrl+C — остановить)"
python manage.py runserver 127.0.0.1:8000
