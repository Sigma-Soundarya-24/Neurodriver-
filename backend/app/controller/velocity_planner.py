"""
velocity_planner.py
═══════════════════════════════════════════════════════════════════════════════
Speed profile planning — decides what target speed the car should be
travelling at right now given all environmental context.

Speed hierarchy (highest priority wins)
────────────────────────────────────────
  1. EMERGENCY STOP   — obstacle < 4 u  or  RED light very close
  2. HARD BRAKE       — RED light  or  high-threat obstacle
  3. SOFT BRAKE       — YELLOW light  or  medium-threat obstacle
  4. CRAWL            — pedestrian nearby  or  corridor = "danger"
  5. CAUTION          — corridor = "caution"  or  curvature high
  6. NORMAL           — free road, lane-centre, cruise

The output is a target_speed_kmh fed into the speed PID controller.
A separate `brake_command` is output for sudden stops (bypasses PID).
"""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum, auto


class DrivingMode(Enum):
    EMERGENCY_STOP  = auto()
    HARD_BRAKE      = auto()
    SOFT_BRAKE      = auto()
    CRAWL           = auto()
    CAUTION         = auto()
    NORMAL          = auto()


# ── Speed presets (km/h) ───────────────────────────────────────────────────────
SPEED_PROFILE = {
    DrivingMode.EMERGENCY_STOP: 0.0,
    DrivingMode.HARD_BRAKE:     0.0,
    DrivingMode.SOFT_BRAKE:     8.0,
    DrivingMode.CRAWL:          14.0,
    DrivingMode.CAUTION:        22.0,
    DrivingMode.NORMAL:         40.0,
}

# Brake command output for each mode (0-1)
BRAKE_PROFILE = {
    DrivingMode.EMERGENCY_STOP: 1.0,
    DrivingMode.HARD_BRAKE:     0.90,
    DrivingMode.SOFT_BRAKE:     0.55,
    DrivingMode.CRAWL:          0.20,
    DrivingMode.CAUTION:        0.05,
    DrivingMode.NORMAL:         0.0,
}

THROTTLE_PROFILE = {
    DrivingMode.EMERGENCY_STOP: 0.0,
    DrivingMode.HARD_BRAKE:     0.0,
    DrivingMode.SOFT_BRAKE:     0.0,
    DrivingMode.CRAWL:          0.25,
    DrivingMode.CAUTION:        0.45,
    DrivingMode.NORMAL:         0.75,
}


@dataclass
class VelocityPlan:
    mode:              DrivingMode
    target_speed_kmh:  float
    throttle:          float
    brake:             float
    reason:            str


class VelocityPlanner:
    """
    Rule-based velocity planner.  No ML — pure decision logic.

    All thresholds are tunable via constructor keyword args.
    """

    def __init__(
        self,
        cruise_speed_kmh:    float = 40.0,
        caution_speed_kmh:   float = 22.0,
        crawl_speed_kmh:     float = 14.0,
        emergency_dist:      float = 4.0,    # units
        hard_brake_dist:     float = 8.0,
        soft_brake_dist:     float = 16.0,
        ped_caution_dist:    float = 20.0,
        high_curvature_thr:  float = 0.08,   # normalised curvature
    ):
        self.cruise_spd      = cruise_speed_kmh
        self.caution_spd     = caution_speed_kmh
        self.crawl_spd       = crawl_speed_kmh
        self.emerg_dist      = emergency_dist
        self.hard_dist       = hard_brake_dist
        self.soft_dist       = soft_brake_dist
        self.ped_dist        = ped_caution_dist
        self.curve_thr       = high_curvature_thr

        # Update speed presets with constructor values
        SPEED_PROFILE[DrivingMode.NORMAL]   = cruise_speed_kmh
        SPEED_PROFILE[DrivingMode.CAUTION]  = caution_speed_kmh
        SPEED_PROFILE[DrivingMode.CRAWL]    = crawl_speed_kmh

    # ── Public API ───────────────────────────────────────────────────────────

    def plan(
        self,
        current_speed_kmh:   float,
        traffic_light:       str | None,    # "RED"|"YELLOW"|"GREEN"|None
        corridor_status:     str,           # "clear"|"caution"|"danger"|"blocked"
        nearest_obstacle:    dict | None,   # detection dict from YOLO
        pedestrians_nearby:  bool,
        lane_curvature:      float,
        brake_urgency:       float,         # 0-1 from pipeline fuse()
    ) -> VelocityPlan:
        """
        Evaluate all conditions top-down (highest priority first) and
        return the appropriate VelocityPlan.
        """
        nearest_dist = (
            nearest_obstacle["distance_estimate"]
            if nearest_obstacle else 999.0
        )

        # ── Priority 1: Emergency stop ────────────────────────────────────
        if nearest_dist < self.emerg_dist or brake_urgency >= 0.90:
            return self._plan(DrivingMode.EMERGENCY_STOP,
                              "Emergency: obstacle < 4u or brake_urgency≥0.9")

        # ── Priority 2: Hard brake ─────────────────────────────────────────
        if traffic_light == "RED" or brake_urgency >= 0.65:
            return self._plan(DrivingMode.HARD_BRAKE,
                              f"Hard brake: light={traffic_light}, urgency={brake_urgency:.2f}")

        # ── Priority 3: Soft brake ─────────────────────────────────────────
        # YELLOW: do not brake — car passes through yellow lights
        if (
            nearest_dist < self.soft_dist and
            nearest_obstacle and nearest_obstacle["threat_level"] in ("high", "medium")
        ):
            return self._plan(DrivingMode.SOFT_BRAKE,
                              f"Soft brake: close obstacle at {nearest_dist:.1f}u")

        # ── Priority 4: Crawl ──────────────────────────────────────────────
        if pedestrians_nearby or corridor_status == "danger":
            return self._plan(DrivingMode.CRAWL,
                              f"Crawl: pedestrian={pedestrians_nearby}, corridor={corridor_status}")

        # ── Priority 5: Caution ────────────────────────────────────────────
        if (corridor_status == "caution" or
                lane_curvature > self.curve_thr or
                brake_urgency > 0.15):
            return self._plan(DrivingMode.CAUTION,
                              f"Caution: curvature={lane_curvature:.3f}, corridor={corridor_status}")

        # ── Priority 6: Normal cruise ──────────────────────────────────────
        return self._plan(DrivingMode.NORMAL, "Normal cruise")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _plan(mode: DrivingMode, reason: str) -> VelocityPlan:
        return VelocityPlan(
            mode             = mode,
            target_speed_kmh = SPEED_PROFILE[mode],
            throttle         = THROTTLE_PROFILE[mode],
            brake            = BRAKE_PROFILE[mode],
            reason           = reason,
        )