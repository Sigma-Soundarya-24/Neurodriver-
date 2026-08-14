"""
steering_controller.py — Stanley Method Lane Keeping
=====================================================
Replaces PID-on-position with the Stanley controller used in real autonomous cars.

Why Stanley instead of PID:
  PID on lane_center (position signal) → oscillation because:
  - Car physically moves to correct position but overshoots
  - Integral winds up during acquisition phase
  - No heading awareness: corrects position but not angle

Stanley controller:
  steer = heading_error + atan(k * cross_track_error / speed)
  - heading_error: how much car heading differs from road direction
  - cross_track_error: lateral distance from lane centre
  - Converges smoothly because it corrects HEADING (cause) not just position (effect)

Sign convention (EgoCar.js bicycle model):
  heading -= angularVel * sign(steerAngle) * dt
  → POSITIVE steerAngle = car turns LEFT (heading decreases)
  → NEGATIVE steerAngle = car turns RIGHT (heading increases)
  → To move RIGHT: send NEGATIVE steer
  This is opposite to intuition — verified by simulation.
"""
from __future__ import annotations
import math
from .pid_controller import _clamp

BLOCK_SIZE   = 120.0
LANE_OFFSET  = 3.2      # ROAD_WIDTH * 0.2, matches NPCVehicle.js
STANLEY_K    = 1.8      # raised: stronger lateral pull back to lane centre
MIN_SPEED_MS = 2.0
MAX_STEER    = 1.0
MAX_RATE     = 1.5

# Helper: find nearest road-centre coordinate.
# Roads in RoadNetwork.js sit at (c - CITY_GRID/2) * BLOCK_SIZE
# = (c - 2.5)*120 = ±60, ±180, ±300  ← NOT multiples of 120!
# Correct formula maps any coord to the nearest of those values.
def _nearest_road(coord: float, block: float = BLOCK_SIZE) -> float:
    return round(coord / block + 0.5) * block - block / 2


class SteeringController:
    """
    Stanley lateral controller + obstacle avoidance blend.
    One instance per session (stateless between calls, just rate limiter state).
    """

    def __init__(self, lane_pid_gains=None, max_steer=1.0,
                 max_steer_rate=1.5, obstacle_weight=0.35, speed_damping=0.003):
        # lane_pid_gains ignored — kept for API compatibility
        self.max_steer      = max_steer
        self.max_steer_rate = max_steer_rate
        self.obs_weight     = obstacle_weight
        self.speed_damping  = speed_damping
        self._prev_steer    = 0.0

    def compute(self, lane_center, obstacle_bias, speed_kmh,
                lane_confidence=1.0, dt=0.033,
                car_x=None, car_z=None, car_heading=None,
                cv_lane_center=None, target_heading=None, turning=False):
        """
        Compute steering command.

        Preferred: pass car_x, car_z, car_heading for full Stanley computation.
        Fallback: use lane_center (0-1) as a simple proportional signal.
        """
        speed_ms = max(speed_kmh / 3.6, MIN_SPEED_MS)

        if car_x is not None and car_z is not None and car_heading is not None:
            stanley_steer = self._stanley(
                car_x, car_z, car_heading, speed_ms,
                target_heading=target_heading, turning=turning)
        else:
            # Fallback: derive a weak correction from lane_center
            # lane_center=0.5 → no steer; <0.5 → steer right (negative); >0.5 → left (positive)
            cte_approx    = (lane_center - 0.5) * LANE_OFFSET * 2.0
            heading_approx = 0.0
            cte_corr      = math.atan2(STANLEY_K * cte_approx, speed_ms)
            stanley_steer = heading_approx + cte_corr

        # ── CV lane center blend ─────────────────────────────────────────────
        # When OpenCV detects visible lane markings with sufficient confidence,
        # blend a CV-derived CTE correction into the Stanley output.
        # Stanley still dominates the heading-error component; CV tightens the
        # lateral offset component.
        CV_CONF_MIN  = 0.40   # minimum CV confidence to apply any blend
        CV_MAX_BLEND = 0.75   # cap: Stanley heading always contributes ≥25%

        cv_center = cv_lane_center if cv_lane_center is not None else lane_center
        if lane_confidence >= CV_CONF_MIN and cv_lane_center is not None:
            cte_cv    = (cv_center - 0.5) * LANE_OFFSET * 2.0
            cv_steer  = math.atan2(STANLEY_K * cte_cv, speed_ms)
            blend_w   = min(lane_confidence, CV_MAX_BLEND)
            stanley_steer = (1.0 - blend_w) * stanley_steer + blend_w * cv_steer

        # Blend with obstacle avoidance
        apf_mag        = abs(obstacle_bias)
        # Scale blend strictly by APF magnitude so high APF can completely override Stanley
        blend          = _clamp(apf_mag / 0.5, 0.0, 1.0)
        # We multiply APF by obs_weight when blending, but let the ratio reach 1.0
        blended        = (1.0 - blend) * stanley_steer + blend * (-obstacle_bias * self.obs_weight * 3.0)
        # Note: obstacle_bias sign also needs flip to match EgoCar convention

        # Speed-dependent damping
        speed_scale = 1.0 / (1.0 + speed_kmh * self.speed_damping)
        scaled      = blended * speed_scale

        # Rate limiter
        max_delta   = self.max_steer_rate * dt
        final_steer = _clamp(
            self._prev_steer + _clamp(scaled - self._prev_steer, -max_delta, max_delta),
            -self.max_steer, self.max_steer
        )
        self._prev_steer = final_steer

        return {
            "steer":           round(final_steer, 4),
            "lane_component":  round(stanley_steer, 4),
            "apf_component":   round(obstacle_bias, 4),
            "pid_diagnostics": {"name": "stanley", "output": round(final_steer, 4),
                                "error": round(lane_center - 0.5, 4),
                                "setpoint": 0.5, "P": 0.0, "I": 0.0, "D": 0.0,
                                "integral": 0.0},
        }

    def _stanley(self, car_x, car_z, car_head, speed_ms,
                 target_heading=None, turning=False):
        """
        Pure Stanley controller.
        Returns steer in EgoCar sign convention:
          positive = turn LEFT, negative = turn RIGHT

        When target_heading is provided (from NavigationPlanner), it is used
        as road_head directly — this drives turns at intersections.
        When target_heading is None, road_head is inferred from car_head
        (original behaviour for straight lane-keeping).
        """
        cos_h = math.cos(car_head)
        sin_h = math.sin(car_head)

        # ── Determine road heading and lateral axis ──────────────────────────
        if target_heading is not None:
            road_head = target_heading
        else:
            # Infer from car heading (straight-road lane-keeping)
            if abs(cos_h) >= abs(sin_h):
                road_head = 0.0 if cos_h > 0 else math.pi
            else:
                road_head = math.pi / 2 if sin_h > 0 else -math.pi / 2

        cos_r = math.cos(road_head)
        sin_r = math.sin(road_head)

        # ── CTE: use road_head axis, not car_head axis ───────────────────────
        if abs(cos_r) >= abs(sin_r):
            # Target road runs N/S — lateral axis is X
            road_c = _nearest_road(car_x)
            target = road_c + (LANE_OFFSET if cos_r > 0 else -LANE_OFFSET)
            cte    = (car_x - target) if cos_r > 0 else (target - car_x)
        else:
            # Target road runs E/W — lateral axis is Z
            road_c = _nearest_road(car_z)
            target = road_c + (-LANE_OFFSET if sin_r > 0 else LANE_OFFSET)
            cte    = (target - car_z) if sin_r > 0 else (car_z - target)

        # ── Heading error (car heading vs target road direction) ─────────────
        heading_err = car_head - road_head
        heading_err = (heading_err + math.pi) % (2 * math.pi) - math.pi

        # ── CTE correction term ──────────────────────────────────────────────
        # During a turn the car is crossing the intersection; the target road
        # has not been entered yet so CTE relative to it would be huge and wrong.
        # Only heading error is needed to swing the car around the corner.
        if turning:
            cte_corr = 0.0
        else:
            cte_corr = math.atan2(STANLEY_K * cte, speed_ms)

        steer = heading_err + cte_corr
        return _clamp(steer, -MAX_STEER, MAX_STEER)

    def reset(self):
        self._prev_steer = 0.0

    @property
    def diagnostics(self):
        return {"steer": self._prev_steer}
