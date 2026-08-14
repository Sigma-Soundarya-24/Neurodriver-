"""
speed_controller.py
===================
Key fix: NEVER apply brake when speed is already near zero and target > 0.
This is what caused the reverse — EgoCar applies brakeForce even at v=0,
pushing velocity negative. Guard added in both this file and EgoCar.js.

Physics reminder (EgoCar.js): accel=14, drag=0.6
  Steady-state throttle for 40km/h (11.1 m/s): 11.1*0.6/14 = 0.476
  ff_gain=0.65 at target=40, max=60: ff = 0.65*(40/60) = 0.433 → PID closes gap
"""
from __future__ import annotations
from .pid_controller import PIDController, _clamp

SPEED_GAINS = dict(kp=0.10, ki=0.015, kd=0.03, tau=0.10)
STOPPED_THRESHOLD = 1.0   # km/h — below this, never apply brake if target > 0


class SpeedController:
    def __init__(self, max_speed_kmh=60.0, ff_gain=0.65, pid_gains=None):
        self.max_speed = max_speed_kmh
        self.ff_gain   = ff_gain
        gains = {**SPEED_GAINS, **(pid_gains or {})}
        self.pid = PIDController(
            kp=gains["kp"], ki=gains["ki"], kd=gains["kd"],
            setpoint=40.0, output_min=-1.0, output_max=1.0,
            tau=gains.get("tau", 0.10), name="speed")
        self._prev_throttle = 0.0
        self._prev_brake    = 0.0

    def compute(self, current_speed_kmh, target_speed_kmh,
                plan_throttle, plan_brake, dt=0.033):
        # ── Guard: never brake into reverse ───────────────────────────────
        # If the car is stopped (or nearly) and we want to go forward,
        # zero out any brake command — brakeForce applied at v=0 causes reverse.
        if current_speed_kmh < STOPPED_THRESHOLD and target_speed_kmh > 0.5:
            plan_brake = 0.0

        self.pid.set_setpoint(target_speed_kmh)
        pid_raw = self.pid.update(measurement=current_speed_kmh, dt=dt)

        # Feed-forward: open throttle proportional to target
        ff = self.ff_gain * (target_speed_kmh / max(self.max_speed, 1.0))

        if pid_raw >= 0:
            pid_throttle = _clamp(pid_raw + ff, 0.0, 1.0)
            pid_brake    = 0.0
        else:
            pid_throttle = _clamp(ff + pid_raw, 0.0, 1.0)
            pid_brake    = _clamp(-pid_raw * 0.7, 0.0, 1.0)

        # Plan brake wins if harder, but never when already stopped
        final_brake = max(pid_brake, plan_brake)
        if current_speed_kmh < STOPPED_THRESHOLD and target_speed_kmh > 0.5:
            final_brake = 0.0

        final_throttle = 0.0 if final_brake > 0.05 else max(pid_throttle, plan_throttle)

        # Light smoothing
        alpha          = 0.12
        final_throttle = _clamp(alpha*self._prev_throttle + (1-alpha)*final_throttle, 0.0, 1.0)
        final_brake    = _clamp(alpha*self._prev_brake    + (1-alpha)*final_brake,    0.0, 1.0)

        self._prev_throttle = final_throttle
        self._prev_brake    = final_brake

        return {
            "throttle": round(final_throttle, 4),
            "brake":    round(final_brake, 4),
            "pid_diagnostics": self.pid.diagnostics,
        }

    def reset(self):
        self.pid.reset()
        self._prev_throttle = 0.0
        self._prev_brake    = 0.0
