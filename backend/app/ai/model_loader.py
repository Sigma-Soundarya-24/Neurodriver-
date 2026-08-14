"""
model_loader.py
═══════════════
Singleton loader for YOLOv8 model.
Downloads weights on first run, keeps model in memory across requests.
Thread-safe via a module-level lock.
"""

import threading
import logging
import numpy as np
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────────

# YOLOv8 COCO class IDs we care about in driving scenarios
DRIVING_CLASSES = {
    0:  "person",
    1:  "bicycle",
    2:  "car",
    3:  "motorcycle",
    5:  "bus",
    7:  "truck",
    9:  "traffic light",
    10: "fire hydrant",
    11: "stop sign",
    12: "parking meter",
}

# Map class name → semantic category for the controller
CATEGORY_MAP = {
    "person":        "pedestrian",
    "bicycle":       "vehicle",
    "car":           "vehicle",
    "motorcycle":    "vehicle",
    "bus":           "vehicle",
    "truck":         "vehicle",
    "traffic light": "traffic_light",
    "stop sign":     "sign",
    "fire hydrant":  "obstacle",
    "parking meter": "obstacle",
}

# Confidence thresholds per category (higher = fewer false positives)
CONF_THRESHOLDS = {
    "pedestrian":    0.40,
    "vehicle":       0.45,
    "traffic_light": 0.35,
    "sign":          0.40,
    "obstacle":      0.35,
}

DEFAULT_MODEL_PATH = Path(__file__).parent.parent.parent / "models" / "yolov8n.pt"


class ModelLoader:
    """
    Thread-safe singleton that owns the YOLOv8 model instance.
    Call ModelLoader.get_instance() everywhere – model is loaded exactly once.
    """

    _instance = None
    _lock = threading.Lock()

    def __init__(self, model_path: str | Path = DEFAULT_MODEL_PATH):
        self.model_path = Path(model_path)
        self.model = None
        self.is_ready = False
        self._load()

    # ── Public API ─────────────────────────────────────────────────────────────

    @classmethod
    def get_instance(cls, model_path: str | Path = DEFAULT_MODEL_PATH) -> "ModelLoader":
        """Return the singleton, creating it on first call."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:           # double-checked locking
                    cls._instance = cls(model_path)
        return cls._instance

    def predict(self, frame: np.ndarray, conf: float = 0.25, iou: float = 0.45):
        """
        Run inference on a single BGR frame.
        Returns raw ultralytics Results object.
        """
        if not self.is_ready:
            raise RuntimeError("Model is not loaded yet.")
        return self.model(
            frame,
            conf=conf,
            iou=iou,
            verbose=False,
            stream=False,
        )[0]

    # ── Private ────────────────────────────────────────────────────────────────

    def _load(self):
        try:
            from ultralytics import YOLO          # lazy import – only needed here
            logger.info(f"[ModelLoader] Loading YOLOv8 from: {self.model_path}")

            # ultralytics will auto-download yolov8n.pt if path doesn't exist yet
            self.model = YOLO(str(self.model_path))
            self._warmup()
            self.is_ready = True
            logger.info("[ModelLoader] ✓ Model ready")

        except ImportError:
            logger.error("[ModelLoader] ultralytics not installed – run: pip install ultralytics")
            raise
        except Exception as e:
            logger.error(f"[ModelLoader] Failed to load model: {e}")
            raise

    def _warmup(self, size: tuple = (640, 640)):
        """Single forward pass on a black frame to pre-compile CUDA kernels."""
        dummy = np.zeros((*size, 3), dtype=np.uint8)
        self.model(dummy, verbose=False)
        logger.info("[ModelLoader] Warm-up pass complete")