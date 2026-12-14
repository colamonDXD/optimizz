#!/usr/bin/env sh
# OpTune launcher for macOS / Linux. First run creates a virtual environment.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
[ -f .env ] || { cp .env.example .env; echo "Created .env. Paste your AGNES_API_KEY into it for live mode."; }
echo "Open http://localhost:8000"
exec .venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
