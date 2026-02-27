"""mcp_server.py – MCP server exposing robot-arm tools to GitHub Copilot Agent.

Run via .vscode/mcp.json (stdio transport, started automatically by VS Code).
Manually: python3 python/mcp_server.py
"""

import sys
import os
import json

# Ensure local modules (serial_bridge, session_log, vision_tool) are importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP
from serial_bridge import SerialBridge
from session_log import SessionLog
from vision_tool import detect_pen, PenTracker, MJPEGServer
from config import (GRIPPER_OPEN, GRIPPER_CLOSED, SONAR_MIN_CM, SONAR_MAX_CM, SONAR_OFFSET_CM,
                    SCAN_S2_START, SCAN_S2_END, SCAN_S3_START, SCAN_S3_END,
                    AIM_STEP_DEG, AIM_TOL_PX, AIM_MAX_ITERS, AIM_S1_SIGN, APPROACH_STEP_DEG,
                    TRACK_S2_START, TRACK_S3_START, TRACK_S3_RATE, MJPEG_PORT,
                    MARKER_SIZE_MM, GRAB_TARGET_ABOVE_MM, GRAB_S3_LOWER, GRAB_S2_FLOOR_MIN)

# ── Singletons ────────────────────────────────────────────────────────────────
mcp     = FastMCP("robot-arm")
log     = SessionLog()
_bridge: SerialBridge | None = None
_mjpeg_server: MJPEGServer | None = None
# GRIPPER_CLOSED, SONAR_* imported from config


def _get_bridge() -> SerialBridge:
    global _bridge
    if _bridge is None:
        _bridge = SerialBridge()  # auto-detects /dev/cu.usbmodem*
    return _bridge


def _call(cmd: dict) -> str:
    """Send command to Arduino, log result, return JSON string."""
    global _bridge
    try:
        result = _get_bridge().send_command(cmd)
    except Exception as exc:
        _bridge = None  # force reconnect on next call
        result = {"error": str(exc)}
    log.log_event(cmd.get("cmd", "unknown"), result)
    return json.dumps(result)


# ── MCP resource: live project documentation ────────────────────────────────
# Read by the agent automatically to get current robot state, geometry,
# calibration values and algorithm description.

_DOCS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "AGENT_HANDOFF.md")


@mcp.resource("file://robot-arm/agent-handoff")
def agent_handoff_docs() -> str:
    """Current project documentation: robot state, geometry, track_pen algorithm, calibration values.
    Always read this resource before operating the arm for the first time in a session."""
    with open(_DOCS_PATH, encoding="utf-8") as f:
        return f.read()


# ── MCP tools ─────────────────────────────────────────────────────────────────

@mcp.tool()
def status() -> str:
    """Get current arm status: mode, servo positions, uptime, last event, paused state."""
    return _call({"cmd": "status"})


@mcp.tool()
def move_delta(s1: int, s2: int, s3: int, s4: int, s5: int) -> str:
    """
    Move servos by delta angles (degrees).
    Positive = increase angle, negative = decrease.
    All joints are validated against hardware limits before any motion starts.
    s5 is the gripper: 85 = open (GRIPPER_OPEN), 135 = closed (GRIPPER_CLOSED).
    """
    return _call({"cmd": "move_delta", "d": [s1, s2, s3, s4, s5]})


@mcp.tool()
def gripper_set(angle: int) -> str:
    """
    Set gripper (servo S5) to a specific angle.
    Range: 85 (open / GRIPPER_OPEN) to 135 (closed / GRIPPER_CLOSED).
    """
    return _call({"cmd": "gripper_set", "angle": angle})


@mcp.tool()
def ultrasonic_read() -> str:
    """
    Read HC-SR04 distance sensor mounted on the gripper.
    Returns average of 3 readings in centimetres.
    """
    return _call({"cmd": "ultrasonic"})


@mcp.tool()
def preset_go(name: str) -> str:
    """
    Move arm smoothly to a named preset position.
    Available presets: home, reach_left, reach_center, reach_right, grab, release.
    """
    return _call({"cmd": "preset_go", "name": name})


@mcp.tool()
def mode_set(mode: str) -> str:
    """
    Set operating mode: 'manual' or 'auto'.
    Auto mode checks ultrasonic every 2 s and triggers grab if distance < 5 cm.
    """
    return _call({"cmd": "mode_set", "mode": mode})


@mcp.tool()
def vision_detect_pen() -> str:
    """
    Capture one frame from the MacBook webcam and detect a pen/marker using
    ArUco marker detection (ID=4 = pen target). Returns position (x, y) and
    full marker dict, or {detected: false} if marker not found.
    frame_width and frame_height are included so you can compute left/center/right.
    """
    result = detect_pen()
    log.log_event("vision_detect_pen", result)
    return json.dumps(result)


# ── Calibration helpers ─────────────────────────────────────────────────────────────────
_CALIB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "config", "aruco_calibration.json")

_LEARNING_PENDING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "learning_pending.json")
_LEARNING_MODEL_PATH   = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "learning_model.json")


def _load_calibration() -> dict | None:
    """Wczytuje config/aruco_calibration.json lub zwraca None."""
    try:
        with open(_CALIB_PATH) as f:
            return json.load(f)
    except Exception:
        return None


def _gripper_x_from_s2(s2: int, calib: dict, fw: int) -> int:
    """Interpoluje pozycję X szczypiec [px] z danych kalibracyjnych."""
    try:
        s2_pts = calib["gripper_curve"]["s2"]
        gx_pts = calib["gripper_curve"]["gripper_x"]
        if len(s2_pts) < 2:
            raise ValueError("za mało punktów")
        # Przeskaluj do bieżącej szerokości klatki
        cal_fw  = calib.get("frame_size", [fw, 720])[0]
        gx_pts  = [int(x * fw / cal_fw) for x in gx_pts]
        # Interpolacja liniowa
        for k in range(len(s2_pts)-1):
            if s2_pts[k] <= s2 <= s2_pts[k+1]:
                t = (s2 - s2_pts[k]) / (s2_pts[k+1] - s2_pts[k])
                return int(gx_pts[k] + t * (gx_pts[k+1] - gx_pts[k]))
        # Poza zakresem – klip
        return gx_pts[0] if s2 <= s2_pts[0] else gx_pts[-1]
    except Exception:
        return None  # fallback do oszacowania geometrycznego


# ── Camera geometry (PERMANENT – do not delete) ───────────────────────────────────────
# Camera is side-mounted, looking at the arm from the side.
# In the frame:
#   LEFT  (small x)  = arm base, joints S1/S2 (red markers), arm body
#   RIGHT (large x)  = space in front of arm, table, pen position
# As S2 increases (arm extends forward), the green dot moves RIGHT.
# The pen is therefore always to the RIGHT of the green dot until the
# gripper reaches it. False pen detections on the left are arm artefacts.
#
# Approach logic:
#   dx = pen_x − green_x
#   dx > +TOL  → pen still ahead  → extend S2
#   |dx| ≤ TOL  → aligned          → sonar confirms → GRAB
#   dx < −TOL  → overshot          → back off 1°, sonar check
# Sonar is NEVER used outside the alignment window.


@mcp.tool()
def track_pen(max_iterations: int = 200) -> str:
    """
    Grab a pen using PenTracker (background camera) + ultrasonic.

    Phase 0  – start PenTracker daemon thread.
    Phase 1  – move S1 to face the pen (vision), S2→TRACK_S2_START, S3→TRACK_S3_START.
    Phase 2  – sweep S2 from TRACK_S2_START → SCAN_S2_END (155°) in 1° steps.
               S3 = TRACK_S3_START + (S2_current - TRACK_S2_START) * TRACK_S3_RATE.
               Sonar checked each step (5 readings, take minimum, subtract offset).
               Trigger: SONAR_MIN ≤ effective_dist ≤ SONAR_MAX.
               Camera logged every 8 steps for diagnostics.
    Grab     – gripper_set(GRIPPER_CLOSED) IN PLACE, then preset home_hold.
    """
    import time

    # Scan parameters come from config/robot_config.py
    SONAR_MIN    = SONAR_MIN_CM
    SONAR_MAX    = SONAR_MAX_CM
    S2_END       = SCAN_S2_END
    TOL          = AIM_TOL_PX
    NO_PEN_LIMIT = 20

    log_entries: list[str] = []

    def _sonar_min(n: int = 5) -> float:
        vals = []
        for _ in range(n):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 0)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                vals.append(eff)
            time.sleep(0.03)
        return min(vals) if vals else 999.0

    def _grab_and_home(reason: str, dist: float) -> str:
        log_entries.append(f"GRAB: {reason} dist={dist:.1f}cm -> dip S3+{GRAB_S3_LOWER} then close gripper")
        # Tilt gripper down slightly so it grabs pen body, not just the tip
        _call({"cmd": "move_delta", "d": [0, 0, GRAB_S3_LOWER, 0, 0]})
        time.sleep(0.3)
        _call({"cmd": "gripper_set", "angle": GRIPPER_CLOSED})
        time.sleep(0.5)
        # -- Sonar confirmation: obiekt trzymany = krotki dystans na sonarze --
        # Marker #4 zostal na miejscu, ale jesli sonar czyta < SONAR_HELD_MAX_CM
        # to znaczy ze obiekt fizycznie jest miedzy szczypcami.
        SONAR_HELD_MAX_CM = 8.0
        sonar_vals_held = []
        for _ in range(5):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 999)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                sonar_vals_held.append(eff)
            time.sleep(0.04)
        sonar_held_cm = round(min(sonar_vals_held), 1) if sonar_vals_held else 999.0
        held_confirmed = sonar_held_cm <= SONAR_HELD_MAX_CM
        log_entries.append(
            "sonar post-grab: " + f"{sonar_held_cm:.1f}cm" +
            (" --> TRZYMAM" if held_confirmed else " --> brak obiektu w szczypcach?")
        )
        _call({"cmd": "preset_go", "name": "home_hold"})
        log_entries.append("returned to home_hold")
        return json.dumps({"ok": True, "grabbed": True, "stream": stream_url,
                           "held_confirmed": held_confirmed, "sonar_held_cm": sonar_held_cm,
                           "log": log_entries})

    # Phase 0: open gripper, start camera + stream
    global _mjpeg_server
    if _mjpeg_server is None:
        _mjpeg_server = MJPEGServer()
        _mjpeg_server.start()
    stream_url = f"http://localhost:{MJPEGServer.PORT}/"
    _call({"cmd": "gripper_set", "angle": GRIPPER_OPEN})
    tracker = PenTracker()
    cam_ok  = tracker.start(mjpeg=_mjpeg_server)
    log_entries.append(f"PenTracker: {cam_ok} | stream: {stream_url} | SONAR_MAX={SONAR_MAX}cm | TOL={TOL}px")
    time.sleep(0.5)

    # Phase 1: baseline reach position
    pos        = json.loads(_call({"cmd": "status"})).get("positions", [90, 100, 70, 90, 85])
    current_s2 = pos[1]
    current_s3 = pos[2]
    d2 = TRACK_S2_START - current_s2
    d3 = TRACK_S3_START - current_s3
    if d2 != 0 or d3 != 0:
        _call({"cmd": "move_delta", "d": [0, d2, d3, 0, 0]})
    current_s2 = TRACK_S2_START
    current_s3 = TRACK_S3_START
    time.sleep(1.0)
    log_entries.append(f"Phase 1 done: S2={current_s2} S3={current_s3}")

    # Phase 2: vision-guided approach
    no_pen_streak = 0

    for i in range(max_iterations):
        time.sleep(0.12)
        cst  = tracker.get_state()
        fw   = cst.get("frame_width", 1280)

        grip      = cst.get("gripper_tip") or {}
        red_blobs = cst.get("red_blobs", [])
        raw_green_x = grip["x"] if grip.get("detected") else None
        # Sanity-check: odrzuc tylko wykrycia przy samej lewej krawedzi (<5%),
        # ktore niemal na pewno sa artefaktem. Poprzedni prog 25% blokujwal
        # prawidlowe odczyty ID=3 gdy ramie bylo cofniete.
        green_valid = raw_green_x is not None and raw_green_x > int(fw * 0.05)
        green_x     = raw_green_x if green_valid else None

        # x_min from RED joint markers only (capped at 60 % frame width).
        arm_xs    = [b["x"] for b in red_blobs]
        arm_x_raw = max(arm_xs) if arm_xs else int(fw * 0.30)
        max_arm_x = min(arm_x_raw, int(fw * 0.60))

        pen_x    = cst.get("x")
        pen_conf = cst.get("confidence", 0)
        pen_valid = (
            cst.get("detected", False)
            and pen_x is not None
            and pen_x > max_arm_x + 40
            # ArUco: confidence is always 1.0 when marker found – no threshold needed
        )

        # ── Periodic sonar backup: when arm has extended below S2=70.
        #    Chwyt tylko gdy sonar blisko I gripper jest w przybliżeniu nad piórem.
        if current_s2 <= 70 and (i % 8 == 0):
            dist_backup = _sonar_min(3)
            log_entries.append(f"[{i}] backup-sonar S2={current_s2} dist={dist_backup:.1f}cm")
            if dist_backup <= SONAR_MAX:
                # Szybkie sprawdzenie wyrównania z kalibracją
                _calib_b = _load_calibration()
                cal_b = _gripper_x_from_s2(current_s2, _calib_b, fw) if _calib_b else None
                grip_b = cst.get("gripper_tip") or {}
                ref_b  = grip_b["x"] if grip_b.get("detected") else (cal_b if cal_b else int(fw * 0.5))
                dx_b   = (pen_x or 0) - ref_b
                log_entries.append(f"[{i}] backup-sonar dx_b={dx_b:+d} TOL={TOL}")
                if abs(dx_b) <= TOL * 2:  # 2×TOL dla backup – wymagamy przybliżonego wyrownania
                    tracker.stop()
                    return _grab_and_home(f"backup-sonar {dist_backup:.1f}cm dx={dx_b:+d}", dist_backup)

        if not pen_valid:
            no_pen_streak += 1
            log_entries.append(
                f"[{i}] S2={current_s2} | pen invalid: "
                f"x={pen_x} arm_max={max_arm_x} conf={pen_conf:.2f} "
                f"green_raw={raw_green_x} streak={no_pen_streak}"
            )
            if no_pen_streak > NO_PEN_LIMIT:
                tracker.stop()
                return json.dumps({"ok": False, "grabbed": False, "stream": stream_url, "log": log_entries,
                                   "reason": "pen not visible"})
            # S2 maleje – krok w kierunku S2_END (niższy kąt = wysił do przodu)
            if current_s2 > S2_END:
                s3_new = int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
                s3_new = max(10, min(180, s3_new))
                _call({"cmd": "move_delta", "d": [0, -1, s3_new - current_s3, 0, 0]})
                current_s2 -= 1
                current_s3 = s3_new
            continue

        no_pen_streak = 0
        # Estimate gripper x: prefer calibration data (ArUco ID=3 curve), else linear geometry.
        # Przy S2=TRACK_S2_START(155) gripper jest daleko (małe x), przy S2=S2_END(25) blisko (duże x).
        _calib = _load_calibration()
        cal_estimate = _gripper_x_from_s2(current_s2, _calib, fw) if _calib else None
        t = (TRACK_S2_START - current_s2) / max(1, TRACK_S2_START - S2_END)  # 0..1
        fallback_estimate = int(fw * 0.04 + t * fw * 0.81)  # 52px..1088px dla 1280
        green_estimate = cal_estimate if cal_estimate is not None else fallback_estimate
        green_ref = green_x if green_x is not None else green_estimate
        dx = pen_x - green_ref

        log_entries.append(
            f"[{i}] S2={current_s2} S3={current_s3} | "
            f"pen={pen_x} green={green_x}(raw={raw_green_x}) ref={green_ref} arm_max={max_arm_x} dx={dx:+d}"
        )
        log.log_event("track_step", {"i": i, "s2": current_s2, "dx": dx, "pen_x": pen_x})

        if dx > TOL:
            # Pióro nadal przed szczypcami – zmniejsz S2 (ramię wysuwa się)
            if current_s2 <= S2_END:
                dist = _sonar_min(5)
                tracker.stop()
                if dist <= SONAR_MAX and abs(dx) <= TOL * 2:
                    return _grab_and_home(f"end-of-range sonar {dist:.1f}cm", dist)
                return json.dumps({"ok": False, "grabbed": False, "stream": stream_url, "log": log_entries,
                                   "reason": f"max reach, pen ahead dx={dx}, sonar={dist:.1f}cm"})
            s3_new = int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
            s3_new = max(10, min(180, s3_new))
            _call({"cmd": "move_delta", "d": [0, -1, s3_new - current_s3, 0, 0]})
            current_s2 -= 1
            current_s3 = s3_new

        elif dx < -TOL:
            # Przestęrzelenie – zwiększ S2 (cofnij ramię)
            log_entries.append(f"[{i}] overshot dx={dx}, backing off")
            if current_s2 < TRACK_S2_START:
                s3_new = int(TRACK_S3_START + (current_s2 + 1 - TRACK_S2_START) * TRACK_S3_RATE)
                s3_new = max(10, min(180, s3_new))
                _call({"cmd": "move_delta", "d": [0, 1, s3_new - current_s3, 0, 0]})
                current_s2 += 1
                current_s3 = s3_new
                time.sleep(0.12)
            dist = _sonar_min(5)
            log_entries.append(f"[{i}] overshoot sonar={dist:.1f}cm")
            if SONAR_MIN <= dist <= SONAR_MAX:
                tracker.stop()
                return _grab_and_home(f"overshoot-correct sonar {dist:.1f}cm", dist)

        else:
            dist = _sonar_min(5)
            log_entries.append(f"[{i}] ALIGNED dx={dx:+d} -> sonar={dist:.1f}cm")
            if dist <= SONAR_MAX:
                tracker.stop()
                return _grab_and_home(f"aligned sonar {dist:.1f}cm", dist)
            if current_s2 > S2_END:
                s3_new = int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
                s3_new = max(10, min(180, s3_new))
                _call({"cmd": "move_delta", "d": [0, -1, s3_new - current_s3, 0, 0]})
                current_s2 -= 1
                current_s3 = s3_new

    tracker.stop()
    log_entries.append("max iterations reached")
    return json.dumps({"ok": False, "grabbed": False, "stream": stream_url, "log": log_entries})


# ── Learning helpers ──────────────────────────────────────────────────────────

def _load_learning_model() -> list:
    try:
        with open(_LEARNING_MODEL_PATH) as f:
            return json.load(f)
    except Exception:
        return []


def _save_learning_model(model: list) -> None:
    with open(_LEARNING_MODEL_PATH, "w") as f:
        json.dump(model, f, indent=2)


def _load_learning_pending() -> dict | None:
    try:
        with open(_LEARNING_PENDING_PATH) as f:
            return json.load(f)
    except Exception:
        return None


def _save_learning_pending(data: dict) -> None:
    with open(_LEARNING_PENDING_PATH, "w") as f:
        json.dump(data, f, indent=2)


def _clear_learning_pending() -> None:
    try:
        with open(_LEARNING_PENDING_PATH, "w") as f:
            json.dump({}, f)
    except Exception:
        pass


def _object_relative_to_base(markers: dict) -> dict | None:
    """Compute marker #4 and #3 position in camera-stable coordinates relative to marker #0.
    Uses pixel offsets normalized by marker #0 pixel_size → invariant to camera tilt.
    Returns {"object_rel_x", "object_rel_y", "gripper_rel_x", "gripper_rel_y"} (units = marker widths)
    or None if marker #0 not visible.
    """
    m0 = markers.get(0)
    if not m0:
        return None
    scale = m0.get("pixel_size", MARKER_SIZE_MM * 6.0)  # px/marker-width
    m3 = markers.get(3)
    m4 = markers.get(4)
    result: dict = {}
    if m4:
        result["object_rel_x"] = round((m4["x"] - m0["x"]) / scale, 4)
        result["object_rel_y"] = round((m4["y"] - m0["y"]) / scale, 4)
    if m3:
        result["gripper_rel_x"] = round((m3["x"] - m0["x"]) / scale, 4)
        result["gripper_rel_y"] = round((m3["y"] - m0["y"]) / scale, 4)
    return result or None


def _find_adaptive_start(model: list, obj_rel_x: float, obj_rel_y: float,
                         threshold: float = 0.3) -> dict | None:
    """K=1 nearest neighbour search in model for a lesson with similar object position.
    Returns lesson dict or None if no model data or too far.
    threshold: max distance in normalized marker-width units.
    """
    best, best_dist = None, float("inf")
    for lesson in model:
        ctx = lesson.get("context", {}).get("object_relation", {})
        lx = ctx.get("object_rel_x")
        ly = ctx.get("object_rel_y")
        if lx is None or ly is None:
            continue
        d = ((lx - obj_rel_x) ** 2 + (ly - obj_rel_y) ** 2) ** 0.5
        if d < best_dist:
            best_dist, best = d, lesson
    if best_dist <= threshold:
        return best
    return None


# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def track_object(max_iterations: int = 220) -> str:
    """
    Chwyta obiekt (znacznik #4) używając ArUco: #3 (gripper) + #4 (obiekt) + sonar.
    S1 statyczne = 90°.

    Algorytm v2 – 2026-02-27:
     • dx    = marker4_x − marker3_x  (>0 = obiekt dalej → zmniejszaj S2, wysuń ramię)
     • above = marker4_y − marker3_y  (>0 = gripper jest powyżej obiektu w obrazie)
     • scale = rozmiar pikseli znacznika #0 / MARKER_SIZE_MM  [px/mm]
       Niezmienny przy zmianie nachylenia kamery (znacznik #0 = punkt odniesienia).
     • TARGET = GRAB_TARGET_ABOVE_MM * scale  (~30 mm = 1 znacznik nad obiektem)
     • S2 steruje dx (zasięg), S3 steruje above (wysokość) niezależnie od S2.

    Chwyt trigger:  |dx| ≤ AIM_TOL_PX  AND  |above − TARGET| ≤ 40% TARGET.
    """
    import time
    import math

    TARGET_MM    = GRAB_TARGET_ABOVE_MM          # 30 mm
    TOL_X_PX     = AIM_TOL_PX                   # 30 px horizontal
    TOL_Y_FRAC   = 0.4                           # ±40% of target height
    LOST_LIMIT   = 12

    log_entries: list[str] = []
    object_relation_start: dict | None = None

    def _sonar_min(n: int = 5) -> float:
        vals = []
        for _ in range(n):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 0)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                vals.append(eff)
            time.sleep(0.03)
        return min(vals) if vals else 999.0

    def _grab_and_home(reason: str, above_cm: float, s2_final: int, s3_final: int,
                       s1_final: int, dx_px: int = 0, above_px: int = 0,
                       grab_scale: float = 0.0,
                       tvec3: list = None, tvec4: list = None) -> str:
        log_entries.append(
            f"GRAB: {reason} above={above_cm:.2f}cm "
            f"→ S3+{GRAB_S3_LOWER}° tilt-down then close gripper"
        )
        _call({"cmd": "move_delta", "d": [0, 0, GRAB_S3_LOWER, 0, 0]})
        time.sleep(0.3)
        _call({"cmd": "gripper_set", "angle": GRIPPER_CLOSED})
        time.sleep(0.5)
        # -- Sonar confirmation: held object = short distance --
        # Marker #4 stays in place; if sonar reads < threshold after grip,
        # the object is physically between the jaws.
        SONAR_HELD_MAX_CM = 8.0
        sonar_vals_held = []
        for _ in range(5):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 999)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                sonar_vals_held.append(eff)
            time.sleep(0.04)
        sonar_held_cm = round(min(sonar_vals_held), 1) if sonar_vals_held else 999.0
        held_confirmed = sonar_held_cm <= SONAR_HELD_MAX_CM
        log_entries.append(
            "sonar post-grab: " + f"{sonar_held_cm:.1f}cm" +
            (" --> TRZYMAM" if held_confirmed else " --> brak obiektu w szczypcach?")
        )
        _call({"cmd": "preset_go", "name": "home_hold"})
        log_entries.append("returned to home_hold")
        # -- Post-home sonar double-check: confirm object still held after moving to home --
        time.sleep(0.5)
        sonar_home_vals = []
        for _ in range(5):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 999)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                sonar_home_vals.append(eff)
            time.sleep(0.04)
        sonar_home_cm = round(min(sonar_home_vals), 1) if sonar_home_vals else 999.0
        held_home = sonar_home_cm <= SONAR_HELD_MAX_CM
        log_entries.append(
            "sonar @ home: " + f"{sonar_home_cm:.1f}cm" +
            (" --> wciaz TRZYMAM" if held_home else " --> UPUSCILEM")
        )
        # Pozycja wizji w chwili chwytu: dx i above_px to “wzorzec uciśku” —
        # dokładna pozycja m3 vs m4 gdy obiekt był między szczypcami.
        # tvec3/tvec4 dają pełną pozycję 3D (ważne gdy S1 ≠ 90°).
        grab_vision = {
            "dx_px":    dx_px,
            "above_px": above_px,
            "scale":    round(grab_scale, 3),
            "above_mm": round(above_px / grab_scale, 1) if grab_scale else None,
            "tvec3":    tvec3,
            "tvec4":    tvec4,
        }
        return json.dumps({
            "ok": True, "grabbed": True, "stream": stream_url,
            "s1_start": s1_start, "s2_start": s2_start, "s3_start": s3_start,
            "grab_s1": s1_final, "grab_s2": s2_final, "grab_s3": s3_final,
            "grab_vision": grab_vision,
            "held_confirmed": held_confirmed,
            "sonar_held_cm": sonar_held_cm,
            "sonar_home_cm": sonar_home_cm,
            "held_home": held_home,
            "context": {"object_relation": {"base_ref": object_relation_start}},
            "log": log_entries,
        })

    # ── Phase 0: init ────────────────────────────────────────────────────────
    global _mjpeg_server
    if _mjpeg_server is None:
        _mjpeg_server = MJPEGServer()
        _mjpeg_server.start()
    stream_url = f"http://localhost:{MJPEGServer.PORT}/"
    _call({"cmd": "gripper_set", "angle": GRIPPER_OPEN})
    tracker = PenTracker()
    cam_ok  = tracker.start(mjpeg=_mjpeg_server)
    log_entries.append(
        f"PenTracker: {cam_ok} | stream: {stream_url}")
    time.sleep(0.5)

    # ── Phase 1: move to starting position ───────────────────────────────────
    pos = json.loads(_call({"cmd": "status"})).get("positions", [90, 90, 60, 90, 85])
    current_s1, current_s2, current_s3 = int(pos[0]), int(pos[1]), int(pos[2])

    # Adaptive start: if model has a lesson near current object position, use grab_s2-5
    s2_init = TRACK_S2_START
    snap_state = tracker.get_state()
    snap_markers = snap_state.get("markers", {})
    obj_rel = _object_relative_to_base(snap_markers)
    if obj_rel and "object_rel_x" in obj_rel:
        model = _load_learning_model()
        hint = _find_adaptive_start(
            model, obj_rel["object_rel_x"], obj_rel["object_rel_y"])
        if hint:
            s2_init = max(TRACK_S2_START, hint.get("grab_s2", TRACK_S2_START) + 8)
            log_entries.append(
                f"Adaptive start from model: S2_init={s2_init} "
                f"(lesson from {hint.get('ts', '?')})")

    d1 = 90 - current_s1
    d2 = s2_init - current_s2
    d3 = TRACK_S3_START - current_s3
    if d1 != 0 or d2 != 0 or d3 != 0:
        _call({"cmd": "move_delta", "d": [d1, d2, d3, 0, 0]})
    current_s1, current_s2, current_s3 = 90, s2_init, TRACK_S3_START
    time.sleep(1.0)
    s1_start, s2_start, s3_start = current_s1, current_s2, current_s3
    log_entries.append(
        f"start: S1={current_s1} S2={current_s2} S3={current_s3} source={'adaptive' if s2_init!=TRACK_S2_START else 'default'}")

    # ── Phase 2: vision-guided approach ──────────────────────────────────────
    lost_streak   = 0
    s3_correction = 0               # cumulative independent S3 height correction

    for i in range(max_iterations):
        time.sleep(0.12)
        cst     = tracker.get_state()
        markers = cst.get("markers", {})
        m3 = markers.get(3)   # gripper
        m4 = markers.get(4)   # object

        if not m3 or not m4:
            lost_streak += 1
            log_entries.append(
                f"[{i}] object/gripper not visible, recovery lost_streak={lost_streak}")
            if lost_streak > LOST_LIMIT:
                tracker.stop()
                return json.dumps({
                    "ok": False, "grabbed": False, "stream": stream_url,
                    "s1_start": s1_start, "s2_start": s2_start, "s3_start": s3_start,
                    "log": log_entries, "reason": "object/gripper markers not visible",
                })
            # Recovery: extend one step only in early phase (S2 still high)
            # (S1 fixed at 90°)
            # When S2 <= 60 (fine approach / near floor), freeze and wait for vision
            if current_s2 > SCAN_S2_END and current_s2 > 60:
                s3_traj = int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
                s3_traj = max(5, min(175, s3_traj + s3_correction))
                _call({"cmd": "move_delta", "d": [0, -1, s3_traj - current_s3, 0, 0]})
                current_s2 -= 1; current_s3 = s3_traj
            continue

        lost_streak = 0

        # ── Snapshot object position relative to base (first valid frame) ────
        if object_relation_start is None:
            object_relation_start = _object_relative_to_base(markers)

        # ── Compute scale: px/mm from marker #0 (camera-tilt-stable reference) ─
        m0 = markers.get(0)
        if m0 and m0.get("pixel_size", 0) > 5:
            scale = m0["pixel_size"] / MARKER_SIZE_MM          # px/mm
        elif m4.get("pixel_size", 0) > 5:
            scale = m4["pixel_size"] / MARKER_SIZE_MM
        else:
            scale = 6.0  # fallback ~6 px/mm at typical camera distance

        target_above_px = TARGET_MM * scale
        tol_y_px        = max(8, target_above_px * TOL_Y_FRAC)

        # ── Primary measurements ──────────────────────────────────────────────
        dx    = m4["x"] - m3["x"]          # +ve = object ahead, need extend
        above = m4["y"] - m3["y"]          # +ve = gripper is above object ✓
        above_cm = above / (scale * 10.0)

        log_entries.append(
            f"[{i}] S1={current_s1} S2={current_s2} S3={current_s3} "
            f"dx={dx:+d}px dy={above:+d}px above={above_cm:.2f}cm "
            f"[target={TARGET_MM/10:.1f}cm tol_y={tol_y_px:.0f}px scale={scale:.1f}]")
        log.log_event("track_step",
                      {"i": i, "s1": current_s1, "s2": current_s2, "s3": current_s3,
                       "dx": dx, "above_px": int(above), "above_cm": round(above_cm, 2)})

        # ── Grab check ────────────────────────────────────────────────────────
        if abs(dx) <= TOL_X_PX and abs(above - target_above_px) <= tol_y_px:
            tracker.stop()
            return _grab_and_home(
                f"aligned dx={dx:+d} above={above_cm:.2f}cm",
                above_cm, current_s2, current_s3, current_s1,
                dx_px=dx, above_px=int(above), grab_scale=scale,
                tvec3=m3.get("tvec"), tvec4=m4.get("tvec"))

        # ── S2 control (reach / horizontal) ──────────────────────────────────
        if dx > TOL_X_PX:
            # Object still ahead → extend arm (decrease S2)
            if current_s2 <= SCAN_S2_END:
                dist = _sonar_min(5)
                tracker.stop()
                if dist <= SONAR_MAX_CM and abs(above - target_above_px) <= tol_y_px * 2:
                    return _grab_and_home(
                        f"end-of-range sonar {dist:.1f}cm", above_cm,
                        current_s2, current_s3, current_s1,
                        dx_px=dx, above_px=int(above), grab_scale=scale,
                        tvec3=m3.get("tvec"), tvec4=m4.get("tvec"))
                return json.dumps({
                    "ok": False, "grabbed": False, "stream": stream_url,
                    "s1_start": s1_start, "s2_start": s2_start, "s3_start": s3_start,
                    "log": log_entries,
                    "reason": f"max reach dx={dx:+d} sonar={dist:.1f}cm",
                })
            s3_traj = int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
            s3_traj = max(5, min(175, s3_traj + s3_correction))
            _call({"cmd": "move_delta", "d": [0, -1, s3_traj - current_s3, 0, 0]})
            current_s2 -= 1; current_s3 = s3_traj

        elif dx < -TOL_X_PX:
            # Overshot → retract (increase S2)
            log_entries.append(f"[{i}] overshot dx={dx:+d}, backing off S2")
            if current_s2 < TRACK_S2_START:
                s3_traj = int(TRACK_S3_START + (current_s2 + 1 - TRACK_S2_START) * TRACK_S3_RATE)
                s3_traj = max(5, min(175, s3_traj + s3_correction))
                _call({"cmd": "move_delta", "d": [0, 1, s3_traj - current_s3, 0, 0]})
                current_s2 += 1; current_s3 = s3_traj
                time.sleep(0.12)
            dist = _sonar_min(5)
            log_entries.append(f"[{i}] overshoot sonar={dist:.1f}cm")
            if SONAR_MIN_CM <= dist <= SONAR_MAX_CM and abs(above - target_above_px) <= tol_y_px * 2:
                tracker.stop()
                return _grab_and_home(
                    f"overshoot-correct sonar {dist:.1f}cm", above_cm,
                    current_s2, current_s3, current_s1,
                    dx_px=dx, above_px=int(above), grab_scale=scale,
                    tvec3=m3.get("tvec"), tvec4=m4.get("tvec"))

        else:
            # dx aligned → adjust S3 for correct height (independent of trajectory)
            # VERIFIED from log: S3+ moves gripper UP in camera frame (above_px grows),
            # S3- moves gripper DOWN (above_px shrinks). Corrections are:
            #   above too large  → S3-1 (lower gripper toward object)
            #   above too small  → S3+1 (raise gripper away from object)
            if above > target_above_px + tol_y_px:
                # Gripper too far above object → lower it.
                # Priority: S3-1; if S3 at floor, extend S2 geometrically (arm
                # going more forward also lowers gripper in 3-D space).
                if current_s3 > 5:
                    _call({"cmd": "move_delta", "d": [0, 0, -1, 0, 0]})
                    current_s3 -= 1; s3_correction -= 1
                    log_entries.append(
                        f"[{i}] S3-1 lower gripper above_px={above:.0f} > target={target_above_px:.0f}")
                elif current_s2 > SCAN_S2_END:
                    next_s2 = current_s2 - 1
                    if next_s2 < GRAB_S2_FLOOR_MIN:
                        # Dead-zone limit — only grab if gripper is close enough to object
                        if above_cm <= 8.0:
                            # Grab IN PLACE — no S2/S3 adjustment to avoid jumping away from object
                            log_entries.append(
                                f"[{i}] S2@floor-min({GRAB_S2_FLOOR_MIN}) — grab in place s2={current_s2} above={above_cm:.2f}cm")
                            tracker.stop()
                            return _grab_and_home(
                                f"floor-min in-place s2={current_s2}", above_cm,
                                current_s2, current_s3, current_s1,
                                dx_px=dx, above_px=int(above), grab_scale=scale,
                                tvec3=m3.get("tvec"), tvec4=m4.get("tvec"))
                        else:
                            log_entries.append(
                                f"[{i}] S2@floor-min({GRAB_S2_FLOOR_MIN}) SKIPPED — above={above_cm:.2f}cm > 8.0cm, too high to grab")
                    # S3 exhausted at floor — extend arm to lower geometrically
                    s3_floor = max(5, min(175,
                        int(TRACK_S3_START + (current_s2 - 1 - TRACK_S2_START) * TRACK_S3_RATE)
                        + s3_correction))
                    _call({"cmd": "move_delta", "d": [0, -1, s3_floor - current_s3, 0, 0]})
                    current_s2 -= 1; current_s3 = s3_floor
                    log_entries.append(
                        f"[{i}] S3@floor→S2-1 lower arm s2={current_s2} above_px={above:.0f} > target={target_above_px:.0f}")
                else:
                    log_entries.append(
                        f"[{i}] STUCK S3+S2 both at limit above_px={above:.0f} target={target_above_px:.0f}")
            elif above < target_above_px - tol_y_px:
                # Gripper not high enough above object → raise it → S3+1
                if current_s3 < 130:
                    _call({"cmd": "move_delta", "d": [0, 0, 1, 0, 0]})
                    current_s3 += 1; s3_correction += 1
                    log_entries.append(
                        f"[{i}] S3+1 raise gripper above_px={above:.0f} < target={target_above_px:.0f}")
            else:
                # Height OK, sonar fallback confirmation
                dist = _sonar_min(5)
                log_entries.append(
                    f"[{i}] ALIGNED dx={dx:+d} above={above_cm:.2f}cm sonar={dist:.1f}cm")
                if dist <= SONAR_MAX_CM:
                    tracker.stop()
                    return _grab_and_home(
                        f"sonar-confirm {dist:.1f}cm", above_cm,
                        current_s2, current_s3, current_s1,
                        dx_px=dx, above_px=int(above), grab_scale=scale,
                        tvec3=m3.get("tvec"), tvec4=m4.get("tvec"))

    tracker.stop()
    log_entries.append("max iterations reached")
    return json.dumps({
        "ok": False, "grabbed": False, "stream": stream_url,
        "s1_start": s1_start, "s2_start": s2_start, "s3_start": s3_start,
        "log": log_entries, "reason": "max iterations reached",
    })


# ── Radar scan — zarchiwizowane, patrz _archive/radar_and_s1_3d/ ─────────────
# (usunięte 2026-02-27, kod dostępny w _archive/radar_and_s1_3d/code_snippets.py)

# ── Learning system ───────────────────────────────────────────────────────────

def _arm_scan_radar_archived_stub() -> None:  # noqa: dead code — see _archive/radar_and_s1_3d/
    pass


@mcp.tool()
def grab_object() -> str:
    """
    Złap obiekt — tryb „produkcyjny" (bez uczenia).

    Używa modelu wyuczonego przez duży LLM (learning_lesson_run/confirm) do
    optymalizacji startowej pozycji S2, następnie wykonuje pełną sekwencję
    chwytania: podejście wizyjne → chwyt → powrót home → potwierdzenie sonarem.

    Nie wymaga learning_lesson_confirm() po zakończeniu.
    Obiekt musi stać prosto przed ramieniem (S1=90°), ~20-30cm, marker #4 widoczny.

    Zwraca: {ok, grabbed, held_home, sonar_home_cm, model_size, message}
    """
    model = _load_learning_model()
    model_size = len(model)

    raw = json.loads(track_object())

    grabbed   = bool(raw.get("grabbed"))
    held_home = bool(raw.get("held_home"))
    sonar_cm  = raw.get("sonar_home_cm")

    if held_home:
        msg = "Obiekt złapany i trzymany w pozycji home. ✓"
    elif grabbed:
        msg = "Chwyciłem, ale obiekt wypadł w drodze do home."
    else:
        reason = raw.get("reason", "nieznany powód")
        msg = f"Nie udało się złapać obiektu ({reason})."

    log.log_event("grab_object", {"grabbed": grabbed, "held_home": held_home,
                                  "sonar_home_cm": sonar_cm})

    return json.dumps({
        "ok": held_home,
        "grabbed": grabbed,
        "held_home": held_home,
        "sonar_home_cm": sonar_cm,
        "model_size": model_size,
        "message": msg,
    })


# ── Learning system ───────────────────────────────────────────────────────────

@mcp.tool()
def learning_lesson_run() -> str:
    """
    Jedna „lekcja" nauki chwytania obiektu.

    Uruchamia track_object, zapisuje wynik jako oczekujący na potwierdzenie.
    Po zakończeniu LLM MUSI wywołać learning_lesson_confirm(success, feedback)
    żeby zapisać wynik do modelu.

    Zwraca run_result + pytanie do kliknięcia:
      "Czy udało się podnieść obiekt?"
    (też można wpisać własny feedback, np. 'ramię wychyliło S3 za mocno w górę')
    """
    import time

    run_result = json.loads(track_object())

    # Snapshot object/gripper relationship at start (from run_result context)
    context = run_result.get("context", {})
    obj_rel  = context.get("object_relation", {}).get("base_ref") or {}

    pending = {
        "ts": time.time(),
        "run_result": run_result,
        "context": {
            "object_relation": obj_rel,
            "timestamp": None,
        },
        "needs_user_confirmation": True,
        "question": "Czy udało się podnieść obiekt?",
        "allow_feedback": True,
        "feedback_hint": (
            "Opcjonalny opis, np.: "
            "'nie udało się — ramię przed chwytaniem wychyliło S3 za mocno w górę' "
            "lub 'udało się, ale chwyciło za końcówkę, nie za trzon'."
        ),
    }
    _save_learning_pending(pending)
    log.log_event("learning_lesson_run", {
        "grabbed": run_result.get("grabbed"), "ok": run_result.get("ok")})

    return json.dumps({
        "run_result": run_result,
        "question": "Czy udało się podnieść obiekt?",
        "allow_feedback": True,
        "feedback_hint": pending["feedback_hint"],
        "next_step": "Wywołaj learning_lesson_confirm(success=True/False, feedback='...')",
    })


@mcp.tool()
def learning_lesson_confirm(success: bool, feedback: str = "") -> str:
    """
    Potwierdź wynik ostatniej lekcji (po learning_lesson_run).

    success  – True jeśli obiekt został podniesiony, False w przeciwnym razie.
    feedback – opcjonalny opis tego co poszło dobrze lub źle, np.:
               'ramię było dobrze ustawione ale S3 podskoczyło przed chwytaniem'.

    Tylko udane próby (success=True) trafiają do modelu uczenia się.
    Nieudane są logowane z feedbackiem ale nie wpływają na algorytm.
    """
    import time

    pending = _load_learning_pending()
    if not pending or not pending.get("needs_user_confirmation"):
        return json.dumps({"ok": False, "reason": "brak oczekującej lekcji"})

    run_result = pending.get("run_result", {})
    lesson = {
        "ts": pending["ts"],
        "confirmed_at": time.time(),
        "success": success,
        "feedback": feedback,
        "grabbed": run_result.get("grabbed"),
        "s1_start": run_result.get("s1_start"),
        "s2_start": run_result.get("s2_start"),
        "s3_start": run_result.get("s3_start"),
        "grab_s1":          run_result.get("grab_s1"),
        "grab_s2":          run_result.get("grab_s2"),
        "grab_s3":          run_result.get("grab_s3"),
        "grab_vision":      run_result.get("grab_vision"),   # dx_px, above_px, scale, tvec3, tvec4
        "held_confirmed":   run_result.get("held_confirmed"),  # sonar potwierdzenie chwytu
        "sonar_held_cm":    run_result.get("sonar_held_cm"),
        "context":          pending.get("context", {}),
    }

    if success:
        model = _load_learning_model()
        model.append(lesson)
        _save_learning_model(model)
        msg = f"Lekcja zapisana do modelu (razem {len(model)} udanych)."
    else:
        msg = (f"Lekcja zalogowana jako nieudana (feedback: '{feedback}') — "
               "nie trafia do modelu.")

    _clear_learning_pending()
    log.log_event("learning_lesson_confirm", {"success": success, "feedback": feedback})

    return json.dumps({
        "ok": True, "success": success, "feedback": feedback,
        "message": msg,
        "model_size": len(_load_learning_model()),
    })


@mcp.tool()
def learning_lesson_pending() -> str:
    """
    Sprawdź czy jest oczekująca lekcja do potwierdzenia.

    Zwraca: {pending: true/false, question, allow_feedback, feedback_hint}
    Jeśli pending=true, wywołaj learning_lesson_confirm(success, feedback).
    """
    data = _load_learning_pending()
    if data and data.get("needs_user_confirmation"):
        return json.dumps({
            "pending": True,
            "question": data.get("question"),
            "allow_feedback": data.get("allow_feedback", True),
            "feedback_hint": data.get("feedback_hint", ""),
            "grabbed": data.get("run_result", {}).get("grabbed"),
        })
    return json.dumps({"pending": False})


@mcp.tool()
def learning_reset() -> str:
    """
    Resetuje CAŁĄ naukę od zera: czyści model i oczekującą lekcję.
    Każda kolejna próba track_object / learning_lesson_run startuje od domyślnych parametrów.
    """
    import time
    _clear_learning_pending()
    with open(_LEARNING_MODEL_PATH, "w") as f:
        json.dump([], f)
    log.log_event("learning_reset", {"ts": time.time()})
    return json.dumps({
        "ok": True,
        "message": "Nauka zresetowana. Model wyczyszczony, oczekująca lekcja usunięta.",
    })


@mcp.tool()
def vision_stream_start() -> str:
    """
    Start the live MJPEG camera stream (annotated with object + marker overlays).
    Returns the URL to open in a browser: http://localhost:5800/
    The stream stays active until vision_stream_stop() is called.
    PenTracker runs in the background and pushes frames to the server.
    """
    global _mjpeg_server
    import time

    if _mjpeg_server is not None:
        return json.dumps({"ok": True, "url": f"http://localhost:{MJPEGServer.PORT}/", "note": "already running"})

    _mjpeg_server = MJPEGServer()
    url = _mjpeg_server.start()

    # Spin up a PenTracker so frames start flowing immediately
    _tracker_for_stream = PenTracker()
    _tracker_for_stream.start(mjpeg=_mjpeg_server)
    # Store on server object so we can stop it later
    _mjpeg_server._preview_tracker = _tracker_for_stream  # type: ignore[attr-defined]

    log.log_event("vision_stream_start", {"url": url})
    return json.dumps({"ok": True, "url": url})


@mcp.tool()
def vision_stream_stop() -> str:
    """
    Stop the MJPEG camera stream started by vision_stream_start().
    """
    global _mjpeg_server
    if _mjpeg_server is None:
        return json.dumps({"ok": False, "note": "not running"})
    tracker = getattr(_mjpeg_server, "_preview_tracker", None)
    if tracker is not None:
        tracker.stop()
    _mjpeg_server.stop()
    _mjpeg_server = None
    log.log_event("vision_stream_stop", {})
    return json.dumps({"ok": True})


@mcp.tool()
def arm_geometry_scan() -> str:
    """
    Sweep the arm through its full reach range and record sonar + camera at each step.
    Useful for building a distance profile before attempting a grab.

    Phase 1 – reach_center (S2=100, S3=70).
    Phase 2 – step S2 from 100 → 155 in 5° increments (S3 mirrors 70 → 130).
    At each position: 3 sonar readings (min), camera pen detection state.
    Returns a list of {s2, s3, sonar_cm, pen_detected, pen_x, pen_conf}.
    Arm is returned to reach_center after scan.
    """
    import time

    S2_START, S2_END = SCAN_S2_START, SCAN_S2_END
    S3_START, S3_END = SCAN_S3_START, SCAN_S3_END
    STEP = 5

    scan_log: list[str] = []
    table: list[dict] = []

    tracker = PenTracker()
    cam_ok = tracker.start(mjpeg=_mjpeg_server)
    scan_log.append(f"PenTracker: {cam_ok}")
    time.sleep(0.4)

    scan_log.append("Moving to reach_center")
    _call({"cmd": "preset_go", "name": "reach_center"})
    time.sleep(0.8)

    current_s2, current_s3 = S2_START, S3_START

    for s2_target in range(S2_START, S2_END + 1, STEP):
        # Move to target; S3 increases as S2 increases (gripper tips down)
        d2 = s2_target - current_s2
        s3_target = min(S3_END, S3_START + (s2_target - S2_START))
        d3 = s3_target - current_s3
        if d2 != 0 or d3 != 0:
            _call({"cmd": "move_delta", "d": [0, d2, d3, 0, 0]})
            current_s2, current_s3 = s2_target, s3_target
            time.sleep(0.3)

        # Sonar (3 readings, take min valid)
        vals = []
        for _ in range(3):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 0)
            effective = r - SONAR_OFFSET_CM  # sonar mounted 3.5 cm behind gripper tip
            if effective > 0:
                vals.append(effective)
            time.sleep(0.03)
        sonar = min(vals) if vals else 0.0

        # Camera
        time.sleep(0.1)
        cst = tracker.get_state()
        detected = cst.get("detected", False)
        pen_x    = cst.get("x") if detected else None
        pen_conf = round(cst.get("confidence", 0.0), 2) if detected else 0.0

        row = {
            "s2": current_s2, "s3": current_s3,
            "sonar_cm": round(sonar, 1),
            "pen_detected": detected,
            "pen_x": pen_x,
            "pen_conf": pen_conf,
        }
        table.append(row)
        scan_log.append(
            f"S2={current_s2} S3={current_s3} sonar={sonar:.1f}cm "
            f"pen={'YES' if detected else 'no'} x={pen_x} conf={pen_conf}"
        )
        log.log_event("arm_geometry_scan_step", row)

    tracker.stop()
    scan_log.append("Returning to reach_center")
    _call({"cmd": "preset_go", "name": "reach_center"})

    return json.dumps({"ok": True, "scan": table, "log": scan_log})


@mcp.tool()
def session_log_get() -> str:
    """Return the last 10 logged tool calls with timestamps and results."""
    return json.dumps(log.get_last(10))


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # Auto-start vision stream so the user can always monitor what the camera sees.
    # Open http://localhost:5800/ in a browser or VS Code Simple Browser.
    _mjpeg_server = MJPEGServer()
    _mjpeg_server.start()
    _preview_tracker = PenTracker()
    _preview_tracker.start(mjpeg=_mjpeg_server)
    _mjpeg_server._preview_tracker = _preview_tracker  # type: ignore[attr-defined]
    print(f"[robot-arm] Vision stream live: http://localhost:{MJPEG_PORT}/", file=sys.stderr)
    mcp.run()   # stdio transport – consumed by VS Code via mcp.json
