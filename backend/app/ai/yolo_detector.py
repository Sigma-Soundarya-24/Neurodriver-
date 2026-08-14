"""
yolo_detector.py
════════════════
Wraps raw YOLOv8 output into clean, structured detection dictionaries
ready for the autonomous controller.

Each detection dict:
{
    "id":         int,          # sequential within this frame
    "class_id":   int,          # COCO class index
    "class_name": str,          # e.g. "car"
    "category":   str,          # semantic: "vehicle" | "pedestrian" | ...
    "confidence": float,        # 0–1
    "bbox": {
        "x1": float, "y1": float,   # top-left  (pixels, normalised 0-1)
        "x2": float, "y2": float,   # bot-right (pixels, normalised 0-1)
        "cx": float, "cy": float,   # centre
        "w":  float, "h":  float,   # width / height (normalised)
    },
    "distance_estimate": float, # rough forward distance in "units"
    "threat_level": str,        # "none" | "low" | "medium" | "high"
}
"""

import logging
from typing import Any
import numpy as np

from .model_loader import (
    ModelLoader, DRIVING_CLASSES, CATEGORY_MAP, CONF_THRESHOLDS
)

logger = logging.getLogger(__name__)


# ── Threat scoring ─────────────────────────────────────────────────────────────

def _threat_level(category: str, bbox: dict, frame_h: int) -> str:
    """
    Heuristic threat score based on object size and vertical position.
    Large / low objects are closer → higher threat.
    """
    area  = bbox["w"] * bbox["h"]          # normalised area (0-1)
    cy    = bbox["cy"]                      # 0 = top, 1 = bottom

    # Objects near the bottom-centre of frame are directly ahead
    lateral_offset = abs(bbox["cx"] - 0.5)

    if category == "pedestrian":
        if area > 0.06 or (cy > 0.65 and lateral_offset < 0.25):
            return "high"
        if area > 0.02:
            return "medium"
        return "low"

    if category == "vehicle":
        if area > 0.12 or (cy > 0.55 and lateral_offset < 0.20):
            return "high"
        if area > 0.04:
            return "medium"
        return "low"

    if category == "traffic_light":
        return "low"          # handled separately by traffic-light module

    if category in ("obstacle", "sign"):
        if area > 0.04 and lateral_offset < 0.25:
            return "medium"
        return "low"

    return "none"


def _estimate_distance(bbox: dict, category: str) -> float:
    """
    Rough inverse-size distance estimate (arbitrary units, ~metres).
    Real system would use stereo/LiDAR; here it's useful for priority ranking.

    Assumes known approximate real-world heights:
      vehicle     ≈ 1.5 m  → apparent height on sensor
      pedestrian  ≈ 1.7 m
      traffic_light ≈ 0.5 m (visible portion)
    """
    REAL_HEIGHT = {
        "vehicle":       1.5,
        "pedestrian":    1.7,
        "traffic_light": 0.5,
        "obstacle":      0.8,
        "sign":          0.6,
    }
    focal_length_normalised = 0.9   # empirical constant for our 65° FOV camera
    real_h = REAL_HEIGHT.get(category, 1.0)
    apparent_h = max(bbox["h"], 1e-4)
    distance = (real_h * focal_length_normalised) / apparent_h
    return round(float(distance), 2)


# ── Main detector class ────────────────────────────────────────────────────────

class YOLODetector:
    """
    Stateless detector: each call to detect() is independent.
    Maintains a rolling frame counter for detection IDs.
    """

    def __init__(self, model_loader: ModelLoader | None = None):
        self.loader = model_loader or ModelLoader.get_instance()
        self._frame_count = 0

    # ── Public ─────────────────────────────────────────────────────────────────

    def detect(
        self,
        frame: np.ndarray,                  # BGR, any reasonable resolution
        min_conf: float = 0.25,
        iou_thresh: float = 0.45,
    ) -> list[dict]:
        """
        Run YOLO on `frame`, filter to driving-relevant classes,
        apply per-category confidence thresholds, and return structured dicts.
        """
        if frame is None or frame.size == 0:
            return []

        self._frame_count += 1
        h, w = frame.shape[:2]

        try:
            result = self.loader.predict(frame, conf=min_conf, iou=iou_thresh)
        except Exception as e:
            logger.error(f"[YOLODetector] Inference error: {e}")
            return []

        detections = []
        boxes = result.boxes

        if boxes is None or len(boxes) == 0:
            return []

        for det_id, (box, cls_tensor, conf_tensor) in enumerate(
            zip(boxes.xyxyn, boxes.cls, boxes.conf)
        ):
            class_id = int(cls_tensor.item())
            confidence = float(conf_tensor.item())

            # Only keep driving-relevant classes
            if class_id not in DRIVING_CLASSES:
                continue

            class_name = DRIVING_CLASSES[class_id]
            category   = CATEGORY_MAP.get(class_name, "obstacle")

            # Per-category confidence gate
            if confidence < CONF_THRESHOLDS.get(category, 0.40):
                continue

            # Normalised bbox (0-1 relative to frame)
            x1, y1, x2, y2 = (
                float(box[0]), float(box[1]),
                float(box[2]), float(box[3])
            )
            bw   = x2 - x1
            bh   = y2 - y1
            cx   = x1 + bw / 2
            cy   = y1 + bh / 2

            bbox = {
                "x1": round(x1, 4), "y1": round(y1, 4),
                "x2": round(x2, 4), "y2": round(y2, 4),
                "cx": round(cx, 4), "cy": round(cy, 4),
                "w":  round(bw, 4), "h":  round(bh, 4),
                # Pixel coords for drawing overlays
                "px1": int(x1 * w), "py1": int(y1 * h),
                "px2": int(x2 * w), "py2": int(y2 * h),
            }

            distance = _estimate_distance(bbox, category)
            threat   = _threat_level(category, bbox, h)

            detections.append({
                "id":                det_id,
                "frame_id":          self._frame_count,
                "class_id":          class_id,
                "class_name":        class_name,
                "category":          category,
                "confidence":        round(confidence, 3),
                "bbox":              bbox,
                "distance_estimate": distance,
                "threat_level":      threat,
            })

        # Sort: highest threat first, then by distance
        _threat_order = {"high": 0, "medium": 1, "low": 2, "none": 3}
        detections.sort(key=lambda d: (
            _threat_order[d["threat_level"]],
            d["distance_estimate"]
        ))

        logger.debug(f"[YOLODetector] Frame {self._frame_count}: {len(detections)} detections")
        return detections

    def get_highest_threat(self, detections: list[dict]) -> dict | None:
        """Return the single most dangerous detected object, or None."""
        return detections[0] if detections else None

    def filter_by_category(self, detections: list[dict], category: str) -> list[dict]:
        return [d for d in detections if d["category"] == category]

    def nearest_in_path(
        self,
        detections: list[dict],
        lane_cx: float = 0.5,
        corridor_w: float = 0.30,
    ) -> dict | None:
        """
        Return the closest object whose centre falls within a lateral corridor
        centred on `lane_cx` (normalised 0-1).  Used for forward obstacle check.
        """
        in_path = [
            d for d in detections
            if abs(d["bbox"]["cx"] - lane_cx) < corridor_w / 2
            and d["category"] in ("vehicle", "pedestrian", "obstacle")
        ]
        return in_path[0] if in_path else None   # already sorted by distance