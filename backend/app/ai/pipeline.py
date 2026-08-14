"""
pipeline.py  — NeuroDriver AI perception pipeline
Road geometry matches RoadNetwork.js exactly:
  BLOCK_SIZE=120, ROAD_WIDTH=16
  NPC lane offset = ROAD_WIDTH*0.2 = 3.2  (from NPCVehicle.js buildRoadPaths)
  EgoCar starts at x=0,z=10 heading=0 (north = +Z)
  heading is already RADIANS from EgoCar.getTelemetry() — do NOT convert.
"""
import asyncio, logging, math, time
from concurrent.futures import ThreadPoolExecutor
from .frame_processor import FrameProcessor
from .yolo_detector   import YOLODetector
from .lane_detector   import LaneDetector
from ..controller.autonomous_driver import AutonomousDriver

logger    = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai_worker")

BLOCK_SIZE       = 120.0
ROAD_WIDTH       = 16.0
# NPC lane offset matches NPCVehicle.js: ROAD_WIDTH * 0.2 = 3.2
LANE_OFFSET      = ROAD_WIDTH * 0.2   # = 3.2  (right lane centre from road centre)
LANE_WIDTH       = ROAD_WIDTH / 2     # = 8.0  (one lane)

THREAT_HIGH      = 15.0
THREAT_MEDIUM    = 28.0
THREAT_LOW       = 45.0
FORWARD_CONE     = math.pi / 2.2
TL_RESPONSE_DIST = 35.0


class AIPipeline:
    def __init__(self, debug_vis=False):
        self.debug_vis  = debug_vis
        self.fp         = FrameProcessor()
        self.yolo       = YOLODetector()
        self.lane       = LaneDetector()
        self.driver     = AutonomousDriver(cruise_speed_kmh=40.0, debug=True)
        self._frame_num = 0

    async def process(self, frame_b64, scene_state=None, debug=False):
        t0 = time.perf_counter()
        self._frame_num += 1

        # ── Step 1: Get scene-state perception (speed, obstacles, TL) ───────
        result = self._perceive_from_scene(scene_state)

        # ── Step 2: Decode camera frame for OpenCV lane detection ────────────
        loop = asyncio.get_event_loop()
        frame = await loop.run_in_executor(
            _executor, self.fp.decode_base64, frame_b64)

        cv_conf      = 0.0
        cv_center_raw = result["lane_center"]   # will be overwritten if CV succeeds

        if frame is not None:
            lane_frame = self.fp.for_lane(frame)
            cv_lanes   = await loop.run_in_executor(
                _executor, self.lane.detect, lane_frame)

            cv_conf       = cv_lanes.get("confidence", 0.0)
            cv_center_raw = cv_lanes.get("lane_center", 0.5)

        # ── Step 3: Confidence-weighted blend (CV steers, scene_state backs up) ─
        CONF_THRESHOLD = 0.30          # below this → trust scene_state only
        scene_center   = result["lane_center"]

        if cv_conf >= CONF_THRESHOLD:
            # Blend: high CV confidence → mostly CV; low → mostly scene_state
            blended_center = cv_conf * cv_center_raw + (1.0 - cv_conf) * scene_center
        else:
            blended_center = scene_center   # fallback: pure math (intersections, etc.)

        blended_center = round(max(0.05, min(0.95, blended_center)), 4)

        # ── Step 4: Patch perception with blended lane center ────────────────
        result["lane_center"]              = blended_center
        result["lanes"]["lane_center"]     = blended_center
        result["lanes"]["confidence"]      = round(cv_conf, 3)
        result["lanes"]["curvature"]       = cv_lanes.get("curvature", 0.0) if frame is not None else 0.0
        result["cv_lane_confidence"]       = round(cv_conf, 3)
        result["cv_lane_center_raw"]       = round(cv_center_raw, 4)
        result["cv_source"]                = "opencv" if cv_conf >= CONF_THRESHOLD else "scene_state"

        # ── Step 5: Re-run driver.decide() with the blended lane_center ──────
        car_spd = 0.0
        if scene_state and "car" in scene_state:
            car_spd = float(scene_state["car"].get("speed", 0.0))

        result["drive_command"] = self.driver.decide(
            perception=result,
            current_speed_kmh=car_spd,
            scene_state=scene_state,
        )

        result["debug_frame"]   = None
        result["processing_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        dc = result.get("drive_command", {})
        logger.info(
            f"[P#{self._frame_num}] "
            f"TL={result['traffic_light_ahead']}@{result['nearest_tl_dist']:.0f}m "
            f"lane={blended_center:.3f}(cv={cv_center_raw:.3f}@{cv_conf:.2f}) "
            f"src={result['cv_source']} "
            f"thr={dc.get('throttle',0):.2f} brk={dc.get('brake',0):.2f} "
            f"steer={dc.get('steer',0):+.3f} mode={dc.get('mode','?')}")
        return result


    def _perceive_from_scene(self, scene_state):
        if not scene_state:
            return self._error_result()

        car      = scene_state.get("car", {})
        npcs     = scene_state.get("npc_positions", [])
        peds     = scene_state.get("ped_positions", [])
        tls      = scene_state.get("traffic_lights", [])
        car_x    = float(car.get("position", {}).get("x", 0.0))
        car_z    = float(car.get("position", {}).get("z", 0.0))
        car_head = float(car.get("heading", 0.0))   # radians already
        car_spd  = float(car.get("speed", 0.0))

        objects = (
            self._build_objects(car_x, car_z, car_head, npcs, "vehicle") +
            self._build_objects(car_x, car_z, car_head, peds, "pedestrian")
        )
        objects.sort(key=lambda d: d["distance_estimate"])

        lane_center, steering_offset = self._lane_offset(car_x, car_z, car_head)
        tl_state, tl_dist = self._nearest_tl(car_x, car_z, car_head, tls)
        nearest_threat = next((o for o in objects if abs(o["bbox"]["cx"] - 0.5) < 0.30), None)
        should_brake, brake_urgency = self._compute_brake(nearest_threat, tl_state)

        safe = (not should_brake and tl_state not in ("RED", "YELLOW")
                and (nearest_threat is None or nearest_threat["threat_level"] == "low"))

        perception = {
            "objects": objects,
            "lanes": {
                "detected": True, "lane_center": lane_center,
                "steering_offset": steering_offset, "confidence": 0.95,
                "curvature": 0.0, "left_line": {"detected": True},
                "right_line": {"detected": True}, "lane_width_px": 120,
            },
            "lane_center":           round(lane_center, 4),
            "recommended_direction": round(steering_offset, 4),
            "should_brake":          should_brake,
            "brake_urgency":         round(brake_urgency, 3),
            "nearest_threat":        nearest_threat,
            "traffic_light_ahead":   tl_state,
            "nearest_tl_dist":       tl_dist,
            "safe_to_proceed":       safe,
        }

        perception["drive_command"] = self.driver.decide(
            perception=perception,
            current_speed_kmh=car_spd,
            scene_state=scene_state,
        )
        return perception

    def _build_objects(self, car_x, car_z, car_head, entities, category):
        out = []
        for i, e in enumerate(entities):
            dx, dz = e.get("x", 0.0) - car_x, e.get("z", 0.0) - car_z
            dist   = math.hypot(dx, dz)
            if dist > THREAT_LOW or dist < 0.5:
                continue
            rel = (math.atan2(dx, dz) - car_head + math.pi) % (2 * math.pi) - math.pi
            if abs(rel) > FORWARD_CONE:
                continue
            cx     = 0.5 + math.sin(rel) * 0.5
            threat = "high" if dist < THREAT_HIGH else "medium" if dist < THREAT_MEDIUM else "low"
            out.append({
                "id": i, "class_name": category, "category": category,
                "confidence": 1.0,
                "bbox": {"cx": cx, "cy": 0.6,
                         "x1": cx-.05, "y1": .5, "x2": cx+.05, "y2": .7,
                         "w": .10, "h": .20, "px1":0,"py1":0,"px2":0,"py2":0},
                "distance_estimate": round(dist, 2),
                "threat_level": threat,
                "rel_angle_deg": round(math.degrees(rel), 1),
            })
        return out

    def _lane_offset(self, car_x, car_z, car_head):
        """
        Compute normalised lane_center (0=hard left, 0.5=perfect, 1=hard right)
        and steering_offset (-1=steer left, +1=steer right).

        Three.js coordinate system:
          heading=0   → car faces +Z (north)
          heading=π/2 → car faces +X (east)

        Right-hand traffic rule:
          Heading north (+Z): right lane is at x = road_centre + LANE_OFFSET
          Heading south (-Z): right lane is at x = road_centre - LANE_OFFSET
          Heading east  (+X): right lane is at z = road_centre - LANE_OFFSET
          Heading west  (-X): right lane is at z = road_centre + LANE_OFFSET

        NPC lane offset = ROAD_WIDTH * 0.2 = 3.2 (from NPCVehicle.js)
        """
        cos_h = math.cos(car_head)
        sin_h = math.sin(car_head)

        if abs(cos_h) >= abs(sin_h):
            # Travelling primarily N/S → road along Z, lateral axis is X
            # Roads at ±60, ±180, ±300 (NOT multiples of 120!)
            road_cx = round(car_x / BLOCK_SIZE + 0.5) * BLOCK_SIZE - BLOCK_SIZE / 2
            lateral = car_x - road_cx
            # North (cos>0): right lane is +X; South (cos<0): right is -X
            target = LANE_OFFSET if cos_h > 0 else -LANE_OFFSET
        else:
            # Travelling primarily E/W → road along X, lateral axis is Z
            # Roads at ±60, ±180, ±300 (NOT multiples of 120!)
            road_cz = round(car_z / BLOCK_SIZE + 0.5) * BLOCK_SIZE - BLOCK_SIZE / 2
            lateral = car_z - road_cz
            # East (sin>0): right lane is -Z; West (sin<0): right is +Z
            target = -LANE_OFFSET if sin_h > 0 else LANE_OFFSET

        # error: positive = car is right of target lane → steer left (negative)
        error = lateral - target

        # Normalise over full lane width so 0.5 = exactly on target
        lane_center = 0.5 + error / (LANE_WIDTH * 2.0)
        lane_center = max(0.05, min(0.95, lane_center))

        # steering_offset: correction signal for PID setpoint=0.5
        # already encoded in lane_center; steering_offset is a direct hint
        steering_offset = max(-1.0, min(1.0, -error / LANE_WIDTH))

        return round(lane_center, 4), round(steering_offset, 4)

    def _nearest_tl(self, car_x, car_z, car_head, tl_list):
        best_state, best_dist = None, 999.0
        for tl in tl_list:
            pos  = tl.get("position", {})
            tx, tz = float(pos.get("x", 0)), float(pos.get("z", 0))
            dist = math.hypot(tx - car_x, tz - car_z)
            if dist > TL_RESPONSE_DIST:
                continue

            # -- forward cone: light must be roughly ahead of the car --
            rel = (math.atan2(tx - car_x, tz - car_z) - car_head + math.pi) % (2*math.pi) - math.pi
            if abs(rel) > math.pi / 2.2:
                continue

            # -- facing check: only stop for lights whose face points AT the car --
            # facing_ry=0  means light faces +Z (south-bound traffic stops here)
            # facing_ry=π means light faces -Z (north-bound traffic stops here)
            # We derive the light's facing direction from ry and compare with car heading.
            facing_ry = tl.get("facing_ry", None)
            if facing_ry is not None:
                # Direction the light face points: ry=0 -> +Z (heading ~0), ry=π -> -Z (heading ~π)
                light_facing = facing_ry  # same convention as car heading in Three.js
                # Angular difference between car heading and light facing
                # If car is heading ~toward the light face, this diff is small
                head_diff = abs((car_head - light_facing + math.pi) % (2*math.pi) - math.pi)
                # Accept if car heading is within 60° of the light's facing direction
                # (light faces toward oncoming traffic, so car heading ≈ light facing)
                if head_diff > math.pi / 3.0:
                    continue

            if dist < best_dist:
                best_dist, best_state = dist, tl.get("state")
        return best_state, best_dist

    @staticmethod
    def _compute_brake(nearest_threat, tl_state):
        urgency = 0.0
        if tl_state == "RED":      urgency = max(urgency, 0.85)   # stop for RED only
        # YELLOW: car passes through (no brake urgency)
        if nearest_threat:
            d, t = nearest_threat["distance_estimate"], nearest_threat["threat_level"]
            if   t == "high":   urgency = max(urgency, max(0.75, 1.0 - d / THREAT_HIGH))
            elif t == "medium": urgency = max(urgency, 0.40)
            else:               urgency = max(urgency, 0.10)
        return urgency > 0.15, min(urgency, 1.0)

    @staticmethod
    def _error_result():
        return {
            "objects":[], "lanes":{}, "lane_center":0.5,
            "recommended_direction":0.0, "should_brake":True, "brake_urgency":1.0,
            "nearest_threat":None, "traffic_light_ahead":None, "nearest_tl_dist":999.0,
            "safe_to_proceed":False, "debug_frame":None, "processing_ms":0.0,
            "drive_command":{"steer":0.0,"throttle":0.0,"brake":1.0,
                             "mode":"EMERGENCY_STOP","reason":"No scene_state","diagnostics":{}},
        }
