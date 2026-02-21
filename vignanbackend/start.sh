#!/bin/bash
# =============================================================
# Vignan Admissions Backend – Production Start Script
# AWS EC2 Ubuntu – No Docker
# Usage: bash start.sh [--workers N]
# =============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$SCRIPT_DIR/app"
VENV_DIR="$SCRIPT_DIR/venv"

# ── Parse args ────────────────────────────────────────────────
WORKERS=${UVICORN_WORKERS:-4}
PORT=${API_PORT:-8000}

while [[ $# -gt 0 ]]; do
  case $1 in
    --workers) WORKERS="$2"; shift 2 ;;
    --port)    PORT="$2";    shift 2 ;;
    *) echo "[WARN] Unknown arg: $1"; shift ;;
  esac
done

echo ""
echo "┌──────────────────────────────────────────────────────┐"
echo "│  Vignan Admissions Backend  |  Starting (Production)  │"
echo "│  Workers: $WORKERS  |  Port: $PORT                          │"
echo "└──────────────────────────────────────────────────────┘"
echo ""

# ── Check venv ────────────────────────────────────────────────
if [ ! -d "$VENV_DIR" ]; then
    echo "❌ venv not found. Run:"
    echo "   python3.11 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
    exit 1
fi
source "$VENV_DIR/bin/activate"
echo "✅ Virtual environment activated"

# ── Check .env ────────────────────────────────────────────────
if [ ! -f "$SCRIPT_DIR/.env" ]; then
    echo "❌ .env not found. Copy .env.production to .env and fill in real values."
    exit 1
fi
echo "✅ .env found"

# ── Run migrations ────────────────────────────────────────────
echo ""
echo "▶  Running database migrations (safe, idempotent)..."
cd "$APP_DIR"
python migrate_documents.py && echo "✅ Migrations complete" || echo "⚠️  Migration warning (may already be applied)"

# ── Test DB connectivity ──────────────────────────────────────
echo ""
echo "▶  Testing database connectivity..."
python -c "
import asyncio
from database import engine
from sqlalchemy import text

async def check():
    async with engine.begin() as conn:
        await conn.execute(text('SELECT 1'))
    print('✅ Database connection OK')

asyncio.run(check())
" || { echo "❌ Database connection FAILED. Check DATABASE_URL in .env."; exit 1; }

# ── Start Uvicorn ─────────────────────────────────────────────
echo ""
echo "▶  Starting Uvicorn with $WORKERS workers on 0.0.0.0:$PORT..."
echo "   Logs level: warning (set LOG_LEVEL env to override)"
echo ""

exec uvicorn main:app \
    --host 0.0.0.0 \
    --port "$PORT" \
    --workers "$WORKERS" \
    --log-level "${LOG_LEVEL:-warning}" \
    --no-access-log \
    --timeout-keep-alive 75 \
    --limit-concurrency 500 \
    --backlog 512
