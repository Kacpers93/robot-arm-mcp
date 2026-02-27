"""python/config.py – Python-side interface do config/robot_config.py

Importuj w skryptach Python:
    from config import GRIPPER_CLOSED, SERVO_HOME, PEN_HSV_LOWER, ...

Parametry robota masz w jednym miejscu: config/robot_config.py
Tutaj tylko ładujemy ten plik i re-eksportujemy, żebyś mógł importować
bezpośrednio z 'config' niezależnie od tego z jakiego katalogu uruchamiasz.
"""
from __future__ import annotations

import sys
import os

# Znajdź katalog config/ niezależnie od CWD
_here  = os.path.dirname(os.path.abspath(__file__))          # python/
_root  = os.path.dirname(_here)                               # Robot_arm/
_cfg   = os.path.join(_root, "config")

if _cfg not in sys.path:
    sys.path.insert(0, _cfg)

import robot_config as _raw  # noqa: E402

# ── Re-eksport wszystkiego z robot_config ─────────────────────────────────────
from robot_config import (     # noqa: F401  (re-export)
    SERVO_COUNT,
    SERVO_PINS,
    SERVO_ENABLED,
    SERVO_HOME,
    SERVO_MIN,
    SERVO_MAX,
    SERVO_LYING,

    GRIPPER_IDX,
    GRIPPER_OPEN,
    GRIPPER_CLOSED,

    STEP_DEGREES,
    STEP_MIN_DELAY_MS,
    STEP_MAX_DELAY_MS,

    BUTTON_DEBOUNCE_MS,
    IDLE_TIMEOUT_MS,

    SW_PIN,
    TRIG_PIN,
    ECHO_PIN,

    CAMERA_INDEX,
    MJPEG_PORT,

    # HSV detection constants removed — see _archive/robot_config_hsv_legacy.py

    SONAR_MIN_CM,
    SONAR_MAX_CM,
    SONAR_OFFSET_CM,
    SCAN_S2_START,
    SCAN_S2_END,
    SCAN_S3_START,
    SCAN_S3_END,

    TRACK_S2_START,
    TRACK_S3_START,
    TRACK_S3_RATE,

    AIM_STEP_DEG,
    AIM_TOL_PX,
    AIM_MAX_ITERS,
    AIM_S1_SIGN,
    APPROACH_STEP_DEG,

    MARKER_SIZE_MM,
    GRAB_TARGET_ABOVE_MM,
    GRAB_S3_LOWER,
    GRAB_S2_FLOOR_MIN,
)

# ── Wygodne słowniki (dla servo_test.py) ──────────────────────────────────────
SERVO_MIN_D = {i + 1: SERVO_MIN[i] for i in range(SERVO_COUNT)}
SERVO_MAX_D = {i + 1: SERVO_MAX[i] for i in range(SERVO_COUNT)}
