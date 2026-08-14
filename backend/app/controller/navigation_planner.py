"""
navigation_planner.py
=====================
Grid-aware intersection navigator for the NeuroDriver city simulation.

Problem it solves
-----------------
The Stanley controller keeps the car in its lane on a straight road but has
no concept of "I am at an intersection — which way should I go?"  Without a
navigator the car drives straight until it hits a boundary wall.

How it works
------------
1.  Detects when the car is within APPROACH_DIST of an intersection.
2.  Chooses a target heading (straight / turn left / turn right) such that:
    - The chosen direction stays inside the city grid (no wall-driving).
    - The car does NOT do a U-turn.
    - At grid boundaries, a turn is FORCED so the car never hits a wall.
    - Otherwise, a random choice is made (biased slightly toward straight
      to keep the ride feeling natural).
3.  Returns target_heading every tick so the Stanley controller can use it
    as road_head instead of inferring it from the current car heading.

Road grid (from RoadNetwork.js):
    Roads at x = ±60, ±180, ±300   (N/S roads, run along Z)
    Roads at z = ±60, ±180, ±300   (E/W roads, run along X)
    Intersections where any (x_road, z_road) pair crosses.
    BLOCK_SIZE = 120,  CITY_GRID = 5 → grid spans ≈ ±300 in both axes.
"""
from __future__ import annotations
import math
import random

BLOCK_SIZE   = 120.0
GRID_LIMIT   = 285.0    # treat anything beyond ±285 as "near boundary"
                         # (actual edge roads are at ±300 but we turn early)

# ── Intersection detection distances ──────────────────────────────────────────
APPROACH_DIST = 20.0    # trigger turn when this close to intersection center
                         # (intersection road box is ±8 units, so 20 = just inside edge)
CLEAR_DIST    = 38.0    # declare intersection cleared once this far away AND aligned

# ── Turn probability ───────────────────────────────────────────────────────────
STRAIGHT_PROB = 0.40    # probability of going straight when a straight road exists


def _nearest_road(coord: float) -> float:
    """Nearest road centre coordinate.  Roads at ±60, ±180, ±300."""
    return round(coord / BLOCK_SIZE + 0.5) * BLOCK_SIZE - BLOCK_SIZE / 2


def _wrap(angle: float) -> float:
    """Wrap angle to ±π."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


# Cardinal headings as constants
_NORTH =  0.0
_EAST  =  math.pi / 2
_SOUTH =  math.pi
_WEST  = -math.pi / 2
_CARDINALS = [_NORTH, _EAST, _SOUTH, _WEST]


class NavigationPlanner:
    """
    Stateful grid navigator.  Call update() every control tick.

    Returns a dict:
        target_heading  – float, radians – heading the car should aim for
        turning         – bool – True while the car is executing a turn
        cte_scale       – float 0–1 – 0 during turn, smoothly ramps to 1 after
                           Use this to multiply CTE correction to prevent
                           the hard snap-back oscillation at turn exit.
        nav_state       – str  – "CRUISE" or "LOCK" (for diagnostics)
    """
    FADE_RATE = 1.0 / 2.0   # seconds to fade CTE back in after turn (2 s)

    def __init__(self):
        self.target_heading    = _NORTH   # start heading north
        self._state            = "CRUISE"
        self._last_intersection: tuple | None = None
        self._cte_scale        = 1.0      # 0 during turn, ramps to 1 after

    # ── Public API ─────────────────────────────────────────────────────────────

    def update(self, car_x: float, car_z: float, car_head: float,
               dt: float = 0.033) -> dict:
        """Call every tick with current car world position, heading, and time step."""

        # Nearest intersection
        ix = _nearest_road(car_x)
        iz = _nearest_road(car_z)
        dist = math.hypot(car_x - ix, car_z - iz)

        if self._state == "CRUISE":
            # Ramp CTE scale back up smoothly after a turn
            self._cte_scale = min(1.0, self._cte_scale + self.FADE_RATE * dt)

            if dist < APPROACH_DIST:
                int_key = (round(ix), round(iz))
                if int_key != self._last_intersection:
                    self._last_intersection = int_key
                    self._choose_heading(ix, iz, car_head)
                    self._state = "LOCK"
                    self._cte_scale = 0.0   # suppress CTE immediately on turn entry

        elif self._state == "LOCK":
            self._cte_scale = 0.0   # keep CTE off throughout turn
            # Return to CRUISE once heading is aligned and car has cleared the zone
            heading_err = abs(_wrap(car_head - self.target_heading))
            if heading_err < 0.18 and dist > CLEAR_DIST:
                self._state = "CRUISE"
                # _cte_scale stays 0; CRUISE branch will ramp it back up

        return {
            "target_heading": self.target_heading,
            "turning":        self._state == "LOCK",
            "cte_scale":      round(self._cte_scale, 3),
            "nav_state":      self._state,
        }

    def reset(self):
        self._state             = "CRUISE"
        self._last_intersection = None
        self._cte_scale         = 1.0
        # Keep target_heading — avoids a sudden spin on manual→AI switch

    # ── Internal ───────────────────────────────────────────────────────────────

    def _choose_heading(self, ix: float, iz: float, car_head: float):
        """
        Choose which direction to drive after this intersection.

        Rules (in priority order):
        1.  Never U-turn  (>135° from current heading).
        2.  Never choose a direction that exits the grid.
        3.  If only one valid direction remains, take it.
        4.  Otherwise choose randomly, biased toward straight.
        """
        # Build candidate headings: straight, left, right (no U-turn)
        straight   = _wrap(car_head)
        turn_left  = _wrap(car_head - math.pi / 2)
        turn_right = _wrap(car_head + math.pi / 2)
        candidates_ordered = [straight, turn_left, turn_right]

        valid = []
        for h in candidates_ordered:
            next_x = ix + math.sin(h) * BLOCK_SIZE
            next_z = iz + math.cos(h) * BLOCK_SIZE
            if abs(next_x) <= GRID_LIMIT and abs(next_z) <= GRID_LIMIT:
                valid.append(h)

        if not valid:
            # Completely boxed in (shouldn't happen in a 5×5 grid) — U-turn
            self.target_heading = _wrap(car_head + math.pi)
            return

        # Boundary forcing: if straight is NOT valid, we must turn
        if straight not in valid:
            self.target_heading = random.choice(valid)
            return

        # Straight is valid — choose based on probability
        if random.random() < STRAIGHT_PROB:
            self.target_heading = straight
        else:
            self.target_heading = random.choice(valid)
