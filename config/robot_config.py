# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  config/robot_config.py  –  JEDYNE MIEJSCE  gdzie zmieniasz parametry      ║
# ║                                                                              ║
# ║  • Firmware C++  ← generowany automatycznie z tego pliku przed kompilacją  ║
# ║                     (scripts/gen_config.py → include/config_generated.h)   ║
# ║  • Python skrypty ← importują przez python/config.py                       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

# ─── Numeracja serw ────────────────────────────────────────────────────────────
#   S1 = baza (obrót yaw)          pin D5
#   S2 = ramię (shoulder)          pin D6     ← wymieniony 24.02 (dawny S4)
#   S3 = przedramię (elbow)        pin D9
#   S4 = nadgarstek                pin D10    ← BRAK SERWA (hardwired)
#   S5 = chwytak (gripper)         pin D11

SERVO_COUNT = 5

# ─── Piny Arduino (indeksy 0..4 = S1..S5) ─────────────────────────────────────
SERVO_PINS = [5, 6, 9, 10, 11]

# ─── Obecność serw (False = brak silnika fizycznie, pin nigdy nie dostaje PWM) ─
SERVO_ENABLED = [True, True, True, False, True]   # S4 = nieobecny

# ─── Kąty bazowe [°] ──────────────────────────────────────────────────────────
#  HOME   = pozycja spoczynkowa (po włączeniu / preset "home")
#  MIN    = absolutne minimum (firmware odrzuca dalszy ruch)
#  MAX    = absolutne maksimum (firmware odrzuca dalszy ruch)
#  LYING  = kąt w pozycji leżącej / wyłączonej (używany w softStartup)
#          !! ZMIEŃ po kalibracji z servo_test.py "cal N KAT" !!

#               S1   S2    S3   S4    S5
# S5 (chwytak): MIN = otwarte, MAX = zamknięte (powyżej MAX → motor stall)
# SERVO_HOME[4] musi być == SERVO_MIN[4] (chwytak spoczynkowy = otwarty)
SERVO_HOME  = [ 90,  60,   50,  90,  85]   # S5 home = otwarty
SERVO_MIN   = [ 20,  10,   10,  20,  85]   # S5 min  = otwarty
SERVO_MAX   = [160, 170,  180, 160, 135]   # S5 max  = zamknięty (granica bezpieczna)
SERVO_LYING = [ 90,  10,   50,  90,  85]   # TODO: zmierzyć po złożeniu

# ─── Chwytak (skróty) — WYLICZANE z tablic powyżej ────────────────────────────
# Zmień tylko SERVO_MIN[4] / SERVO_MAX[4] — tutaj aktualizuje się samo.
GRIPPER_IDX    = 4
GRIPPER_OPEN   = SERVO_MIN[GRIPPER_IDX]    # = 85   (otwarte = min S5)
GRIPPER_CLOSED = SERVO_MAX[GRIPPER_IDX]    # = 135  (zamknięte = max S5)

# ─── Profil ruchu (sinusoidalny ease-in/out) ──────────────────────────────────
# Firmware porusza serwa o STEP_DEGREES na krok.
# Opóźnienie między krokami zmienia się od MAX (wolno – start/koniec)
# do MIN (szybko – środek ruchu). Efekt: płynne przyspieszenie i hamowanie.
#
# Zmieniaj TYLKO te dwie wartości aby dostroić prędkość:
STEP_DEGREES      = 1        # rozdzielczość kroku [°]   (nie zmieniaj bez potrzeby)
STEP_MIN_DELAY_MS = 8        # najszybszy krok [ms]  → ~120 °/s w środku ruchu
STEP_MAX_DELAY_MS = 25       # najwolniejszy krok [ms] → ~40 °/s na starcie/końcu

# ─── Ochrona i timing ─────────────────────────────────────────────────────────
BUTTON_DEBOUNCE_MS  = 120    # debouce przycisku pauzy [ms]
IDLE_TIMEOUT_MS     = 8000   # czas bezczynności → auto-detach PWM [ms]

# ─── Piny czujników ────────────────────────────────────────────────────────────
SW_PIN   = "A2"  # joystick / przycisk pauzy (string bo to makro Arduino A2)
TRIG_PIN = 8     # HC-SR04 trigger  (D8)
ECHO_PIN = 12    # HC-SR04 echo     (D12)

# ─── Kamera i wizja ────────────────────────────────────────────────────────────
CAMERA_INDEX = 0          # indeks kamery w OpenCV (0 = wbudowana FaceTime, 1 = pierwsza zewnętrzna)
MJPEG_PORT   = 5800       # port serwera podglądu MJPEG

# Parametry HSV (stary system wizji) usunięte 25.02.2026 — zob. _archive/robot_config_hsv_legacy.py
# Wizja oparta na ArUco nie wymaga strojenia kolorów.

# ─── Offset sonaru względem końcówki szczypiec ────────────────────────────────
# Sonar jest przesunięty o 3.5 cm DO TYŁU powyżej szczypiec.
# Odczyt sonaru = faktyczna odległość od końcówki szczypiec + SONAR_OFFSET_CM.
# Python odejmuje ten offset przy każdym odczycie (track_pen, arm_geometry_scan).
SONAR_OFFSET_CM = 3.5

# ─── Parametry skanowania (track_pen / arm_geometry_scan) ─────────────────────
SONAR_MIN_CM  = 2.0     # minimalny dystans wyzwalający chwyt [cm]
SONAR_MAX_CM  = 28.0    # maksymalny dystans wyzwalający chwyt [cm]
                        # scan pokazał: min efekt. dystans ~26-30cm przy pełnym zasięgu
                        # scan pokazał min efektywny dystans ~26.6cm przy pełnym zasięgu
SCAN_S2_START = 155     # kąt startowy sweepowania S2 [°] – pozycja cofnięta
SCAN_S2_END   = 10      # kąt końcowy S2 (malejący – firmware MIN=10°, maksymalne wysunięcie)
                        # UWAGA: po wymianie S2↔S4 zwiększenie kąta ODDALA szczypce od pióra!
SCAN_S3_START = 125     # kąt startowy S3 [°] (gdy S2=155)
SCAN_S3_END   = 10      # kąt końcowy S3 (gdy S2=25)

# track_pen – pozycja startowa i trajektoria
# S2 MALEJE od TRACK_S2_START do SCAN_S2_END (ramię wysuwa się w kierunku pióra).
# S3 = TRACK_S3_START + (S2 - TRACK_S2_START) * TRACK_S3_RATE
# Przy S2=155→25: S3 = 125 + (S2-155)*1.0 → maleje razem z S2.
TRACK_S2_START  = 90    # kąt startowy S2 dla track_pen [°] – połowa zakresu (90 = neutralny)
TRACK_S3_START  = 60    # kąt S3 gdy S2=TRACK_S2_START [°] (z kalibracji: S2=90 → S3=60)
TRACK_S3_RATE   = 1.0   # ilu stopni S3 na 1° S2 (S3 maleje razem z S2)

# ─── Parametry celowania (faza AIM w track_pen) ──────────────────────────────
# S3↑ = szczypce tilted W DÓŁ (w kierunku długopisu na stole)
# S3↓ = szczypce tilted w górę (w kierunku sufitu) ← BŁĘDNY KIERUNEK
# S1 koryguje léwo-prawo (obót bazy); AIM_S1_SIGN = -1 jeśli koryguje w złą stronę
AIM_STEP_DEG     = 3      # stopni na krok korekty celowania
AIM_TOL_PX       = 30     # tolerancja w pikselach – ID=3 musi być dosłownie nad ID=4
AIM_MAX_ITERS    = 30     # max iteracji fazy celowania
AIM_S1_SIGN      = 1      # flip na -1 jeśli S1 koryguje w złą stronę
APPROACH_STEP_DEG = 3     # stopni na krok S2 w fazie dosuwa

# Tuning chwytu: tilt szczypiec w dół tuż przed zamknięciem, żeby chwycić
# trzon pióra zamiast samej końcówki. S3↑ = szczypce w dół (geometria ramienia).
GRAB_S3_LOWER    = 14     # o ile stopni zwiększyć S3 przed zamknięciem [°]
