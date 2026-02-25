#!/usr/bin/env python3
"""calibrate.py – Nauka geometrii ramienia przy użyciu markerów ArUco.

Skrypt przesuwa S2 od TRACK_S2_START do SCAN_S2_END w krokach co STEP°
(S3 podąża za S2 wg TRACK_S3_RATE), na każdej pozycji:
  - odczyt ArUco z kamery (3 klatki → srednia x/y dla każdego ID)
  - odczyt sonaru (3 próbki, min)
  - zapis do config/aruco_calibration.json

Po zakończeniu wyświetla tabelę i umożliwia powtórzenie wybranych kroków.

Użycie:
    python3 python/tools/calibrate.py [--port /dev/tty.usbXXXX] [--step 5]
"""
import sys, os, json, time, argparse, webbrowser

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    TRACK_S2_START, TRACK_S3_START, TRACK_S3_RATE,
    SCAN_S2_END, CAMERA_INDEX, GRIPPER_OPEN, GRIPPER_CLOSED,
)
from vision_tool import PenTracker, MJPEGServer

try:
    import cv2
    import numpy as np
except ImportError:
    sys.exit("Brak opencv-python. Uruchom: pip install opencv-python-headless")

try:
    from serial_bridge import SerialBridge
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

ARUCO_DICT_ID = cv2.aruco.DICT_ARUCO_ORIGINAL
MARKER_MM     = 30.0
ROOT_DIR  = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CALIB_PATH = os.path.join(ROOT_DIR, "config", "aruco_calibration.json")
N_VISION   = 3      # odczyty stanu trackera do uśrednienia
N_SONAR    = 3      # próbki sonaru
SETTLE_S   = 0.4    # czas oczekiwania po ruchu serwa


def detect_markers_avg(tracker: PenTracker, n: int = 3) -> dict[int, dict]:
    """Zwraca {id: {x, y, count}} – średnia z n odczytów stanu trackera."""
    acc: dict[int, list] = {}
    for _ in range(n):
        state = tracker.get_state()
        for mid, mdata in state.get("markers", {}).items():
            acc.setdefault(int(mid), []).append((mdata["x"], mdata["y"]))
        time.sleep(0.06)
    result = {}
    for mid, pts in acc.items():
        if pts:
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            result[mid] = {"x": int(sum(xs)/len(xs)), "y": int(sum(ys)/len(ys)), "count": len(pts)}
    return result


def read_sonar(bridge, n: int = 3) -> float | None:
    """Odczytuje sonar n razy i zwraca minimum [cm] lub None."""
    if bridge is None: return None
    readings = []
    for _ in range(n):
        try:
            r   = bridge.send_command({"cmd": "ultrasonic"})
            val = float(r.get("distance_cm", 0))
            if val > 0:
                readings.append(val)
        except Exception:
            pass
        time.sleep(0.08)
    return min(readings) if readings else None


def move_to_abs(bridge, s2: int, s3: int, cur_s2: int, cur_s3: int) -> tuple[int, int]:
    """Przesuwa ramię na pozycję absolutną S2/S3, zwraca nową pozycję."""
    if bridge is None:
        return s2, s3
    d2 = s2 - cur_s2
    d3 = s3 - cur_s3
    if d2 != 0 or d3 != 0:
        bridge.send_command({"cmd": "move_delta", "d": [0, d2, d3, 0, 0]})
    time.sleep(SETTLE_S)
    return s2, s3


def run_calibration(tracker: PenTracker, bridge, step_deg: int,
                    init_s2: int = None, init_s3: int = None,
                    redo_indices: list | None = None) -> list[dict]:
    """Główna pętla kalibracji. Zwraca listę kroków."""
    # S2 maleje od TRACK_S2_START do SCAN_S2_END (krok ujemny)
    steps_all = list(range(int(TRACK_S2_START), int(SCAN_S2_END)-1, -step_deg))
    if redo_indices is not None:
        steps_all = [steps_all[i] for i in redo_indices if i < len(steps_all)]

    cur_s2 = init_s2 if init_s2 is not None else TRACK_S2_START
    cur_s3 = init_s3 if init_s3 is not None else TRACK_S3_START

    print(f"\n{'S2':>4} {'S3':>4}  {'M0':>5} {'M1':>5} {'M2':>5} {'M3':>5} {'M4':>5}  {'sonar':>7}")
    print("-"*60)
    results = []
    for s2 in steps_all:
        s3 = int(TRACK_S3_START + (s2 - TRACK_S2_START) * TRACK_S3_RATE)
        s3 = max(0, min(180, s3))
        cur_s2, cur_s3 = move_to_abs(bridge, s2, s3, cur_s2, cur_s3)

        markers = detect_markers_avg(tracker, N_VISION)
        sonar   = read_sonar(bridge, N_SONAR)

        def mstr(mid):
            m = markers.get(mid)
            return f"{m['x']:4d}" if m else "   -"

        sonar_s = f"{sonar:6.1f}" if sonar is not None else "     -"
        print(f"{s2:4d} {s3:4d}  {mstr(0)} {mstr(1)} {mstr(2)} {mstr(3)} {mstr(4)}  {sonar_s}")
        results.append({"s2":s2, "s3":s3, "markers":{k:{"x":v["x"],"y":v["y"]} for k,v in markers.items()}, "sonar_cm":sonar})

    return results


def save_calibration(steps:list, frame_size:tuple):
    # gripper_curve z ID=3
    grip_s2 = []; grip_x = []
    for step in steps:
        m3 = step["markers"].get(3)
        if m3:
            grip_s2.append(step["s2"]); grip_x.append(m3["x"])

    calib = {
        "frame_size": list(frame_size),
        "dict_id": ARUCO_DICT_ID,
        "marker_mm": MARKER_MM,
        "steps": steps,
        "gripper_curve": {"s2": grip_s2, "gripper_x": grip_x},
    }
    os.makedirs(os.path.dirname(CALIB_PATH), exist_ok=True)
    with open(CALIB_PATH, "w") as f:
        json.dump(calib, f, indent=2)
    print(f"\nZapisano kalibrację → {CALIB_PATH}")
    print(f"  {len(steps)} kroków, {len(grip_s2)} punktów krzywej szczypiec")


def load_existing() -> list[dict]:
    if not os.path.exists(CALIB_PATH): return []
    with open(CALIB_PATH) as f: return json.load(f).get("steps", [])


def main():
    p = argparse.ArgumentParser(description="Kalibracja ramienia ArUco")
    p.add_argument("--port",  default=None, help="Port szeregowy Arduino, np. /dev/tty.usbXXXX")
    p.add_argument("--step",  type=int, default=5, help="Krok S2 [°]  (domyślnie 5)")
    p.add_argument("--no-serial", action="store_true", help="Tryb bez Arduino (tylko kamera)")
    p.add_argument("--redo",  default=None, help="Indeksy kroków do powtórzenia, np. 2,5,7")
    args = p.parse_args()

    # --- Arduino ---
    bridge = None
    if not args.no_serial and SERIAL_AVAILABLE:
        try:
            bridge = SerialBridge(port=args.port)   # args.port=None → auto-wykrywa /dev/cu.usbmodem*
            print(f"Arduino: {bridge.port}")
        except Exception as e:
            print(f"Brak połączenia z Arduino ({e}), tryb kamera-only")

    # --- Podgląd na żywo (MJPEG) ---
    mjpeg = MJPEGServer()
    stream_url = mjpeg.start()
    print(f"\nPodgląd: {stream_url}")
    webbrowser.open(stream_url)

    # --- Kamera + tracker ---
    tracker = PenTracker(camera_index=CAMERA_INDEX)
    cam_ok  = tracker.start(mjpeg=mjpeg)
    if not cam_ok:
        mjpeg.stop()
        sys.exit(f"Nie można otworzyć kamery (index={CAMERA_INDEX})")

    # Poczekaj na pierwsze klatki i pobierz rozmiar
    time.sleep(0.8)
    first_state = tracker.get_state()
    w = first_state.get("frame_width", 1280)
    h = first_state.get("frame_height", 720)
    print(f"Kamera: {w}×{h}  |  strumień aktywny: {stream_url}")

    # --- Pozycja startowa Arduino ---
    init_s2, init_s3 = int(TRACK_S2_START), int(TRACK_S3_START)
    if bridge is not None:
        try:
            st = bridge.send_command({"cmd": "status"})
            pos = st.get("positions", [90, int(TRACK_S2_START), int(TRACK_S3_START), 90, 85])
            init_s2, init_s3 = pos[1], pos[2]
            print(f"Pozycja początkowa: S2={init_s2} S3={init_s3}")
        except Exception:
            pass

    # --- Indeksy do redo ---
    redo = None
    if args.redo:
        redo = [int(x) for x in args.redo.split(",")]

    # --- Kalibracja ---
    print(f"\nStart kalibracji: S2 {TRACK_S2_START}°→{SCAN_S2_END}°, krok={args.step}°")
    print("Ctrl+C aby przerwać.\n")
    existing = load_existing()

    try:
        new_steps = run_calibration(tracker, bridge, args.step,
                                    init_s2=init_s2, init_s3=init_s3, redo_indices=redo)
    except KeyboardInterrupt:
        print("\nPrzerwano przez użytkownika.")
        new_steps = []

    # Merge redo z istniejącymi
    if redo is not None and existing:
        steps_all = list(range(int(TRACK_S2_START), int(SCAN_S2_END)+1, args.step))
        merged = list(existing)
        for i, step_data in zip(redo, new_steps):
            if i < len(merged): merged[i] = step_data
        final_steps = merged
    else:
        final_steps = new_steps

    if final_steps:
        save_calibration(final_steps, (w, h))

    tracker.stop()
    mjpeg.stop()
    if bridge: bridge.close()


if __name__ == "__main__":
    main()
