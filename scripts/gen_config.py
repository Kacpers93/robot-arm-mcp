"""scripts/gen_config.py – generator nagłówka C++ z config/robot_config.py

Uruchamiane automatycznie jako PlatformIO pre-build script (platformio.ini).
Można też uruchomić ręcznie:  python3 scripts/gen_config.py

Generuje:  include/config_generated.h
"""

import sys
import os


def generate(project_dir: str) -> None:
    """Wczytaj robot_config.py i wygeneruj include/config_generated.h."""

    cfg_dir = os.path.join(project_dir, "config")
    if cfg_dir not in sys.path:
        sys.path.insert(0, cfg_dir)

    # Wymuś przeładowanie jeśli skrypt wywoływany wielokrotnie w tej samej sesji
    if "robot_config" in sys.modules:
        del sys.modules["robot_config"]
    import robot_config as C

    out_path = os.path.join(project_dir, "include", "config_generated.h")

    def arr_int(a: list) -> str:
        return "{" + ", ".join(str(int(x)) for x in a) + "}"

    def arr_bool(a: list) -> str:
        return "{" + ", ".join("true" if x else "false" for x in a) + "}"

    lines = [
        "// ┌─────────────────────────────────────────────────────────────────────────┐",
        "// │  include/config_generated.h  –  AUTO-GENERATED  –  NIE EDYTUJ RĘCZNIE │",
        "// │  Edytuj config/robot_config.py i zrób rebuild (lub: python3 scripts/   │",
        "// │  gen_config.py)                                                         │",
        "// └─────────────────────────────────────────────────────────────────────────┘",
        "#pragma once",
        "",
        "// ─── Liczba serw ──────────────────────────────────────────────────────────────",
        f"#define CFG_SERVO_COUNT  {C.SERVO_COUNT}",
        "",
        "// ─── Piny Arduino [S1..S5] ────────────────────────────────────────────────────",
        f"#define CFG_SERVO_PINS     {arr_int(C.SERVO_PINS)}",
        "",
        "// ─── Obecność serw (false = brak silnika) ────────────────────────────────────",
        f"#define CFG_SERVO_ENABLED  {arr_bool(C.SERVO_ENABLED)}",
        "",
        "// ─── Kąty [°]: HOME, MIN, MAX, LYING ─────────────────────────────────────────",
        f"#define CFG_SERVO_HOME     {arr_int(C.SERVO_HOME)}",
        f"#define CFG_SERVO_MIN      {arr_int(C.SERVO_MIN)}",
        f"#define CFG_SERVO_MAX      {arr_int(C.SERVO_MAX)}",
        f"#define CFG_SERVO_LYING    {arr_int(C.SERVO_LYING)}",
        "",
        "// ─── Chwytak (skróty) ─────────────────────────────────────────────────────────",
        f"#define CFG_GRIPPER_IDX     {C.GRIPPER_IDX}",
        f"#define CFG_GRIPPER_OPEN    {C.GRIPPER_OPEN}",
        f"#define CFG_GRIPPER_CLOSED  {C.GRIPPER_CLOSED}",
        "",
        "// ─── Profil ruchu (sinusoidalny ease-in/out) ──────────────────────────────────",
        f"#define CFG_STEP_DEGREES       {float(C.STEP_DEGREES)}f",
        f"#define CFG_STEP_MIN_DELAY_MS  {int(C.STEP_MIN_DELAY_MS)}",
        f"#define CFG_STEP_MAX_DELAY_MS  {int(C.STEP_MAX_DELAY_MS)}",
        "",
        "// ─── Timing i ochrona ─────────────────────────────────────────────────────────",
        f"#define CFG_BUTTON_DEBOUNCE_MS   {int(C.BUTTON_DEBOUNCE_MS)}UL",
        f"#define CFG_IDLE_TIMEOUT_MS      {int(C.IDLE_TIMEOUT_MS)}UL",
        "",
        "// ─── Piny czujników ───────────────────────────────────────────────────────────",
        f"#define CFG_SW_PIN    {C.SW_PIN}",    # A2 → bez cudzysłowów
        f"#define CFG_TRIG_PIN  {int(C.TRIG_PIN)}",
        f"#define CFG_ECHO_PIN  {int(C.ECHO_PIN)}",
        "",
    ]

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"[gen_config] ✓  {os.path.relpath(out_path, project_dir)}"
          f"  ({len(lines)} linii,  SERVO_COUNT={C.SERVO_COUNT},"
          f"  IDLE_TIMEOUT={C.IDLE_TIMEOUT_MS}ms,"
          f"  speed={C.STEP_MIN_DELAY_MS}–{C.STEP_MAX_DELAY_MS}ms/step)")


# ── PlatformIO pre-build hook ──────────────────────────────────────────────────
try:
    Import("env")               # noqa: F821  (SCons namespace – znany tylko w PlatformIO)
    generate(env["PROJECT_DIR"])  # noqa: F821
except NameError:
    # Uruchomiony bezpośrednio (python3 scripts/gen_config.py)
    _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    generate(_root)
