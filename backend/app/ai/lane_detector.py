"""
lane_detector.py
════════════════
Full OpenCV lane detection pipeline:

  Raw frame
    │
    ▼
  Grayscale + Gaussian blur
    │
    ▼
  Canny edge detection
    │
    ▼
  Region-of-interest mask  (trapezoid in lower 55% of frame)
    │
    ▼
  Perspective warp → bird's-eye view
    │
    ▼
  Hough probabilistic line transform
    │
    ▼
  Left / right line classification & polyfit
    │
    ▼
  Lane centre + steering offset calculation
    │
    ▼
  Inverse-warp overlay back onto original frame (debug)

Output dict:
{
    "left_line":  {"detected": bool, "points": [[x,y],...], "slope": float, "intercept": float},
    "right_line": {"detected": bool, "points": [[x,y],...], "slope": float, "intercept": float},
    "lane_center":      float,   # normalised 0-1 (0.5 = perfectly centred)
    "lane_width_px":    float,   # pixel width of detected lane
    "steering_offset":  float,   # -1..+1  (negative = steer left)
    "curvature":        float,   # approximate radius (arbitrary units)
    "confidence":       float,   # 0-1 overall detection confidence
    "bird_eye_lines":   list,    # for debug rendering
}
"""

import logging
import numpy as np
import cv2
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# ─────────────────────────── Configuration ────────────────────────────────────

@dataclass
class LaneConfig:
    # Canny — lowered thresholds: the lighter asphalt/bright lane-line contrast
    # makes edges appear at lower gradient magnitudes than a dark night road
    canny_low:  int = 30
    canny_high: int = 100

    # Gaussian blur — smaller kernel: daytime scene has clean, sharp edges
    blur_kernel: int = 3

    # ROI trapezoid as fractions of (height, width)
    roi_top_w_frac:    float = 0.10   # top edge half-width  (narrow)
    roi_bottom_w_frac: float = 0.48   # bottom edge half-width (wide)
    roi_top_y_frac:    float = 0.38   # see further ahead (lighter fog, daytime)
    roi_bottom_y_frac: float = 0.97   # bottom of ROI

    # Bird's-eye warp output size
    warp_w: int = 480
    warp_h: int = 320

    # Hough — lower threshold: bright clean markings produce strong edges
    hough_rho:        int   = 1
    hough_theta:      float = np.pi / 180
    hough_threshold:  int   = 25
    hough_min_len:    int   = 25
    hough_max_gap:    int   = 80

    # Line classification: ignore near-horizontal lines
    min_slope_abs: float = 0.4

    # Smoothing — lower alpha: daytime markings are reliable, respond faster
    temporal_alpha: float = 0.40

    # Debug visualisation colours (BGR)
    color_left:   tuple = (0, 255, 120)
    color_right:  tuple = (0, 120, 255)
    color_centre: tuple = (0, 229, 255)
    color_fill:   tuple = (0, 200, 255)



# ─────────────────────────── Helper dataclasses ───────────────────────────────

@dataclass
class LaneLine:
    detected:  bool  = False
    slope:     float = 0.0
    intercept: float = 0.0
    points:    list  = field(default_factory=list)

    def x_at(self, y: float) -> float:
        """x coordinate for a given y (using slope-intercept form)."""
        if abs(self.slope) < 1e-6:
            return 0.0
        return (y - self.intercept) / self.slope


# ─────────────────────────── Main detector ────────────────────────────────────

class LaneDetector:
    """
    Stateful detector: maintains temporal smoothing across frames.
    Call detect(frame) for each incoming BGR image.
    """

    def __init__(self, config: LaneConfig | None = None):
        self.cfg = config or LaneConfig()

        # Temporal smoothing state
        self._prev_left  = LaneLine()
        self._prev_right = LaneLine()
        self._prev_center = 0.5

        # Perspective transform matrices (computed lazily from first frame size)
        self._M     = None
        self._M_inv = None
        self._last_size = (0, 0)

    # ── Public ─────────────────────────────────────────────────────────────────

    def detect(self, frame: np.ndarray) -> dict:
        """
        Full pipeline. Returns structured lane result dict.
        `frame` must be a BGR numpy array.
        """
        if frame is None or frame.size == 0:
            return self._empty_result()

        h, w = frame.shape[:2]
        self._maybe_recompute_warp(h, w)

        # ── Step 1: edge map ────────────────────────────────────────────────
        edges = self._edge_map(frame)

        # ── Step 2: ROI mask ────────────────────────────────────────────────
        masked = self._apply_roi(edges, h, w)

        # ── Step 3: perspective warp ─────────────────────────────────────────
        warped = cv2.warpPerspective(
            masked, self._M, (self.cfg.warp_w, self.cfg.warp_h)
        )

        # ── Step 4: Hough lines ─────────────────────────────────────────────
        raw_lines = self._hough(warped)

        # ── Step 5: classify left / right ───────────────────────────────────
        left_line, right_line = self._classify_lines(raw_lines, self.cfg.warp_w, self.cfg.warp_h)

        # ── Step 6: temporal smoothing ──────────────────────────────────────
        left_line  = self._smooth(left_line,  self._prev_left)
        right_line = self._smooth(right_line, self._prev_right)
        self._prev_left  = left_line
        self._prev_right = right_line

        # ── Step 7: lane geometry ────────────────────────────────────────────
        geometry = self._compute_geometry(left_line, right_line, self.cfg.warp_w, self.cfg.warp_h)

        # ── Step 8: confidence ───────────────────────────────────────────────
        confidence = self._compute_confidence(left_line, right_line)

        result = {
            "left_line":       self._serialise_line(left_line),
            "right_line":      self._serialise_line(right_line),
            "lane_center":     geometry["center"],
            "lane_width_px":   geometry["width_px"],
            "steering_offset": geometry["steering_offset"],
            "curvature":       geometry["curvature"],
            "confidence":      confidence,
            "bird_eye_lines":  self._extract_bird_eye_lines(left_line, right_line, self.cfg.warp_h),
        }

        logger.debug(
            f"[LaneDetector] center={result['lane_center']:.3f}  "
            f"offset={result['steering_offset']:.3f}  conf={confidence:.2f}"
        )
        return result

    def draw_overlay(self, frame: np.ndarray, result: dict) -> np.ndarray:
        """
        Render lane overlay onto a copy of `frame` for debug visualisation.
        Returns annotated BGR frame.
        """
        if frame is None:
            return frame

        overlay = frame.copy()
        h, w = frame.shape[:2]
        cfg = self.cfg

        def norm_to_px(nx, ny):
            return int(nx * w), int(ny * h)

        # ── Lane fill polygon ────────────────────────────────────────────────
        left  = result["left_line"]
        right = result["right_line"]

        if left["detected"] and right["detected"]:
            pts_l = np.array([(p[0], p[1]) for p in left["points"]],  dtype=np.float32)
            pts_r = np.array([(p[0], p[1]) for p in right["points"]], dtype=np.float32)

            # Scale from warp space → original frame space (approx)
            def warp_to_frame(pts_w):
                n = pts_w.copy()
                n[:, 0] /= self.cfg.warp_w
                n[:, 1] /= self.cfg.warp_h
                return n

            pts_l_n = warp_to_frame(pts_l)
            pts_r_n = warp_to_frame(pts_r)

            poly = np.array([
                *[norm_to_px(p[0], p[1]) for p in pts_l_n],
                *[norm_to_px(p[0], p[1]) for p in reversed(pts_r_n)],
            ], dtype=np.int32)

            fill = overlay.copy()
            cv2.fillPoly(fill, [poly], (*cfg.color_fill[::-1][:3], 80))
            cv2.addWeighted(fill, 0.25, overlay, 0.75, 0, overlay)

        # ── Left / right lane lines ──────────────────────────────────────────
        for line_data, color in [(left, cfg.color_left), (right, cfg.color_right)]:
            if not line_data["detected"]:
                continue
            pts = line_data["points"]
            if len(pts) < 2:
                continue
            for i in range(len(pts) - 1):
                p1 = (int(pts[i][0]   * w / self.cfg.warp_w),
                      int(pts[i][1]   * h / self.cfg.warp_h))
                p2 = (int(pts[i+1][0] * w / self.cfg.warp_w),
                      int(pts[i+1][1] * h / self.cfg.warp_h))
                cv2.line(overlay, p1, p2, color, 3, cv2.LINE_AA)

        # ── Centre line ──────────────────────────────────────────────────────
        cx_norm = result["lane_center"]
        cx_px = int(cx_norm * w)
        cv2.line(overlay, (cx_px, int(h * 0.97)), (cx_px, int(h * 0.45)),
                 cfg.color_centre, 2, cv2.LINE_AA)

        # ── Frame centre reference ────────────────────────────────────────────
        cv2.line(overlay, (w // 2, int(h * 0.97)), (w // 2, int(h * 0.45)),
                 (255, 255, 255), 1, cv2.LINE_AA)

        # ── HUD text ─────────────────────────────────────────────────────────
        offset = result["steering_offset"]
        conf   = result["confidence"]
        cv2.putText(overlay, f"Lane center: {cx_norm:.3f}", (12, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, cfg.color_centre, 1, cv2.LINE_AA)
        cv2.putText(overlay, f"Offset: {offset:+.3f}", (12, 52),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 200), 1, cv2.LINE_AA)
        cv2.putText(overlay, f"Conf: {conf:.2f}", (12, 76),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (180, 180, 180), 1, cv2.LINE_AA)

        return overlay

    # ── Pipeline steps ─────────────────────────────────────────────────────────

    def _edge_map(self, frame: np.ndarray) -> np.ndarray:
        gray  = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blur  = cv2.GaussianBlur(gray, (self.cfg.blur_kernel, self.cfg.blur_kernel), 0)

        # Adaptive threshold complement to Canny helps with dark roads
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        eq    = clahe.apply(blur)

        edges = cv2.Canny(eq, self.cfg.canny_low, self.cfg.canny_high)
        return edges

    def _apply_roi(self, edges: np.ndarray, h: int, w: int) -> np.ndarray:
        cfg = self.cfg
        top_y    = int(h * cfg.roi_top_y_frac)
        bot_y    = int(h * cfg.roi_bottom_y_frac)
        top_half = int(w * cfg.roi_top_w_frac)
        bot_half = int(w * cfg.roi_bottom_w_frac)
        cx = w // 2

        roi_pts = np.array([[
            (cx - top_half, top_y),
            (cx + top_half, top_y),
            (cx + bot_half, bot_y),
            (cx - bot_half, bot_y),
        ]], dtype=np.int32)

        mask = np.zeros_like(edges)
        cv2.fillPoly(mask, roi_pts, 255)
        return cv2.bitwise_and(edges, mask)

    def _maybe_recompute_warp(self, h: int, w: int):
        if (h, w) == self._last_size and self._M is not None:
            return

        self._last_size = (h, w)
        cfg = self.cfg

        top_y    = int(h * cfg.roi_top_y_frac)
        bot_y    = int(h * cfg.roi_bottom_y_frac)
        top_half = int(w * cfg.roi_top_w_frac)
        bot_half = int(w * cfg.roi_bottom_w_frac)
        cx = w // 2

        src = np.float32([
            [cx - top_half, top_y],
            [cx + top_half, top_y],
            [cx + bot_half, bot_y],
            [cx - bot_half, bot_y],
        ])
        dst = np.float32([
            [0,           0],
            [cfg.warp_w,  0],
            [cfg.warp_w,  cfg.warp_h],
            [0,           cfg.warp_h],
        ])

        self._M     = cv2.getPerspectiveTransform(src, dst)
        self._M_inv = cv2.getPerspectiveTransform(dst, src)

    def _hough(self, warped: np.ndarray) -> list:
        lines = cv2.HoughLinesP(
            warped,
            rho=self.cfg.hough_rho,
            theta=self.cfg.hough_theta,
            threshold=self.cfg.hough_threshold,
            minLineLength=self.cfg.hough_min_len,
            maxLineGap=self.cfg.hough_max_gap,
        )
        return lines if lines is not None else []

    def _classify_lines(
        self, raw_lines: list, w: int, h: int
    ) -> tuple[LaneLine, LaneLine]:
        """
        Split Hough segments into left / right groups by slope sign,
        then fit a single line through each group.
        """
        left_pts  = []
        right_pts = []
        cx = w / 2

        for seg in raw_lines:
            x1, y1, x2, y2 = seg[0]
            if x2 == x1:
                continue
            slope = (y2 - y1) / (x2 - x1)
            if abs(slope) < self.cfg.min_slope_abs:
                continue

            # Left lines: negative slope AND mostly on left half
            # Right lines: positive slope AND mostly on right half
            mid_x = (x1 + x2) / 2
            if slope < 0 and mid_x < cx * 1.2:
                left_pts.extend([(x1, y1), (x2, y2)])
            elif slope > 0 and mid_x > cx * 0.8:
                right_pts.extend([(x1, y1), (x2, y2)])

        left  = self._fit_line(left_pts,  h, side="left")
        right = self._fit_line(right_pts, h, side="right")
        return left, right

    def _fit_line(self, pts: list, h: int, side: str) -> LaneLine:
        """Fit a 1st-degree polynomial through collected edge points."""
        if len(pts) < 4:
            return LaneLine(detected=False)

        xs = np.array([p[0] for p in pts])
        ys = np.array([p[1] for p in pts])

        try:
            coeffs = np.polyfit(ys, xs, 1)   # x = slope*y + intercept
        except np.linalg.LinAlgError:
            return LaneLine(detected=False)

        slope, intercept = coeffs

        # Generate points along the line from bottom to top of ROI
        y_bottom = int(h * 0.97)
        y_top    = int(h * 0.42)
        steps    = 6
        ys_eval  = np.linspace(y_bottom, y_top, steps)
        xs_eval  = slope * ys_eval + intercept
        line_pts = [[float(x), float(y)] for x, y in zip(xs_eval, ys_eval)]

        return LaneLine(
            detected=True,
            slope=float(slope),
            intercept=float(intercept),
            points=line_pts,
        )

    def _smooth(self, current: LaneLine, previous: LaneLine) -> LaneLine:
        """EMA temporal smoothing between frames."""
        alpha = self.cfg.temporal_alpha
        if not previous.detected:
            return current
        if not current.detected:
            # Keep previous with decaying confidence
            return previous

        s = alpha * previous.slope     + (1 - alpha) * current.slope
        i = alpha * previous.intercept + (1 - alpha) * current.intercept

        return LaneLine(
            detected=True,
            slope=s,
            intercept=i,
            points=current.points,   # use fresh points for drawing
        )

    def _compute_geometry(
        self, left: LaneLine, right: LaneLine, w: int, h: int
    ) -> dict:
        ref_y = h * 0.90   # evaluate lanes near car

        left_x  = left.x_at(ref_y)  if left.detected  else 0.0
        right_x = right.x_at(ref_y) if right.detected else float(w)

        if left.detected and right.detected:
            lane_cx   = (left_x + right_x) / 2
            width_px  = right_x - left_x
        elif left.detected:
            # Assume standard lane width of ~200px in warp space
            lane_cx  = left_x + 100
            width_px = 200.0
        elif right.detected:
            lane_cx  = right_x - 100
            width_px = 200.0
        else:
            lane_cx  = w / 2
            width_px = 0.0

        # Normalise to 0-1
        lane_center_norm = lane_cx / w
        # Steering offset: negative = car is right of centre → steer left
        steering_offset  = (lane_center_norm - 0.5) * 2.0   # -1..+1

        # Very rough curvature from slope difference
        curvature = 0.0
        if left.detected and right.detected:
            curvature = abs(left.slope - right.slope)

        return {
            "center":          round(float(lane_center_norm), 4),
            "width_px":        round(float(width_px), 1),
            "steering_offset": round(float(steering_offset), 4),
            "curvature":       round(float(curvature), 4),
        }

    def _compute_confidence(self, left: LaneLine, right: LaneLine) -> float:
        score = 0.0
        if left.detected:
            score += 0.5
            if len(left.points) >= 4:
                score += 0.1
        if right.detected:
            score += 0.5
            if len(right.points) >= 4:
                score += 0.1
        # Penalty for wild slopes
        if left.detected and abs(left.slope) > 3.0:
            score -= 0.15
        if right.detected and abs(right.slope) > 3.0:
            score -= 0.15
        return round(min(max(score, 0.0), 1.0), 3)

    # ── Serialisation ──────────────────────────────────────────────────────────

    @staticmethod
    def _serialise_line(line: LaneLine) -> dict:
        return {
            "detected":  line.detected,
            "slope":     round(line.slope, 4),
            "intercept": round(line.intercept, 4),
            "points":    [[round(p[0], 2), round(p[1], 2)] for p in line.points],
        }

    @staticmethod
    def _extract_bird_eye_lines(left: LaneLine, right: LaneLine, warp_h: int) -> list:
        """Return pairs of endpoints for bird-eye debug view."""
        out = []
        for line, side in [(left, "left"), (right, "right")]:
            if line.detected and len(line.points) >= 2:
                out.append({
                    "side":  side,
                    "start": line.points[0],
                    "end":   line.points[-1],
                })
        return out

    @staticmethod
    def _empty_result() -> dict:
        return {
            "left_line":       {"detected": False, "slope": 0, "intercept": 0, "points": []},
            "right_line":      {"detected": False, "slope": 0, "intercept": 0, "points": []},
            "lane_center":     0.5,
            "lane_width_px":   0.0,
            "steering_offset": 0.0,
            "curvature":       0.0,
            "confidence":      0.0,
            "bird_eye_lines":  [],
        }