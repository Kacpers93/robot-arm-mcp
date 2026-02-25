# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║ ARCHIWUM – parametry detekcji HSV (usunięte z robot_config.py 25.02.2026)  ║
# ║                                                                              ║
# ║ Cel: strojenie filtrów kolorów HSV do wykrywania długopisu (ciemny obiekt)  ║
# ║      i markerów (czerwone kropki na stawach, zielona na gripperze).          ║
# ║                                                                              ║
# ║ Dlaczego w archiwum:                                                         ║
# ║   System wizji przepisany z HSV na ArUco (DICT_ARUCO_ORIGINAL, 25.02.2026). ║
# ║   vision_tool.py nie używa tych parametrów — wykrywa markery przez ID,       ║
# ║   nie przez kolor. HSV jest wrażliwe na oświetlenie i myli kolory.           ║
# ║   ArUco: unikalny ID, odporność na światło, nie wymaga strojenia per-kamera.║
# ╚══════════════════════════════════════════════════════════════════════════════╝

# ─── Detekcja długopisu (ciemny wydłużony obiekt na jasnym tle) ───────────────
PEN_HSV_LOWER   = [0,   0,   0]     # [H_min, S_min, V_min]
PEN_HSV_UPPER   = [180, 80, 75]     # [H_max, S_max, V_max]
PEN_MIN_AREA    = 400               # minimalna powierzchnia konturu [px²]
PEN_MIN_ASPECT  = 3.5               # minimalny stosunek długość/szerokość
PEN_CONF_SCALE  = 60_000.0          # skala score do confidence 0–1

# ─── Detekcja czerwonych markerów (dwie kropki na osiach serw S1/S2) ─────────
# Czerwień w HSV owija się: H ∈ [0,12] i [168,180]
RED_HSV_LOWER_1 = [0,   120, 80]
RED_HSV_UPPER_1 = [12,  255, 255]
RED_HSV_LOWER_2 = [168, 120, 80]
RED_HSV_UPPER_2 = [180, 255, 255]
RED_MIN_AREA    = 40                # minimalna powierzchnia blobów [px²]
RED_MAX_AREA    = 4000              # maksymalna powierzchnia – odrzuca fałszywe obiekty

# ─── Detekcja zielonego markera (końcówka szczypiec) ─────────────────────────
# Kropka była CYJANOWA (teal): H≈85-95, S i V wysokie.
# Zakres szeroki (H 35-100) żeby złapać zarówno zieloną jak i cyjanową wersję.
GREEN_HSV_LOWER = [35,  80,  40]   # [H_min, S_min, V_min]
GREEN_HSV_UPPER = [100, 255, 255]  # [H_max, S_max, V_max]
GREEN_MIN_AREA  = 50               # minimalna powierzchnia [px²]
