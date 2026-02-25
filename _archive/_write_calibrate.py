"""╬ ARCHIWUM – jednorazowy skrypt pomocniczy (wykonany 25.02.2026) ╝

Cel: wygenerował python/tools/calibrate.py — narzędzie kalibracji krzywej
     zasięgu grippera przy użyciu markerów ArUco.

Dlaczego w archiwum:
    Cel osiągnięty — calibrate.py istnieje i jest gotowy do użycia.
    Ponowne uruchomienie nadpisałoby działający plik docelowy.
"""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "python", "tools", "calibrate.py")
os.makedirs(os.path.dirname(TARGET), exist_ok=True)

CONTENT = r'''#!/usr/bin/env python3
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
import sys, os, json, time, argparse, math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    TRACK_S2_START, TRACK_S3_START, TRACK_S3_RATE,
    SCAN_S2_END, CAMERA_INDEX, GRIPPER_OPEN, GRIPPER_CLOSED,
)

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
ROOT_DIR      = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CALIB_PATH    = os.path.join(ROOT_DIR, "config", "aruco_calibration.json")
N_VISION      = 3      # klatki do uśrednienia
N_SONAR       = 3      # próbki sonaru
SETTLE_S      = 0.4    # czas oczekiwania po ruchu serwa


def _build_detector():
    d = cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)
    return cv2.aruco.ArucoDetector(d, cv2.aruco.DetectorParameters())


DETECTOR = _build_detector()


def detect_markers_avg(cap, n=3) -> dict[int, dict]:
    """Zwraca {id: {x, y, count}} – średnia z n klatek."""
    acc: dict[int, list] = {}
    for _ in range(n):
        ret, frame = cap.read()
        if not ret: continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners_list, ids, _ = DETECTOR.detectMarkers(gray)
        if ids is None: continue
        for corners, mid in zip(corners_list, ids.flatten()):
            c  = corners.reshape((4,2))
            cx = float(c[:,0].mean()); cy = float(c[:,1].mean())
            acc.setdefault(int(mid), []).append((cx,cy))
        time.sleep(0.05)
    result = {}
    for mid, pts in acc.items():
        if pts:
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            result[mid] = {"x": int(sum(xs)/len(xs)), "y": int(sum(ys)/len(ys)), "count": len(pts)}
    return result


def read_sonar(bridge, n=3) -> float | None:
    """Odczytuje sonar n razy i zwraca minimum [cm] lub None."""
    if bridge is None: return None
    readings = []
    for _ in range(n):
        try:
            r = bridge.send_command("SONAR")
            val = float(r.strip().split()[-1])
            readings.append(val)
        except Exception:
            pass
        time.sleep(0.08)
    return min(readings) if readings else None


def move_to(bridge, s2, s3, s1=90):
    """Wysyła polecenie ruchu serwami."""
    if bridge is None: return
    cmd = f"MOVE S1={s1} S2={s2} S3={s3}"
    bridge.send_command(cmd)
    time.sleep(SETTLE_S)


def run_calibration(cap, bridge, step_deg:int, redo_indices:list|None=None) -> list[dict]:
    """Główna pętla kalibracji. Zwraca listę kroków."""
    steps_all = list(range(int(TRACK_S2_START), int(SCAN_S2_END)+1, step_deg))
    if redo_indices is not None:
        steps_all = [steps_all[i] for i in redo_indices if i < len(steps_all)]

    print(f"\n{'S2':>4} {'S3':>4}  {'M0':>5} {'M1':>5} {'M2':>5} {'M3':>5} {'M4':>5}  {'sonar':>7}")
    print("-"*60)
    results = []
    for s2 in steps_all:
        s3 = int(TRACK_S3_START + (s2 - TRACK_S2_START) * TRACK_S3_RATE)
        s3 = max(0, min(180, s3))
        move_to(bridge, s2, s3)

        markers = detect_markers_avg(cap, N_VISION)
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
        port = args.port
        if port is None:
            import glob
            candidates = glob.glob("/dev/tty.usbmodem*") + glob.glob("/dev/tty.usbserial*")
            port = candidates[0] if candidates else None
        if port:
            try:
                bridge = SerialBridge(port=port, baud=115200)
                bridge.connect()
                print(f"Arduino: {port}")
            except Exception as e:
                print(f"Brak połączenia z Arduino ({e}), tryb kamera-only")
                bridge = None
        else:
            print("Port nie znaleziony – tryb kamera-only")
    else:
        print("Tryb kamera-only (--no-serial lub brak serial_bridge)")

    # --- Kamera ---
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        sys.exit(f"Nie można otworzyć kamery (index={CAMERA_INDEX})")
    for _ in range(8): cap.read()
    ret, frame = cap.read()
    if not ret: sys.exit("Kamera nie zwraca klatek")
    h, w = frame.shape[:2]
    print(f"Kamera: {w}×{h}")

    # --- Indeksy do redo ---
    redo = None
    if args.redo:
        redo = [int(x) for x in args.redo.split(",")]

    # --- Kalibracja ---
    print(f"\nStart kalibracji: S2 {TRACK_S2_START}°→{SCAN_S2_END}°, krok={args.step}°")
    print("Ctrl+C aby przerwać.\n")
    existing = load_existing()

    try:
        new_steps = run_calibration(cap, bridge, args.step, redo_indices=redo)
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

    cap.release()
    if bridge: bridge.disconnect()


if __name__ == "__main__":
    main()
'''

with open(TARGET, 'w', encoding='utf-8') as f:
    f.write(CONTENT)
print(f"OK – {len(CONTENT)} znaków → {TARGET}")
