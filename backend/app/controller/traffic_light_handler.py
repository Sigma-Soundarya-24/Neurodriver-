"""
traffic_light_handler.py
═══════════════════════════════════════════════════════════════════════════════
Traffic-light compliance FSM (Finite State Machine).

States
──────

         ┌────────────────────────────────────────────────────────────┐
         │                                                            │
   ┌─────▼──────┐    RED received     ┌────────────────┐             │
   │  PROCEEDING ├────────────────────►  DECELERATING  │             │
   └─────┬──────┘                     └───────┬────────┘             │
         │   GREEN                            │ speed < 2 km/h       │
         │   received                         ▼                      │
         │                            ┌────────────────┐             │
         └────────────────────────────┤   STOPPED      │             │
                                      └───────┬────────┘             │
                                              │ GREEN received        │
                                              ▼                       │
                                      ┌────────────────┐             │
                                      │  RESUMING      ├─────────────┘
                                      └────────────────┘ after resume_time

The handler outputs a `brake_override` and `target_speed_override` each tick,
which the autonomous driver merges with the PID speed output.
"""

from __future__ import annotations
import time
from enum import Enum, auto


class TLState(Enum):
    PROCEEDING   = auto()   # Normal drive, no light concern
    DECELERATING = auto()   # Approaching red/yellow
    STOPPED      = auto()   # Fully stopped at red
    RESUMING     = auto()   # Green just turned, slowly accelerating


class TrafficLightHandler:
    """
    Tracks the current traffic-light state and emits brake / speed overrides.

    Parameters
    ──────────
    decel_distance      Distance at which to start decelerating [units]
    resume_time         Seconds of gradual re-acceleration after green
    """

    def __init__(
        self,
        decel_distance: float = 22.0,  # begin slowing at this distance
        stop_distance:  float = 12.0,  # only fully stop when closer than this
        resume_time:    float = 2.0,
    ):
        self.decel_dist  = decel_distance
        self.stop_dist   = stop_distance
        self.resume_time = resume_time

        self._fsm_state  = TLState.PROCEEDING
        self._resume_ts  = 0.0

    # ── Public API ────────────────────────────────────────────────────────────

    def update(
        self,
        light_state:         str | None,      # "RED"|"YELLOW"|"GREEN"|None
        nearest_light_dist:  float = 999.0,   # distance to nearest traffic light
        current_speed_kmh:   float = 0.0,
    ) -> dict:
        """
        Advance FSM and return control override.

        Returns
        ───────
        {
          "fsm_state":              str
          "brake_override":         float   # 0-1  (0 = no override)
          "target_speed_override":  float | None
          "should_stop":            bool
        }
        """
        s = self._fsm_state

        # ── State transitions ─────────────────────────────────────────────

        if s == TLState.PROCEEDING:
            # YELLOW: pass through — only RED triggers deceleration
            if light_state == "RED" and nearest_light_dist < self.decel_dist:
                self._fsm_state = TLState.DECELERATING

        elif s == TLState.DECELERATING:
            if light_state != "RED":
                # Light changed (GREEN or YELLOW) — resume
                self._fsm_state = TLState.PROCEEDING
            elif nearest_light_dist <= self.stop_dist and current_speed_kmh < 4.0:
                # Only fully stop when right at the intersection
                self._fsm_state = TLState.STOPPED
            elif nearest_light_dist > self.decel_dist:
                # Passed the decel zone without stopping (e.g. light flipped to
                # green), resume cruise
                self._fsm_state = TLState.PROCEEDING
            # else: still approaching — keep decelerating

        elif s == TLState.STOPPED:
            if light_state == "GREEN":
                self._resume_ts = time.perf_counter()
                self._fsm_state = TLState.RESUMING

        elif s == TLState.RESUMING:
            elapsed = time.perf_counter() - self._resume_ts
            if elapsed >= self.resume_time:
                self._fsm_state = TLState.PROCEEDING

        # ── Output ────────────────────────────────────────────────────────
        return self._output()

    def _output(self) -> dict:
        s = self._fsm_state

        if s == TLState.PROCEEDING:
            return {
                "fsm_state":             s.name,
                "brake_override":        0.0,
                "target_speed_override": None,
                "should_stop":           False,
            }

        if s == TLState.DECELERATING:
            return {
                "fsm_state":             s.name,
                "brake_override":        0.65,
                "target_speed_override": 0.0,
                "should_stop":           False,
            }

        if s == TLState.STOPPED:
            return {
                "fsm_state":             s.name,
                "brake_override":        1.0,
                "target_speed_override": 0.0,
                "should_stop":           True,
            }

        if s == TLState.RESUMING:
            elapsed  = time.perf_counter() - self._resume_ts
            ramp     = min(1.0, elapsed / self.resume_time)   # 0→1 ramp
            tgt_spd  = ramp * 20.0                            # ramp to 20 km/h
            return {
                "fsm_state":             s.name,
                "brake_override":        0.0,
                "target_speed_override": tgt_spd,
                "should_stop":           False,
            }

        return {"fsm_state": "UNKNOWN", "brake_override": 0.0,
                "target_speed_override": None, "should_stop": False}

    def reset(self) -> None:
        self._fsm_state = TLState.PROCEEDING
        self._resume_ts = 0.0

    @property
    def state(self) -> TLState:
        return self._fsm_state