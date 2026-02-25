"""aruco_test.py – interaktywny tester markerów ArUco.

Uruchom z terminala:
    /Users/spaghetti/miniconda3/bin/python3 python/aruco_test.py

Sterowanie oknem (klawiatura gdy okno jest aktywne):
    q / ESC  – wyjście
    s        – zapisz bieżący kadr jako PNG (aruco_snapshot_N.png)
    p        – drukuj aktualny stan detekcji w terminalu
    i        – pokaż / ukryj info overlay (ID, rogi, axes)
    +/-      – zwiększ/zmniejsz jasność (brightness)
    r        – reset parametrów do domyślnych

Co pokazuje:
    - Zielone ramki + ID = wykryte markery ArUco
    - Niebieskie osie (X/Y/Z) jeśli podasz rozmiar fizyczny (MARKER_MM)
    - Centrum każdego markera (czerwona kropka)
    - X w pikselach każdego markera
    - W terminalu: ID, centrum (x,y), kąt obrotu w kadrze

Markery do wydruku: użyj generate_markers.py (plik obok) lub serwis online
    chessboard.damiles.com → Dictionary: "Original ArUco", ID 0-3.
Słownik: DICT_ARUCO_ORIGINAL (duże markery 5×5 bitów, rozmiar pikseli 5×5).

IDs używane w projekcie robot-arm:
    0 = S1-base       – baza robota (nieruchoma, punkt odniesienia)
    1 = S2-shoulder   – oś serwa S2 (ramię); zielona strzałka = góra przy 90°
    2 = S3-elbow      – oś serwa S3 (łokieć); zielona strzałka = góra przy 90°
    3 = gripper       – końcówka szczypiec (punkt chwytu)
    4 = pen-target    – podstawa długopisu (cel chwytu)

Rozmiar fizyczny markerów: 30×30mm.
"""

from __future__ import annotations
import sys, os, time, math
import cv2
import numpy as np

# ── Konfiguracja (edytuj tu) ──────────────────────────────────────────────────
CAMERA_INDEX  = 0          # 0 = wbudowana, 1 = zewnętrzna
ARUCO_DICT    = cv2.aruco.DICT_ARUCO_ORIGINAL   # słownik markerów (pasuje do wydruku z chessboard.damiles.com "Original ArUco")
MARKER_MM     = 30.0       # fizyczny rozmiar markera [mm] – do rysowania osi 3D i pomiaru odległości
WINDOW_NAME   = "ArUco Live Test  [q=quit  s=save  p=print  i=info  +/-=brightness]"

# Przybliżone parametry kamery MacBook Pro (wystarczające do testu osi)
# Dla dokładnego pomiaru odległości trzeba kalibracji kamery.
_FX = 800.0   # focal length x [px] – przybliżone
_FY = 800.0
_CAMERA_MATRIX = None   # ustawiane przy starcie na podstawie rozdzielczości
_DIST_COEFFS   = np.zeros((4, 1))

# Kolory (BGR)
COL_MARKER  = (0,  220,  0)    # zielony – ramka markera
COL_ID      = (0,  255, 255)   # żółty   – numer ID
COL_CENTER  = (0,   0,  220)   # czerwony – centrum
COL_X       = (180, 180, 180)  # szary    – x-koordynat
COL_STATUS  = (255, 255, 255)  # biały    – pasek statusu

# Mapowanie ID → rola w projekcie
ROLE = {
    0: "S1-base",      # baza – nieruchoma, punkt odniesienia
    1: "S2-shoulder",  # oś serwa S2 (ramię); strzałka góra = 90°
    2: "S3-elbow",     # oś serwa S3 (łokieć); strzałka góra = 90°
    3: "gripper",      # końcówka szczypiec
    4: "pen-target",   # podstawa długopisu (cel chwytu)
}


# ── Pomocnicze ─────────────────────────────────────────────────────────────────

def _rotation_z_deg(corners_px: np.ndarray) -> float:
    """Kąt obrotu markera w płaszczyźnie obrazu [°]. 0° = normalnie."""
    tl, tr = corners_px[0], corners_px[1]
    dx, dy = tr[0] - tl[0], tr[1] - tl[1]
    return math.degrees(math.atan2(dy, dx))


def _draw_info(frame: np.ndarray, detections: list[dict], show_axes: bool,
               brightness_delta: int) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]

    # Pasek statusu na dole
    btext = f"cam={CAMERA_INDEX}  markers={len(detections)}  bright{brightness_delta:+d}  [q]uit [s]ave [p]rint [i]nfo [+/-]"
    cv2.rectangle(out, (0, h - 22), (w, h), (30, 30, 30), -1)
    cv2.putText(out, btext, (6, h - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.42, COL_STATUS, 1)

    for d in detections:
        corners = d["corners"]   # 4× (x,y) float
        cxy     = d["center"]
        mid     = (int(cxy[0]), int(cxy[1]))
        marker_id = d["id"]
        role    = ROLE.get(marker_id, f"ID={marker_id}")

        # Ramka markera
        pts = corners.reshape((-1, 1, 2)).astype(np.int32)
        cv2.polylines(out, [pts], True, COL_MARKER, 2)

        # Centrum
        cv2.circle(out, mid, 5, COL_CENTER, -1)

        # ID + rola
        cv2.putText(out, f"#{marker_id} {role}", (mid[0] + 8, mid[1] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, COL_ID, 2)

        # X w pikselach (ważne dla track_pen)
        cv2.putText(out, f"x={int(cxy[0])}", (mid[0] + 8, mid[1] + 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, COL_X, 1)

        # Kąt obrotu
        angle = _rotation_z_deg(corners)
        cv2.putText(out, f"{angle:.1f}°", (mid[0] + 8, mid[1] + 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.40, (180, 180, 180), 1)

        # Strzałka od centrum w kierunku górnej krawędzi markera (orientacja)
        top_mid = ((corners[0] + corners[1]) / 2).astype(int)
        cv2.arrowedLine(out, mid, tuple(top_mid), (255, 100, 0), 2, tipLength=0.25)

        # Osie 3D (wymaga camera matrix)
        if show_axes and MARKER_MM > 0 and _CAMERA_MATRIX is not None:
            try:
                corners_4 = corners.reshape((1, 4, 2)).astype(np.float32)
                ok, rvec, tvec = cv2.solvePnP(
                    _marker_obj_pts(), corners_4, _CAMERA_MATRIX, _DIST_COEFFS,
                    flags=cv2.SOLVEPNP_IPPE_SQUARE
                )
                if ok:
                    cv2.drawFrameAxes(out, _CAMERA_MATRIX, _DIST_COEFFS,
                                      rvec, tvec, MARKER_MM * 0.5)
                    # Odległość [mm]
                    dist_mm = float(np.linalg.norm(tvec))
                    cv2.putText(out, f"{dist_mm/10:.1f}cm", (mid[0] + 8, mid[1] + 44),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 180, 255), 1)
            except Exception:
                pass

    return out


def _marker_obj_pts() -> np.ndarray:
    """Obiektowe punkty narożników markera w jego układzie localnym [mm]."""
    s = MARKER_MM / 2.0
    return np.array([[-s, s, 0], [s, s, 0], [s, -s, 0], [-s, -s, 0]], dtype=np.float32)


def _init_camera_matrix(w: int, h: int):
    global _CAMERA_MATRIX
    _CAMERA_MATRIX = np.array([
        [_FX,   0., w / 2.0],
        [  0., _FY, h / 2.0],
        [  0.,   0., 1.     ]
    ], dtype=np.float64)


def _detect(frame: np.ndarray, detector) -> list[dict]:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners_list, ids, _ = detector.detectMarkers(gray)
    results = []
    if ids is None:
        return results
    for i, crnrs in enumerate(corners_list):
        c = crnrs.reshape((4, 2))
        cx = float(c[:, 0].mean())
        cy = float(c[:, 1].mean())
        results.append({
            "id":      int(ids[i][0]),
            "center":  (cx, cy),
            "corners": c,
        })
    results.sort(key=lambda d: d["id"])
    return results


def _apply_brightness(frame: np.ndarray, delta: int) -> np.ndarray:
    if delta == 0:
        return frame
    lut = np.clip(np.arange(256, dtype=np.int16) + delta, 0, 255).astype(np.uint8)
    return cv2.LUT(frame, lut)


def _print_detections(detections: list[dict]):
    if not detections:
        print("[aruco_test] ─ żaden marker nie wykryty")
        return
    print(f"[aruco_test] ─ {len(detections)} marker(y):")
    for d in detections:
        role  = ROLE.get(d["id"], "?")
        cx, cy = d["center"]
        angle  = _rotation_z_deg(d["corners"])
        print(f"  ID={d['id']:2d}  {role:<14s}  centrum=({int(cx):4d},{int(cy):4d})  kąt={angle:+6.1f}°")


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    aruco_dict = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    params     = cv2.aruco.DetectorParameters()
    detector   = cv2.aruco.ArucoDetector(aruco_dict, params)

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print(f"[ERROR] Nie mogę otworzyć kamery {CAMERA_INDEX}. Spróbuj CAMERA_INDEX=0.")
        sys.exit(1)

    # Podgrzej kamerę
    for _ in range(6):
        cap.read()
    ret, frame0 = cap.read()
    h0, w0 = frame0.shape[:2]
    _init_camera_matrix(w0, h0)
    print(f"[aruco_test] Kamera {CAMERA_INDEX} otwarta: {w0}×{h0}  |  Słownik: DICT_ARUCO_ORIGINAL")
    print(f"[aruco_test] Sterowanie: q=quit  s=save  p=print  i=info  +/-=brightness\n")

    show_info      = True
    brightness     = 0
    snap_counter   = 0
    latest_detections: list[dict] = []

    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW_NAME, min(w0, 1280), min(h0, 720))

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue

        bright_frame    = _apply_brightness(frame, brightness)
        latest_detections = _detect(bright_frame, detector)

        if show_info:
            display = _draw_info(bright_frame, latest_detections, show_axes=True, brightness_delta=brightness)
        else:
            display = bright_frame

        cv2.imshow(WINDOW_NAME, display)
        key = cv2.waitKey(1) & 0xFF

        if key in (ord('q'), 27):   # q / ESC
            break

        elif key == ord('s'):
            fname = f"aruco_snapshot_{snap_counter}.png"
            cv2.imwrite(fname, display)
            snap_counter += 1
            print(f"[aruco_test] Zapisano: {fname}")

        elif key == ord('p'):
            _print_detections(latest_detections)

        elif key == ord('i'):
            show_info = not show_info
            print(f"[aruco_test] Info overlay: {'ON' if show_info else 'OFF'}")

        elif key == ord('+') or key == ord('='):
            brightness = min(brightness + 10, 100)
            print(f"[aruco_test] Brightness: {brightness:+d}")

        elif key == ord('-'):
            brightness = max(brightness - 10, -100)
            print(f"[aruco_test] Brightness: {brightness:+d}")

        elif key == ord('r'):
            brightness = 0
            print("[aruco_test] Reset brightness → 0")

    cap.release()
    cv2.destroyAllWindows()
    print("[aruco_test] Zamknięto.")


if __name__ == "__main__":
    main()
