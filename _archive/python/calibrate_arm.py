"""╬ ARCHIWUM – stary interaktywny kalibracyjny (era HSV, przed 25.02.2026) ╝

Cel: ręczne ustawianie serwa krok po kroku + migawka kamery + zapis kątów
     do calibration_positions.jsonl. Użytkownik wybiera dobre pozycje Enterem.

Dlaczego w archiwum:
    Zastąpiony przez python/tools/calibrate.py (ArUco-based, 25.02.2026).
    Nowa wersja automatyzuje wykrywanie pozycji przez marker ID=3 (gripper)
    bez ręcznego wyboru klatki i bez HSV.
"""

import sys
import os
import json
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from serial_bridge import SerialBridge
import cv2

# ── Output directories ─────────────────────────────────────────────────────
SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR    = os.path.join(SCRIPT_DIR, "calibration_snapshots")
POSITIONS_F = os.path.join(SCRIPT_DIR, "calibration_positions.jsonl")

os.makedirs(SNAP_DIR, exist_ok=True)

SERVO_NAMES = ["S1 (base yaw)", "S2 (shoulder)", "S3 (elbow)", "S4 (wrist)", "S5 (gripper)"]

# ── Serial bridge ──────────────────────────────────────────────────────────
print("Connecting to Arduino…", end=" ", flush=True)
bridge = SerialBridge()
print("OK")


def send(cmd: dict) -> dict:
    return bridge.send_command(cmd)


def get_positions() -> list[int]:
    r = send({"cmd": "status"})
    return r.get("positions", [90, 100, 70, 70, 80])


# ── Camera ─────────────────────────────────────────────────────────────────
def capture_frame():
    """Capture one frame from webcam (index 0). Returns (ok, frame)."""
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    ok, frame = cap.read()
    cap.release()
    return ok, frame


def save_snapshot(positions: list[int], label: str):
    """Take webcam photo + append positions to JSONL. Prints confirmation."""
    ok, frame = capture_frame()
    img_path = os.path.join(SNAP_DIR, f"{label}.jpg")
    if ok:
        cv2.imwrite(img_path, frame)
        print(f"    📷  Snapshot → {os.path.relpath(img_path, SCRIPT_DIR)}")
    else:
        print("    ⚠️  Camera capture failed (no image saved)")

    entry = {
        "label":     label,
        "positions": positions,
        "s1": positions[0], "s2": positions[1],
        "s3": positions[2], "s4": positions[3], "s5": positions[4],
    }
    with open(POSITIONS_F, "a") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"    💾  Saved  S1={positions[0]}  S2={positions[1]}  S3={positions[2]}"
          f"  S4={positions[3]}  S5={positions[4]}")


# ── Sweep ──────────────────────────────────────────────────────────────────
def sweep_servo(idx: int, start: int, end: int, step: int, label_prefix: str):
    """
    Moves servo[idx] from start→end in steps.
    At each step: prints position, waits for user.
      Enter   → capture snapshot + save
      s       → skip (move on without saving)
      q       → exit sweep early
      +       → repeat + one extra step forward
      -       → step back
    """
    name   = SERVO_NAMES[idx]
    pos    = get_positions()
    target = start
    capture_count = 0

    print(f"\n{'─'*60}")
    print(f"Sweep  {name}  {start}°→{end}°  (step {step}°)")
    print("Controls:  Enter=capture   s=skip   q=quit   +=fwd   -=back")
    print(f"{'─'*60}")

    while True:
        # Clamp to hardware limits
        target = max(20, min(160, target))

        # Build delta array
        deltas = [0, 0, 0, 0, 0]
        deltas[idx] = target - pos[idx]
        if deltas[idx] != 0:
            send({"cmd": "move_delta", "d": deltas})
            pos[idx] = target
            time.sleep(0.35)

        pos_fresh = get_positions()
        print(f"\n  {name} = {target}°   |   all: {pos_fresh}")

        raw = input("  [Enter/s/q/+/-]: ").strip().lower()

        if raw == "q":
            print("  Sweep ended.")
            break
        elif raw == "" :
            # Capture
            capture_count += 1
            lbl = f"{label_prefix}_{target:03d}deg_{capture_count:02d}"
            save_snapshot(pos_fresh, lbl)

        elif raw == "+":
            target += step
            continue   # don't auto-advance below
        elif raw == "-":
            target -= step
            continue
        # 's' or anything else → just advance

        # Auto-advance
        target += step
        if step > 0 and target > end:
            print(f"  End of sweep range ({end}°).")
            break
        if step < 0 and target < end:
            print(f"  End of sweep range ({end}°).")
            break


# ── Main menu ──────────────────────────────────────────────────────────────
def main():
    print("\n========================================")
    print("  Robot Arm  –  Calibration Tool")
    print("========================================")
    print(f"Saving positions → {os.path.relpath(POSITIONS_F, SCRIPT_DIR)}")
    print(f"Saving snapshots → {os.path.relpath(SNAP_DIR,    SCRIPT_DIR)}/")

    sweep_menu = [
        # (display name,         servo_idx, start, end, step, label_prefix)
        ("Sweep S1  base yaw   60→140°",  0,  60, 140,   6, "S1_sweep"),
        ("Sweep S1  base yaw  140→60°",   0, 140,  60,  -6, "S1_sweep_rev"),
        ("Sweep S2  shoulder  100→20°",   1, 100,  20,  -5, "S2_sweep"),
        ("Sweep S2  shoulder   20→100°",  1,  20, 100,   5, "S2_sweep_rev"),
        ("Sweep S3  elbow      90→20°",   2,  90,  20,  -5, "S3_sweep"),
        ("Sweep S4  wrist       90→20°",  3,  90,  20, -10, "S4_sweep"),
    ]

    while True:
        print("\n─── Menu ────────────────────────────────")
        for i, (name, *_) in enumerate(sweep_menu, 1):
            print(f"  {i}. {name}")
        print("  h. Go HOME")
        print("  c. Go reach_CENTER")
        print("  p. Print current positions")
        print("  q. Quit")
        print("─────────────────────────────────────────")

        choice = input("Choice: ").strip().lower()

        if choice == "q":
            print("Bye!")
            break
        elif choice == "h":
            send({"cmd": "preset_go", "name": "home"})
            print("→ home")
        elif choice == "c":
            send({"cmd": "preset_go", "name": "reach_center"})
            print("→ reach_center")
        elif choice == "p":
            print("Positions:", get_positions())
        elif choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(sweep_menu):
                _, *args = sweep_menu[idx]
                sweep_servo(*args)
            else:
                print("Invalid option.")
        else:
            print("Invalid option.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted.")
