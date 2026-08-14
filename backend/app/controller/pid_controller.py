"""
pid_controller.py
═══════════════════════════════════════════════════════════════════════════════
A production-grade PID controller with:

  • Anti-windup clamping       — prevents integral runaway when output saturates
  • Derivative-on-measurement  — avoids "derivative kick" on setpoint step changes
  • Low-pass derivative filter — smooths noisy sensor readings before differentiating
  • Output hard-clamping       — safe output limits
  • Auto-dt via wall clock     — works even with irregular loop timing

Algorithm
─────────
                          t
  u(t) = Kp·e(t)  +  Ki·∫ e(τ)dτ  −  Kd·(dy_f/dt)
                          0

  e(t)   = setpoint − measurement
  y_f    = low-pass filtered measurement
  u(t)   = controller output

Anti-windup:  integral ∈ [integral_min, integral_max]  every step.
Derivative:   y_f[k] = α·y_f[k−1] + (1−α)·y[k],  α = τ/(τ+dt)
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field


@dataclass
class PIDState:
    """All mutable state — kept separate so reset() is a single assignment."""
    integral:            float = 0.0
    prev_filtered_meas:  float = 0.0
    last_ts:             float = field(default_factory=time.perf_counter)
    initialized:         bool  = False


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class PIDController:
    """
    Generic PID controller.  One instance per controlled variable.

    Parameters
    ──────────
    kp, ki, kd      Classic PID gains
    setpoint        Desired target value
    output_min/max  Hard clamp on final output
    integral_min/max  Anti-windup clamp (defaults to 2× output range)
    tau             Derivative low-pass time constant [s].  0 = no filter.
    name            Human-readable label for diagnostics

    Example
    ───────
    >>> steering_pid = PIDController(
    ...     kp=1.2, ki=0.04, kd=0.18,
    ...     setpoint=0.5,           # keep lane_center at 0.5 (dead-centre)
    ...     output_min=-1.0, output_max=1.0,
    ...     name="steering"
    ... )
    >>> steer_cmd = steering_pid.update(measurement=lane_center, dt=0.033)
    """

    def __init__(
        self,
        kp:            float,
        ki:            float,
        kd:            float,
        setpoint:      float        = 0.0,
        output_min:    float        = -1.0,
        output_max:    float        =  1.0,
        integral_min:  float | None = None,
        integral_max:  float | None = None,
        tau:           float        = 0.05,
        name:          str          = "PID",
    ):
        self.kp       = kp
        self.ki       = ki
        self.kd       = kd
        self.setpoint = setpoint
        self.out_min  = output_min
        self.out_max  = output_max
        self.int_min  = integral_min if integral_min is not None else output_min * 2
        self.int_max  = integral_max if integral_max is not None else output_max * 2
        self.tau      = tau
        self.name     = name
        self._state   = PIDState()

        # Diagnostics (read-only externally)
        self.last_error:  float = 0.0
        self.last_p:      float = 0.0
        self.last_i:      float = 0.0
        self.last_d:      float = 0.0
        self.last_output: float = 0.0

    # ── Core update ─────────────────────────────────────────────────────────────

    def update(self, measurement: float, dt: float | None = None) -> float:
        """
        Compute next PID output given current sensor measurement.

        measurement   Current value of the controlled variable.
        dt            Elapsed time since last call [s].
                      Pass None to auto-measure with perf_counter.

        Returns float in [output_min, output_max].
        """
        s   = self._state
        now = time.perf_counter()

        if dt is None:
            dt = (now - s.last_ts) if s.initialized else 0.016
        s.last_ts = now
        dt = max(dt, 1e-6)

        # ── Error ────────────────────────────────────────────────────────────
        error = self.setpoint - measurement
        self.last_error = error

        # ── P term ───────────────────────────────────────────────────────────
        p = self.kp * error

        # ── I term (with anti-windup) ─────────────────────────────────────────
        s.integral += error * dt
        s.integral  = _clamp(s.integral, self.int_min, self.int_max)
        i = self.ki * s.integral

        # ── D term (on measurement, low-pass filtered) ────────────────────────
        if not s.initialized:
            s.prev_filtered_meas = measurement
            d = 0.0
        else:
            if self.tau > 0.0:
                alpha    = self.tau / (self.tau + dt)
                filtered = alpha * s.prev_filtered_meas + (1.0 - alpha) * measurement
            else:
                filtered = measurement

            d_raw = (filtered - s.prev_filtered_meas) / dt
            d     = -self.kd * d_raw          # negative sign: derivative-on-measurement
            s.prev_filtered_meas = filtered

        s.initialized = True

        output = _clamp(p + i + d, self.out_min, self.out_max)

        # Cache for diagnostics
        self.last_p      = p
        self.last_i      = i
        self.last_d      = d
        self.last_output = output

        return output

    # ── Helpers ──────────────────────────────────────────────────────────────

    def set_setpoint(self, sp: float) -> None:
        self.setpoint = sp

    def reset(self) -> None:
        """Full state wipe — call after emergency stop or large setpoint jump."""
        self._state      = PIDState()
        self.last_error  = 0.0
        self.last_output = 0.0

    def tune(self,
             kp: float | None = None,
             ki: float | None = None,
             kd: float | None = None) -> None:
        """Hot-swap gains without resetting internal state."""
        if kp is not None: self.kp = kp
        if ki is not None: self.ki = ki
        if kd is not None: self.kd = kd

    @property
    def diagnostics(self) -> dict:
        return {
            "name":       self.name,
            "setpoint":   round(self.setpoint, 4),
            "error":      round(self.last_error,  4),
            "P":          round(self.last_p,       4),
            "I":          round(self.last_i,       4),
            "D":          round(self.last_d,       4),
            "output":     round(self.last_output,  4),
            "integral":   round(self._state.integral, 4),
        }

    def __repr__(self) -> str:
        return (f"PIDController({self.name!r} "
                f"kp={self.kp} ki={self.ki} kd={self.kd} "
                f"setpoint={self.setpoint})")