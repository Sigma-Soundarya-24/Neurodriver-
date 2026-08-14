#!/usr/bin/env bash
# scripts/start.sh
# One-script setup and launch for NeuroDriver.
# Usage: bash scripts/start.sh

set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "═══════════════════════════════════════════"
echo "  NeuroDriver — Setup & Launch"
echo "═══════════════════════════════════════════"
echo ""

# ── Backend ────────────────────────────────────────────────────────────────────
echo "▶  Installing Python dependencies …"
cd "$ROOT/backend"
pip install -r requirements.txt --quiet

echo "▶  Pre-downloading YOLOv8 model …"
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt'); print('  ✓ yolov8n.pt ready')"

echo "▶  Starting FastAPI backend on :8000 …"
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
BACKEND_PID=$!
echo "  Backend PID: $BACKEND_PID"
sleep 2

# ── Frontend ───────────────────────────────────────────────────────────────────
echo "▶  Installing Node dependencies …"
cd "$ROOT/frontend"
npm install --silent

echo "▶  Starting Vite dev server on :3000 …"
npm run dev &
FRONTEND_PID=$!

echo ""
echo "═══════════════════════════════════════════"
echo "  ✓  Both servers running"
echo "  Frontend : http://localhost:3000"
echo "  Backend  : http://localhost:8000"
echo "  Docs     : http://localhost:8000/docs"
echo "═══════════════════════════════════════════"
echo ""
echo "  Press Ctrl+C to stop both servers"

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit" INT TERM
wait
