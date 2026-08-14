"""
obstacle_avoidance.py
═══════════════════════════════════════════════════════════════════════════════
Obstacle Avoidance using Artificial Potential Fields (APF)

Theory
──────
Every detected object exerts a "repulsive potential" on the car.
The lane centre exerts an "attractive potential" pulling the car toward safety.
The sum of all gradient forces gives a net lateral nudge vector, which is
blended into the steering PID output.

Repulsive potential (from Khatib 1986, adapted):

         ⎧  η  ⎛  1      1  ⎞²
  U_rep = ⎨ ── ⎜ ─── − ─── ⎟  ,  if dist ≤ d₀
         ⎩  2  ⎝ dist   d₀  ⎠

         0  ,  otherwise

  ∂U/∂x  →  lateral repulsive force = −(1/dist² − 1/(d₀·dist)) · Δx/dist

Parameters
──────────
  η   repulsion gain (larger = more aggressive avoidance)
  d₀  influence radius (objects beyond this distance are ignored)

The lateral force is normalised to [-1, +1] and fed as a steer bias on top
of the lane-keeping PID output.

Multi-object fusion
───────────────────
All objects within d₀ contribute independently; their forces are summed and
then clamped.  High-threat objects get a multiplied weight.
"""

from __future__ import annotations
import math
from dataclasses import dataclass


# ── Threat weights ─────────────────────────────────────────────────────────────
THREAT_WEIGHT = {"high": 2.5, "medium": 1.4, "low": 0.6, "none": 0.1}
CATEGORY_WEIGHT = {
    "pedestrian":    2.0,   # pedestrians are highest priority
    "vehicle":       1.5,
    "obstacle":      1.2,
    "traffic_light": 0.2,
    "sign":          0.1,
}


@dataclass
class ObstacleForce:
    """Output of a single object's APF repulsion calculation."""
    lateral_push:  float   # −1 (push left) … +1 (push right)
    braking_push:  float   # 0 … 1 urgency to slow down
    distance:      float   # original distance estimate
    category:      str
    threat_level:  str


class ObstacleAvoidance:
    """
    Computes a net avoidance vector from a list of YOLO detections.

    Parameters
    ──────────
    repulsion_gain     η  — strength of repulsive field
    influence_radius   d₀ — distance beyond which objects are ignored [units]
    lateral_scale      converts raw APF force into a [-1,1] steering bias
    """

    def __init__(
        self,
        repulsion_gain:   float = 2.0,
        influence_radius: float = 20.0,
        lateral_scale:    float = 0.6,
    ):
        self.eta     = repulsion_gain
        self.d0      = influence_radius
        self.lat_scale = lateral_scale

    # ── Public API ──────────────────────────────────────────────────────────────

    def compute(
        self,
        detections:  list[dict],
        lane_center: float = 0.5,          # normalised 0-1
        car_cx:      float = 0.5,          # car's horizontal position in frame (0-1)
    ) -> dict:
        """
        Process all detections and return a fused avoidance command.

        Returns
        ───────
        {
          "steer_bias":        float  # lateral correction  -1..+1
          "brake_contribution":float  # urgency 0..1
          "forces":            list   # per-object ObstacleForce (debug)
          "avoidance_active":  bool
        }
        """
        forces: list[ObstacleForce] = []

        for det in detections:
            if det["category"] in ("sign",):
                continue                    # signs don't need avoidance

            force = self._single_object_force(det, car_cx)
            if force is not None:
                forces.append(force)

        if not forces:
            return {
                "steer_bias":         0.0,
                "brake_contribution": 0.0,
                "forces":             [],
                "avoidance_active":   False,
            }

        # ── Sum lateral forces ────────────────────────────────────────────────
        net_lateral = sum(f.lateral_push for f in forces)
        net_brake   = max(f.braking_push  for f in forces)   # worst-case brake

        # Normalise and scale lateral push into a steering bias
        steer_bias = math.tanh(net_lateral) * self.lat_scale  # tanh keeps it bounded
        steer_bias = max(-1.0, min(1.0, steer_bias))

        # Add lane-centering attraction (pull back toward 0.5)
        # Note: If lane_center > 0.5 (car is right of center), we want a NEGATIVE attraction
        # so that it pushes steer_bias negative, which results in a POSITIVE (left) steer correction.
        lane_attraction = (car_cx - lane_center) * 0.3
        steer_bias += lane_attraction
        steer_bias = max(-1.0, min(1.0, steer_bias))

        return {
            "steer_bias":         round(steer_bias,  4),
            "brake_contribution": round(net_brake,    4),
            "forces":             forces,
            "avoidance_active":   True,
        }

    # ── Per-object calculation ──────────────────────────────────────────────────

    def _single_object_force(
        self, det: dict, car_cx: float
    ) -> ObstacleForce | None:
        dist     = det.get("distance_estimate", 999.0)
        threat   = det.get("threat_level", "none")
        category = det.get("category", "obstacle")
        bbox     = det.get("bbox", {})
        obj_cx   = bbox.get("cx", 0.5)     # lateral position of object (0-1)

        if dist > self.d0:
            return None

        # ── APF repulsive magnitude ───────────────────────────────────────────
        dist     = max(dist, 0.1)          # prevent divide-by-zero
        # Use the force derivative: |∂U/∂x| ∝ (1/dist - 1/d0) * (1/dist^2)
        # We multiply by 100 so the force is actually strong enough to turn the steering wheel
        mag      = self.eta * 100.0 * (1.0 / dist - 1.0 / self.d0) / (dist ** 2)

        # ── Lateral direction: push AWAY from object ──────────────────────────
        # If object is to the RIGHT of car (obj_cx > car_cx) → push LEFT (negative)
        lateral_dir = -math.copysign(1.0, obj_cx - car_cx)

        # Weight by threat and category
        w = THREAT_WEIGHT.get(threat, 1.0) * CATEGORY_WEIGHT.get(category, 1.0)
        lateral_push = lateral_dir * mag * w

        # ── Braking contribution ──────────────────────────────────────────────
        # Objects directly ahead (small lateral offset) trigger harder braking
        lateral_offset = abs(obj_cx - car_cx)
        in_path_factor = max(0.0, 1.0 - lateral_offset / 0.25)   # falls off beyond 0.25
        brake_push     = (self.d0 - dist) / self.d0 * in_path_factor * w * 0.5
        brake_push     = max(0.0, min(1.0, brake_push))

        return ObstacleForce(
            lateral_push  = lateral_push,
            braking_push  = brake_push,
            distance       = dist,
            category       = category,
            threat_level   = threat,
        )

    # ── Zone query helpers ───────────────────────────────────────────────────────

    @staticmethod
    def nearest_forward_obstacle(detections: list[dict]) -> dict | None:
        """Return the single closest object within the forward corridor."""
        forward = [
            d for d in detections
            if abs(d["bbox"].get("cx", 0.5) - 0.5) < 0.25
            and d["category"] in ("vehicle", "pedestrian", "obstacle")
        ]
        if not forward:
            return None
        return min(forward, key=lambda d: d["distance_estimate"])

    @staticmethod
    def classify_corridor(detections: list[dict]) -> str:
        """
        Quick categorical assessment of what's ahead.
        Returns: "clear" | "caution" | "danger" | "blocked"
        """
        nearest = ObstacleAvoidance.nearest_forward_obstacle(detections)
        if nearest is None:
            return "clear"
        dist   = nearest["distance_estimate"]
        threat = nearest["threat_level"]
        if dist < 4.0 or threat == "high":
            return "blocked"
        if dist < 8.0 or threat == "medium":
            return "danger"
        if dist < 16.0:
            return "caution"
        return "clear"