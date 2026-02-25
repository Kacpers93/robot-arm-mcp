"""╬ ARCHIWUM – stary debug wizji HSV (przeniesiony 25.02.2026) ╝

Cel: live podgląd detekcji długopisu w starym systemie HSV — pokazywał
     3 panele: obraz surowy, maska HSV, info overlay.

Dlaczego w archiwum:
    Plik CRASHUJE przy uruchomieniu — importuje _analyze_frame z vision_tool.py,
    której już nie ma (usunięta przy przepisaniu na ArUco, 25.02.2026).
    Odpowiednik dla ArUco: python/tools/aruco_test.py.
"""

import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # python/

import cv2
import numpy as np
from vision_tool import _analyze_frame

# ── Config ────────────────────────────────────────────────────────────────────
CAMERA_INDEX  = 0
WINDOW_TITLE  = "Pen Detection – live preview  [Q/ESC = quit]"
PANEL_WIDTH   = 640    # width of each panel; total window = 2×PANEL_WIDTH
PANEL_HEIGHT  = 360

# HSV bounds (must match _analyze_frame in vision_tool.py)
HSV_LOWER = np.array([0,   0,   0],  dtype=np.uint8)
HSV_UPPER = np.array([180, 80, 75], dtype=np.uint8)

# Colours (BGR)
C_BOX   = (0, 255,  80)   # green bounding box
C_CROSS = (0, 200, 255)   # yellow crosshair
C_TEXT  = (255, 255, 255) # white text
C_WARN  = (0,  80, 255)   # orange – no detection


def _build_mask(bgr_frame) -> np.ndarray:
    """Build the same mask that _analyze_frame uses, return as uint8."""
    hsv  = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, HSV_LOWER, HSV_UPPER)
    k    = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,  k, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=3)
    return mask


def _draw_raw(frame, result: dict) -> np.ndarray:
    """Draw bounding box + info on the raw camera frame."""
    out = frame.copy()
    if result.get("detected"):
        x, y   = result["x"], result["y"]
        w, h   = result["width"], result["height"]
        bx, by = x - w // 2, y - h // 2

        # Bounding box
        cv2.rectangle(out, (bx, by), (bx + w, by + h), C_BOX, 2)

        # Crosshair at centre
        r = 10
        cv2.line(out, (x - r, y), (x + r, y), C_CROSS, 2)
        cv2.line(out, (x, y - r), (x, y + r), C_CROSS, 2)

        # Label
        label = f"pen  x={x}  y={y}  conf={result['confidence']:.2f}"
        cv2.putText(out, label, (bx, max(by - 8, 16)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, C_BOX, 1, cv2.LINE_AA)
    else:
        cv2.putText(out, "NOT DETECTED", (12, 32),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, C_WARN, 2, cv2.LINE_AA)
    return out


def _draw_mask(mask: np.ndarray) -> np.ndarray:
    """Convert mask to 3-channel BGR for display."""
    return cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)


def _info_panel(result: dict, fps: float, w: int, h: int) -> np.ndarray:
    """Black panel with text stats."""
    panel = np.zeros((h, w, 3), dtype=np.uint8)
    lines = [
        f"FPS:        {fps:5.1f}",
        "",
        f"Detected:   {result.get('detected', False)}",
        f"Confidence: {result.get('confidence', 0):.3f}",
        f"X:          {result.get('x', '–')}",
        f"Y:          {result.get('y', '–')}",
        f"Width:      {result.get('width', '–')}",
        f"Height:     {result.get('height', '–')}",
        "",
        f"Frame:      {result.get('frame_width','?')}×{result.get('frame_height','?')}",
        "",
        "HSV filter:",
        f"  lower = [0, 0, 0]",
        f"  upper = [180, 80, 75]",
        "",
        "Q / ESC = quit",
    ]
    y = 36
    for line in lines:
        col = C_BOX if "Detected:   True" in line else C_TEXT
        cv2.putText(panel, line, (16, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 1, cv2.LINE_AA)
        y += 26
    return panel


def main():
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print("ERROR: cannot open camera")
        sys.exit(1)

    # Warm-up
    for _ in range(6):
        cap.read()

    print(f"Camera opened. Window: '{WINDOW_TITLE}'")
    print("Press Q or ESC to quit.")

    prev_t  = time.monotonic()
    fps     = 0.0
    alpha   = 0.1   # EMA smoothing for fps

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue

        # Compute fps
        now   = time.monotonic()
        dt    = now - prev_t
        prev_t = now
        fps   = alpha * (1.0 / dt if dt > 0 else fps) + (1 - alpha) * fps

        # Analyse
        result = _analyze_frame(frame)
        mask   = _build_mask(frame)

        # Resize panels to uniform size for display
        raw_panel  = cv2.resize(_draw_raw(frame, result), (PANEL_WIDTH, PANEL_HEIGHT))
        mask_panel = cv2.resize(_draw_mask(mask),          (PANEL_WIDTH, PANEL_HEIGHT))
        info_panel = _info_panel(result, fps, PANEL_WIDTH, PANEL_HEIGHT)

        # Add panel titles
        for panel, title in [
            (raw_panel,  "Camera (raw + detection)"),
            (mask_panel, "HSV mask (what detector sees)"),
            (info_panel, "Stats"),
        ]:
            cv2.putText(panel, title, (8, PANEL_HEIGHT - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 120, 120), 1)

        combined = np.hstack([raw_panel, mask_panel, info_panel])
        cv2.imshow(WINDOW_TITLE, combined)

        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), ord("Q"), 27):   # Q or ESC
            break

    cap.release()
    cv2.destroyAllWindows()
    print("Preview closed.")


if __name__ == "__main__":
    main()
