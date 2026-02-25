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
                    GRAB_S3_LOWER)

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
        time.sleep(0.4)
        _call({"cmd": "preset_go", "name": "home_hold"})
        log_entries.append("returned to home_hold")
        return json.dumps({"ok": True, "grabbed": True, "stream": stream_url, "log": log_entries})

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


@mcp.tool()
def vision_stream_start() -> str:
    """
    Start the live MJPEG camera stream (annotated with pen + red-marker overlays).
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
