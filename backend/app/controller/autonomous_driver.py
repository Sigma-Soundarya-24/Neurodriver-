"""
autonomous_driver.py
====================
Passes car_x, car_z, car_heading directly to SteeringController
so it can use the Stanley method instead of PID-on-lane_center.
"""
from __future__ import annotations
import time, logging
from .obstacle_avoidance    import ObstacleAvoidance
from .steering_controller   import SteeringController
from .speed_controller      import SpeedController
from .velocity_planner      import VelocityPlanner, DrivingMode
from .traffic_light_handler import TrafficLightHandler
from .navigation_planner    import NavigationPlanner

logger = logging.getLogger(__name__)


class AutonomousDriver:
    def __init__(self, cruise_speed_kmh=52.0, debug=False):
        self.debug        = debug
        self.cruise_speed = cruise_speed_kmh

        self.obstacle_avoidance = ObstacleAvoidance(
            repulsion_gain=1.5, influence_radius=28.0, lateral_scale=0.50)
        self.steering_ctrl = SteeringController(
            max_steer_rate=1.5, obstacle_weight=0.35, speed_damping=0.003)
        self.velocity_planner = VelocityPlanner(
            cruise_speed_kmh=cruise_speed_kmh,
            emergency_dist=6.0, hard_brake_dist=12.0, soft_brake_dist=22.0)
        self.speed_ctrl = SpeedController(
            max_speed_kmh=cruise_speed_kmh * 1.5, ff_gain=0.65,
            pid_gains=dict(kp=0.10, ki=0.015, kd=0.03, tau=0.10))
        self.tl_handler = TrafficLightHandler(
            decel_distance=22.0, stop_distance=12.0, resume_time=2.0)
        self.navigator  = NavigationPlanner()

        self._last_ts = time.perf_counter()
        self._tick_n  = 0

    def decide(self, perception, current_speed_kmh, scene_state=None):
        t0 = time.perf_counter()
        dt = max(0.005, min(t0 - self._last_ts, 0.20))
        self._last_ts = t0
        self._tick_n += 1

        # Perception fields
        objects        = perception.get("objects", [])
        lane_center    = perception.get("lane_center", 0.5)
        lane_conf      = perception.get("lanes", {}).get("confidence", 0.95)
        lane_curvature = perception.get("lanes", {}).get("curvature", 0.0)
        traffic_light  = perception.get("traffic_light_ahead")
        tl_dist        = perception.get("nearest_tl_dist", 999.0)
        brake_urgency  = perception.get("brake_urgency", 0.0)
        nearest_threat = perception.get("nearest_threat")
        # CV lane data from hybrid pipeline
        cv_lane_center = perception.get("cv_lane_center_raw")   # raw CV value (or None)
        cv_source      = perception.get("cv_source", "scene_state")

        # Extract exact world coords from scene_state for Stanley + Navigator
        car_x, car_z, car_heading = None, None, None
        if scene_state and "car" in scene_state:
            car = scene_state["car"]
            car_x       = float(car.get("position", {}).get("x", 0.0))
            car_z       = float(car.get("position", {}).get("z", 0.0))
            car_heading = float(car.get("heading", 0.0))   # radians

        # ── Navigation: choose turn direction at intersections ─────────────────
        nav = {"target_heading": None, "turning": False, "nav_state": "CRUISE"}
        if car_x is not None:
            nav = self.navigator.update(car_x, car_z, car_heading)

        pedestrians_nearby = any(
            o["category"] == "pedestrian" and o["distance_estimate"] < 22.0
            for o in objects)

        apf      = self.obstacle_avoidance.compute(objects, lane_center, 0.5)
        corridor = self.obstacle_avoidance.classify_corridor(objects)

        tl_override = self.tl_handler.update(
            light_state=traffic_light,
            nearest_light_dist=tl_dist,
            current_speed_kmh=current_speed_kmh)

        v_plan = self.velocity_planner.plan(
            current_speed_kmh=current_speed_kmh,
            traffic_light=traffic_light,
            corridor_status=corridor,
            nearest_obstacle=self.obstacle_avoidance.nearest_forward_obstacle(objects),
            pedestrians_nearby=pedestrians_nearby,
            lane_curvature=lane_curvature,
            brake_urgency=brake_urgency)

        target_speed  = (tl_override["target_speed_override"]
                         if tl_override["target_speed_override"] is not None
                         else v_plan.target_speed_kmh)
        # Slow down during turns for safe cornering
        if nav["turning"]:
            target_speed = min(target_speed, 28.0)
        plan_brake    = max(v_plan.brake, tl_override["brake_override"])
        plan_throttle = 0.0 if plan_brake > 0.05 else v_plan.throttle

        # Stanley steering — passes exact world coords + CV lane hint + nav target heading
        steer_result = self.steering_ctrl.compute(
            lane_center=lane_center,
            obstacle_bias=apf["steer_bias"],
            speed_kmh=current_speed_kmh,
            lane_confidence=lane_conf,
            dt=dt,
            car_x=car_x, car_z=car_z, car_heading=car_heading,
            cv_lane_center=cv_lane_center,
            target_heading=nav["target_heading"],
            turning=nav["turning"])

        speed_result = self.speed_ctrl.compute(
            current_speed_kmh=current_speed_kmh,
            target_speed_kmh=target_speed,
            plan_throttle=plan_throttle,
            plan_brake=plan_brake,
            dt=dt)

        if v_plan.mode == DrivingMode.EMERGENCY_STOP or tl_override["should_stop"]:
            speed_result["throttle"] = 0.0
            speed_result["brake"]    = 1.0

        loop_ms = (time.perf_counter() - t0) * 1000
        command = {
            "steer":    steer_result["steer"],
            "throttle": speed_result["throttle"],
            "brake":    speed_result["brake"],
            "mode":     v_plan.mode.name,
            "reason":   v_plan.reason,
            "diagnostics": {
                "steering":       steer_result["pid_diagnostics"],
                "speed":          speed_result["pid_diagnostics"],
                "tl_state":       tl_override["fsm_state"],
                "tl_dist":        round(tl_dist, 1),
                "corridor":       corridor,
                "apf_active":     apf["avoidance_active"],
                "apf_steer_bias": round(apf["steer_bias"], 4),
                "target_speed":   round(target_speed, 1),
                "lane_center":    round(lane_center, 4),
                "cv_source":      cv_source,
                "cv_conf":        round(lane_conf, 3),
                "cv_raw":         round(cv_lane_center, 4) if cv_lane_center is not None else None,
                "nav_state":      nav["nav_state"],
                "nav_heading":    round(nav["target_heading"], 3) if nav["target_heading"] is not None else None,
                "turning":        nav["turning"],
                "car_x": round(car_x, 2) if car_x is not None else None,
                "car_z": round(car_z, 2) if car_z is not None else None,
                "loop_ms":  round(loop_ms, 2),
                "tick":     self._tick_n,
            },
        }

        if self.debug:
            logger.info(
                f"[Driver #{self._tick_n:04d}] "
                f"{v_plan.mode.name:<14} "
                f"steer={command['steer']:+.3f} "
                f"thr={command['throttle']:.3f} "
                f"brk={command['brake']:.3f} "
                f"spd={current_speed_kmh:.1f}/{target_speed:.1f}kmh "
                f"TL={traffic_light}@{tl_dist:.0f}m "
                f"corridor={corridor} "
                f"x={car_x:.1f} z={car_z:.1f}" if car_x else "")
        return command

    def reset(self):
        self.steering_ctrl.reset()
        self.speed_ctrl.reset()
        self.tl_handler.reset()
        self.navigator.reset()
        self._last_ts = time.perf_counter()
        self._tick_n  = 0
