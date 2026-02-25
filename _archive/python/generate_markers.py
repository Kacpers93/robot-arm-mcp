"""╬ ARCHIWUM – jednorazowy generator markerów (przeniesiony 25.02.2026) ╝

Cel: wygenerował PNG markerów ArUco ID=0–4 do wydruku i naklejenia na robocie.
     Wyniki są już w _archive/markers/ (marker_0_S1base.png, markers_sheet.png itp.)

Dlaczego w archiwum:
    Jednorazowy — markery są już wydrukowane i naklejone na robocie.
    Gdyby była potrzeba ponownego druku: uruchom z folderu głównego projektu
    (nie z węwnątrz _archive/).

--- oryginalny opis ---
Uruchom:
    /Users/spaghetti/miniconda3/bin/python3 python/generate_markers.py

Tworzy pliki:
    marker_0_S1base.png
    marker_1_S2shoulder.png
    marker_2_gripper.png
    marker_3_pen.png
    markers_sheet.png  ← wszystkie 4 na jednej kartce A4 (do wydruku)

Wydruk:
    - Otwórz markers_sheet.png
    - Drukuj w skali 100% (bez skalowania / "fit to page")  
    - Każdy marker będzie miał ~22mm (zmień MARKER_MM jeśli chcesz inny rozmiar)
    - Wytnij, naklej taśmą dwustronną na robot i długopis
"""

import cv2
import numpy as np

# ── Konfiguracja ───────────────────────────────────────────────────────────────
ARUCO_DICT  = cv2.aruco.DICT_ARUCO_ORIGINAL   # pasuje do wydruku z chessboard.damiles.com "Original ArUco"
MARKER_MM   = 22       # fizyczny rozmiar markera [mm]
DPI         = 150      # rozdzielczość wydruku
BORDER_BITS = 1        # biały obramowanie (1 = minimalne)

# IDs i ich rola
MARKERS = [
    (0, "S1base"),
    (1, "S2shoulder"),
    (2, "gripper"),
    (3, "pen"),
]

# ── Obliczenia ────────────────────────────────────────────────────────────────
PX_PER_MM   = DPI / 25.4
MARKER_PX   = int(MARKER_MM * PX_PER_MM)   # rozmiar obrazu markera [px]
LABEL_H     = 24        # wysokość etykiety tekstowej pod markerem [px]
PADDING     = 20        # margines wokół markera [px]

CELL_W = MARKER_PX + 2 * PADDING
CELL_H = MARKER_PX + 2 * PADDING + LABEL_H

# A4 przy DPI=150: 1240×1754 px
A4_W, A4_H = int(210 * PX_PER_MM), int(297 * PX_PER_MM)


def _make_marker_image(marker_id: int, role: str) -> np.ndarray:
    """Zwraca obraz CELL_W×CELL_H z markerem i etykietą."""
    aruco_dict = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    img = cv2.aruco.generateImageMarker(aruco_dict, marker_id, MARKER_PX, borderBits=BORDER_BITS)

    cell = np.full((CELL_H, CELL_W), 255, dtype=np.uint8)
    cell[PADDING:PADDING + MARKER_PX, PADDING:PADDING + MARKER_PX] = img

    label = f"ID={marker_id}  {role}"
    font_scale = 0.45
    thickness  = 1
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
    tx = max(0, (CELL_W - tw) // 2)
    ty = PADDING + MARKER_PX + LABEL_H - 5
    cv2.putText(cell, label, (tx, ty),
                cv2.FONT_HERSHEY_SIMPLEX, font_scale, 0, thickness)
    return cell


def main():
    cells = []
    for marker_id, role in MARKERS:
        cell = _make_marker_image(marker_id, role)
        fname = f"marker_{marker_id}_{role}.png"
        cv2.imwrite(fname, cell)
        print(f"Zapisano: {fname}  ({CELL_W}×{CELL_H}px ≈ {MARKER_MM}mm marker @ {DPI}dpi)")
        cells.append(cell)

    # Arkusz: 2 kolumny × 2 wiersze
    row1 = np.hstack(cells[:2])
    row2 = np.hstack(cells[2:])
    sheet_content = np.vstack([row1, row2])

    # Umieść na białym A4
    sheet = np.full((A4_H, A4_W), 255, dtype=np.uint8)
    sh, sw = sheet_content.shape[:2]
    ox = (A4_W - sw) // 2
    oy = 80  # margines od góry [px]
    sheet[oy:oy + sh, ox:ox + sw] = sheet_content

    # Tytuł arkusza
    title = f"Robot Arm ArUco Markers  |  DICT_ARUCO_ORIGINAL  |  marker={MARKER_MM}mm  |  print at 100% scale"
    cv2.putText(sheet, title, (ox, 55),
                cv2.FONT_HERSHEY_SIMPLEX, 0.50, 100, 1)

    cv2.imwrite("markers_sheet.png", sheet)
    print(f"\nArkusz do wydruku: markers_sheet.png  ({A4_W}×{A4_H}px = A4 @{DPI}dpi)")
    print("WAŻNE: drukuj w skali 100% ('Actual size'), nie 'Fit to page'")
    print(f"Każdy marker powinien mieć {MARKER_MM}mm po wydrukowaniu.")


if __name__ == "__main__":
    main()
