"""
backend/app/main.py
═══════════════════════════════════════════════════════════════════════════════
FastAPI application entry point.

HTTP endpoints:
  GET  /         — health check
  GET  /status   — model ready status

WebSocket endpoint:
  WS   /ws       — main simulation data channel

WebSocket protocol
──────────────────
Client → Server (every ~67ms when AI mode is active):
  {
    "type":        "frame",
    "frame":       "<base64 JPEG>",
    "scene_state": {
      "car":           { speed, velocity, heading, position, steer, gear },
      "npc_positions": [{ x, z, heading }, ...],
      "traffic_lights":[{ id, state }, ...]
    }
  }

Server → Client:
  {
    "type":  "perception",
    "data":  { objects, lanes, lane_center, brake_urgency, ... },
    "drive_command": { steer, throttle, brake, mode, reason }
  }

The frontend immediately applies drive_command to the EgoCar physics.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.ai              import AIPipeline
from app.ai.model_loader import ModelLoader

logging.basicConfig(
    level  = logging.INFO,
    format = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


# ── Startup: pre-load YOLOv8 model before accepting any connections ───────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("⚙  Pre-loading YOLOv8 model …")
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, ModelLoader.get_instance)
    logger.info("✓  YOLOv8 ready — server accepting connections")
    yield
    logger.info("Server shutting down")


app = FastAPI(title="NeuroDriver AI Backend", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["*"],
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)


# ── HTTP ───────────────────────────────────────────────────────────────────────

@app.get("/")
async def health():
    return {"status": "ok", "service": "NeuroDriver AI Backend v1.0"}


@app.get("/status")
async def status():
    loader = ModelLoader.get_instance()
    return {
        "model_ready": loader.is_ready,
        "model_path":  str(loader.model_path),
    }


# ── WebSocket ──────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    client = ws.client
    logger.info(f"[WS] Client connected: {client}")

    # Each session gets its own pipeline instance (stateful PID integrators)
    pipeline = AIPipeline(debug_vis=False)

    try:
        while True:
            msg      = await ws.receive_json()
            msg_type = msg.get("type")

            # ── Main frame processing path ────────────────────────────────
            if msg_type == "frame":
                frame_b64   = msg.get("frame", "")
                scene_state = msg.get("scene_state")
                debug       = msg.get("debug", False)

                if not frame_b64:
                    await ws.send_json({"type": "error", "message": "empty frame"})
                    continue

                # pipeline.process is async — must be awaited
                result = await pipeline.process(frame_b64, scene_state, debug=debug)

                # Send back full perception data + the autonomous drive command
                await ws.send_json({
                    "type":          "perception",
                    "data":          {k: v for k, v in result.items()
                                      if k != "drive_command"},
                    "drive_command": result.get("drive_command"),
                })

            # ── Keepalive ─────────────────────────────────────────────────
            elif msg_type == "ping":
                await ws.send_json({"type": "pong"})

            # ── Driver reset (manual → autonomous transition) ─────────────
            elif msg_type == "reset":
                pipeline.driver.reset()
                logger.info("[WS] Driver state reset (manual→autonomous transition)")
                await ws.send_json({"type": "reset_ack"})

            else:
                logger.warning(f"[WS] Unknown message type: {msg_type!r}")

    except WebSocketDisconnect:
        logger.info(f"[WS] Client disconnected: {client}")
    except Exception as e:
        logger.error(f"[WS] Unexpected error: {e}", exc_info=True)
        try:
            await ws.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass
