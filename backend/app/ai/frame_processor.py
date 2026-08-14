"""
frame_processor.py
══════════════════
Converts incoming WebSocket frame payloads (base64 JPEG/PNG strings)
into BGR numpy arrays ready for YOLO and lane detection.

Also houses shared pre/post-processing utilities used by both detectors.
"""

import base64
import logging
from io import BytesIO

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Target resolution fed to YOLO (width, height).
# YOLOv8 internally resizes to 640 anyway – we pre-resize to cut bandwidth.
YOLO_INPUT_SIZE  = (640, 640)
LANE_INPUT_SIZE  = (960, 540)   # wider aspect preserves lane geometry


class FrameProcessor:
    """
    Stateless frame utility class.
    All methods are static / class methods for easy reuse.
    """

    # ── Ingest ─────────────────────────────────────────────────────────────────

    @staticmethod
    def decode_base64(b64_string: str) -> np.ndarray | None:
        """
        Accept:
          • "data:image/jpeg;base64,/9j/..."  (Data URL from canvas.toDataURL)
          • "/9j/..."                           (raw base64)
        Returns BGR numpy array or None on failure.
        """
        try:
            # Strip Data-URL header if present
            if "," in b64_string:
                b64_string = b64_string.split(",", 1)[1]

            raw_bytes = base64.b64decode(b64_string)
            buf = np.frombuffer(raw_bytes, dtype=np.uint8)
            frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)

            if frame is None or frame.size == 0:
                logger.warning("[FrameProcessor] imdecode returned empty frame")
                return None

            return frame

        except Exception as e:
            logger.error(f"[FrameProcessor] decode_base64 error: {e}")
            return None

    # ── Preprocessing ──────────────────────────────────────────────────────────

    @staticmethod
    def for_yolo(frame: np.ndarray) -> np.ndarray:
        """
        Resize frame for YOLO inference.
        YOLOv8 accepts any size, but keeping it small speeds things up.
        """
        return cv2.resize(frame, YOLO_INPUT_SIZE, interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def for_lane(frame: np.ndarray) -> np.ndarray:
        """
        Resize to lane-detection resolution.
        Wider aspect ratio preserves horizontal lane geometry better.
        """
        return cv2.resize(frame, LANE_INPUT_SIZE, interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def enhance_contrast(frame: np.ndarray) -> np.ndarray:
        """CLAHE contrast enhancement on L channel (improves night / shadowed roads)."""
        lab   = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        l     = clahe.apply(l)
        lab   = cv2.merge([l, a, b])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    @staticmethod
    def night_boost(frame: np.ndarray) -> np.ndarray:
        """Gamma correction to brighten dark frames (simulated night driving)."""
        gamma = 1.6
        table = np.array([((i / 255.0) ** (1.0 / gamma)) * 255
                          for i in range(256)], dtype=np.uint8)
        return cv2.LUT(frame, table)

    @staticmethod
    def is_dark_frame(frame: np.ndarray, threshold: float = 60.0) -> bool:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return float(gray.mean()) < threshold

    # ── Encode back for WebSocket ──────────────────────────────────────────────

    @staticmethod
    def encode_debug_frame(frame: np.ndarray, quality: int = 75) -> str:
        """
        Encode an annotated BGR frame to a JPEG Data-URL for sending back
        to the frontend as a debug visualisation stream.
        """
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return ""
        b64 = base64.b64encode(buf.tobytes()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64}"

    # ── Geometry helpers ───────────────────────────────────────────────────────

    @staticmethod
    def scale_bbox_to_original(bbox: dict, proc_w: int, proc_h: int,
                                orig_w: int, orig_h: int) -> dict:
        """
        If YOLO ran on a resized frame, scale pixel coords back to original size.
        Normalised coords (0-1) are resolution-independent and need no scaling.
        """
        sx = orig_w / proc_w
        sy = orig_h / proc_h
        return {
            **bbox,
            "px1": int(bbox["px1"] * sx),
            "py1": int(bbox["py1"] * sy),
            "px2": int(bbox["px2"] * sx),
            "py2": int(bbox["py2"] * sy),
        }

    @staticmethod
    def draw_detections(frame: np.ndarray, detections: list[dict]) -> np.ndarray:
        """
        Draw YOLO bounding boxes onto a copy of `frame` for debug visualisation.
        """
        out = frame.copy()
        h, w = out.shape[:2]

        COLORS = {
            "vehicle":       (0,  120, 255),
            "pedestrian":    (0,  255, 100),
            "traffic_light": (255, 220,  0),
            "obstacle":      (0,   60, 255),
            "sign":          (200, 180,  0),
        }
        THREAT_THICK = {"high": 3, "medium": 2, "low": 1, "none": 1}

        for det in detections:
            bbox  = det["bbox"]
            color = COLORS.get(det["category"], (180, 180, 180))
            thick = THREAT_THICK.get(det["threat_level"], 1)

            x1 = int(bbox["x1"] * w);  y1 = int(bbox["y1"] * h)
            x2 = int(bbox["x2"] * w);  y2 = int(bbox["y2"] * h)

            cv2.rectangle(out, (x1, y1), (x2, y2), color, thick, cv2.LINE_AA)

            label = (f"{det['class_name']} {det['confidence']:.2f} "
                     f"~{det['distance_estimate']:.1f}u [{det['threat_level']}]")
            (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            cv2.rectangle(out, (x1, y1 - lh - 6), (x1 + lw + 4, y1), color, -1)
            cv2.putText(out, label, (x1 + 2, y1 - 3),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)

        return out