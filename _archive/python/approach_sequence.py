"""╬ ARCHIWUM – stary skrypt kalibracyjny (era HSV, przed 25.02.2026) ╝

Cel: przesuwał ramię z reach_center do zapisanej pozycji chwytu,
     robiac migawkę kamerą na każdym kroku — do ręcznego strojenia geometrii.

Dlaczego w archiwum:
    Zastąpiony przez python/tools/calibrate.py (ArUco-based, 25.02.2026).
    Nowa kalibracja automatycznie wykrywa pozycję grippera z markerów ID=3/ID=4,
    nie wymaga ręcznego wyboru dobrej klatki.

Original target: S1=96, S2=135, S3=20, S4=90, S5=80 (pozycja chwytu ze starej kalibracji HSV)
"""

import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from serial_bridge import SerialBridge
import cv2

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR    = os.path.join(SCRIPT_DIR, "calibration_snapshots")
POSITIONS_F = os.path.join(SCRIPT_DIR, "calibration_positions.jsonl")
os.makedirs(SNAP_DIR, exist_ok=True)

# ── Connect ────────────────────────────────────────────────────────────────
print("Connecting to Arduino…", end=" ", flush=True)
bridge = SerialBridge()
print("OK")

def send(cmd):
    return bridge.send_command(cmd)

def get_positions():
    r = send({"cmd": "status"})
    return list(r.get("positions", [90, 100, 70, 70, 80]))

def capture_and_save(label: str, positions: list):
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    ok, frame = cap.read()
    cap.release()
    path = os.path.join(SNAP_DIR, f"{label}.jpg")
    if ok:
        cv2.imwrite(path, frame)
        print(f"    📷  {label}.jpg")
    else:
        print("    ⚠️  camera failed")
    with open(POSITIONS_F, "a") as f:
        f.write(json.dumps({
            "label": label,
            "positions": positions,
            "s1": positions[0], "s2": positions[1],
            "s3": positions[2], "s4": positions[3], "s5": positions[4],
        }) + "\n")

# ── Sequence definition ────────────────────────────────────────────────────
# Start  (reach_center): [90, 100, 70, 70, 80]
# Target (pen in reach): [96, 135, 20, 90, 80]
START  = [90, 100, 70, 70, 80]
TARGET = [96, 135, 20, 90, 80]
N_STEPS = 10   # number of intermediate positions (including target)

def interpolate(start, target, t):
    """t in [0..1] → rounded int servo values."""
    return [round(start[i] + (target[i] - start[i]) * t) for i in range(5)]

# ── Main ───────────────────────────────────────────────────────────────────
print("\n========================================")
print("  Approach Sequence  (start → pen pos)")
print("========================================")
print(f"Start : S1={START[0]} S2={START[1]} S3={START[2]} S4={START[3]}")
print(f"Target: S1={TARGET[0]} S2={TARGET[1]} S3={TARGET[2]} S4={TARGET[3]}")
print(f"Steps : {N_STEPS}")
print()

# Step 0: go to reach_center preset
print("→  Going to reach_center…")
send({"cmd": "preset_go", "name": "reach_center"})
time.sleep(1.0)

# Capture start
pos = get_positions()
print(f"Step 0  (start)  : {pos}")
capture_and_save("approach_step_00_start", pos)

# Interpolate and move
current = list(get_positions())
for step in range(1, N_STEPS + 1):
    t = step / N_STEPS
    waypoint = interpolate(START, TARGET, t)

    deltas = [waypoint[i] - current[i] for i in range(5)]
    print(f"\nStep {step:02d}  (t={t:.1f})  target {waypoint}  deltas {deltas}")

    if any(d != 0 for d in deltas):
        send({"cmd": "move_delta", "d": deltas})
        current = waypoint
        time.sleep(0.5)

    pos = get_positions()
    print(f"         actual   : {pos}")
    label = f"approach_step_{step:02d}_S2{pos[1]}_S3{pos[2]}"
    capture_and_save(label, pos)

print("\n========================================")
print("  Done!  Arrived at target position.")
print(f"  S1={current[0]}  S2={current[1]}  S3={current[2]}  S4={current[3]}")
print("  Snapshots saved in calibration_snapshots/")
print("  Positions appended to calibration_positions.jsonl")
print()
input("Press Enter to return to HOME (or Ctrl+C to leave in place)…")
send({"cmd": "preset_go", "name": "home"})
print("→ home")
