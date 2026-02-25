#!/usr/bin/env python3
from __future__ import annotations
"""servo_test.py – interaktywny tester serwomechanizmów.

────────────────────────────────────────────────────────────────────────────────
 KOMENDY OGÓLNE
────────────────────────────────────────────────────────────────────────────────
  s              – status (pozycje wszystkich serw)
  N  KAT         – ustaw serwo N na konkretny kat, np. "2 90"
  N  +X / -X     – przesun serwo N o X stopni,    np. "3 +10"
  cal N KAT      – kalibracja: jedz do KAT, trzymaj 3s, odlacz PWM
                   przyklad: "cal 1 90"  (sprawdz gdzie jest os przy 90)
  home           – jedz do pozycji home
  center         – jedz do reach_center
  open           – szczypce otwarte  (S5=80)
  close          – szczypce zamkniete (S5=130)
  sonar          – odczyt HC-SR04
  stop           – zatrzymaj aktywny sweep
  q              – wyjscie

────────────────────────────────────────────────────────────────────────────────
 TRYB SWEEP  –  test zakresu ruchu jednego serwa w petli
────────────────────────────────────────────────────────────────────────────────
  N t START MIN-MAX        przyklad: "2 t 60 20-150"

    N       = numer serwa (1-5)
    START   = kat startowy (serwo tam skoczy przed pelym testem)
    MIN-MAX = zakres wahania

  Dzialanie:
    1. Serwo jedzie do START
    2. Waha sie miedzy MIN a MAX w petli az do "stop"
    3. Na MIN i MAX zatrzymuje sie na 4s i drukuje podsumowanie cyklu
    4. Na biezaco nadpisuje jedna linie pokazujac kat + pasek postepu
    5. Wpisz "stop" (i Enter) zeby przerwac

────────────────────────────────────────────────────────────────────────────────
 NUMERY SERW
────────────────────────────────────────────────────────────────────────────────
  S1 = baza (obrot)    20–160
  S2 = ramie glowne    20–170
  S3 = przedramie      10–170
  S4 = nadgarstek      20–160  (wylaczyc jesli brak serwa)
  S5 = szczypce        80–130
"""

import sys
import os
import json
import time
import threading
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # python/
from serial_bridge import SerialBridge
from config import (
    SERVO_MIN_D as SERVO_MIN, SERVO_MAX_D as SERVO_MAX,
    GRIPPER_OPEN, GRIPPER_CLOSED,
    STEP_MIN_DELAY_MS, STEP_MAX_DELAY_MS,
)

# ── konfiguracja ────────────────────────────────────────────────────────────────
SERVO_NAMES  = {1: "S1-baza", 2: "S2-ramie", 3: "S3-przeds.", 4: "S4-nadg.", 5: "S5-szcz."}
# SERVO_MIN / SERVO_MAX imported from config (dict {1..5: kąt})
SWEEP_HOLD_S = 4      # pauza na krawędziach [s]
SWEEP_STEP   = 1      # krok [°]
SWEEP_DELAY  = STEP_MIN_DELAY_MS / 1000.0   # sync z firmware

# ── stan globalny ─────────────────────────────────────────────────────────────
_bridge: SerialBridge | None = None
_sweep_stop  = threading.Event()
_sweep_alive = threading.Event()
_current_pos = [90, 60, 30, 90, 80]

# ── terminal helpers ──────────────────────────────────────────────────────────
def _status_line(text: str):
    """Nadpisz bieżącą linię (live update podczas sweep)."""
    sys.stdout.write(f"\r\033[K{text}")
    sys.stdout.flush()

def _nl(text: str = ""):
    """Przejdź do nowej linii i wydrukuj."""
    sys.stdout.write(f"\r\033[K{text}\n")
    sys.stdout.flush()

# ── status ────────────────────────────────────────────────────────────────────
def print_status() -> list:
    global _current_pos
    r   = _bridge.send_command({"cmd": "status"})
    pos = r.get("positions", [])
    if pos:
        _current_pos = list(pos)
    _nl()
    _nl("── STATUS ──────────────────────────────────────────")
    for i, p in enumerate(pos, 1):
        bar = "█" * (p // 10)
        _nl(f"  S{i} {SERVO_NAMES.get(i,'?'):14s}  {p:3d}°  {bar}")
    _nl(f"  tryb={r.get('mode')}  pauza={r.get('paused')}  uptime={r.get('uptime_s')}s")
    _nl("────────────────────────────────────────────────────")
    return list(pos) if pos else _current_pos

# ── ruch absolutny (1-based index) ───────────────────────────────────────────
def move_to(s_idx: int, angle: int):
    global _current_pos
    angle = max(SERVO_MIN[s_idx], min(SERVO_MAX[s_idx], angle))
    d = [0, 0, 0, 0, 0]
    d[s_idx - 1] = angle - _current_pos[s_idx - 1]
    if d[s_idx - 1] == 0:
        return
    r = _bridge.send_command({"cmd": "move_delta", "d": d})
    if "error" not in r:
        _current_pos[s_idx - 1] = angle

# ── SWEEP thread ──────────────────────────────────────────────────────────────
def _run_sweep(s_idx: int, start: int, rng_min: int, rng_max: int):
    global _current_pos
    _sweep_stop.clear()
    _sweep_alive.set()

    name   = SERVO_NAMES.get(s_idx, f"S{s_idx}")
    cycles = 0
    t0     = time.monotonic()

    def send(angle: int):
        d = [0, 0, 0, 0, 0]
        d[s_idx - 1] = angle - _current_pos[s_idx - 1]
        if d[s_idx - 1] == 0:
            return
        _bridge.send_command({"cmd": "move_delta", "d": d})
        _current_pos[s_idx - 1] = angle

    # jedź do startu
    _nl(f"[SWEEP] {name}: jadę do startu {start}°…")
    send(start)
    time.sleep(0.5)

    if _sweep_stop.is_set():
        _nl("[SWEEP] anulowano przed startem")
        _sweep_alive.clear()
        return

    direction = 1
    current   = start
    loop_t0   = time.monotonic()
    _nl(f"[SWEEP] {name}: sweep {rng_min}°↔{rng_max}°  (wpisz 'stop' żeby przerwać)")

    while not _sweep_stop.is_set():
        next_a = current + SWEEP_STEP * direction

        if next_a >= rng_max:
            next_a  = rng_max
            send(next_a)
            current = next_a
            _nl(f"[SWEEP] {name}: {current:3d}°  ◀ MAX – czekam {SWEEP_HOLD_S}s…  "
                f"zakres={rng_min}°–{rng_max}°  start={start}°")
            for _ in range(SWEEP_HOLD_S * 10):
                if _sweep_stop.is_set():
                    break
                time.sleep(0.1)
            direction = -1
            continue

        if next_a <= rng_min:
            next_a  = rng_min
            send(next_a)
            current = next_a
            cycles += 1
            elapsed = time.monotonic() - loop_t0
            loop_t0 = time.monotonic()
            _nl(f"[SWEEP] {name}: {current:3d}°  ◀ MIN – czekam {SWEEP_HOLD_S}s…  "
                f"zakres={rng_min}°–{rng_max}°  start={start}°  "
                f"[cykl #{cycles}, czas={elapsed:.1f}s]")
            for _ in range(SWEEP_HOLD_S * 10):
                if _sweep_stop.is_set():
                    break
                time.sleep(0.1)
            direction = 1
            continue

        # normalny krok – nadpisz tę samą linię
        send(next_a)
        current = next_a
        arrow   = "↑" if direction > 0 else "↓"
        pct     = int((current - rng_min) / max(1, rng_max - rng_min) * 20)
        bar     = "▓" * pct + "░" * (20 - pct)
        _status_line(
            f"[SWEEP] {name}: {current:3d}° {arrow}  "
            f"{rng_min}°[{bar}]{rng_max}°  "
            f"start={start}°  cykl #{cycles}  |  stop=zatrzymaj"
        )
        time.sleep(SWEEP_DELAY)

    total = time.monotonic() - t0
    _nl(f"[SWEEP] stop – {name}, {cycles} pełnych cykli, łącznie {total:.1f}s")
    _sweep_alive.clear()

def start_sweep(s_idx, start, rng_min, rng_max):
    if _sweep_alive.is_set():
        _nl("[SWEEP] już trwa! Wpisz 'stop' żeby przerwać.")
        return
    threading.Thread(
        target=_run_sweep,
        args=(s_idx, start, rng_min, rng_max),
        daemon=True, name="sweep"
    ).start()

# ── parser komend ─────────────────────────────────────────────────────────────
def handle(line: str):
    global _current_pos
    s = line.strip()
    sl = s.lower()

    if not sl:
        return

    if sl in ("?", "help", "h"):
        _nl(__doc__)
        return

    if sl in ("q", "quit", "exit"):
        _sweep_stop.set()
        time.sleep(0.3)
        _nl("Pa!")
        sys.exit(0)

    if sl in ("s", "status"):
        _current_pos = print_status()
        return

    if sl in ("stop", "cancel"):
        if _sweep_alive.is_set():
            _sweep_stop.set()
            _nl("[SWEEP] zatrzymuję…")
        else:
            _nl("Żaden sweep nie trwa.")
        return

    if sl == "home":
        _bridge.send_command({"cmd": "preset_go", "name": "home"})
        time.sleep(1.5)
        _current_pos = print_status()
        return

    if sl == "center":
        _bridge.send_command({"cmd": "preset_go", "name": "reach_center"})
        time.sleep(1.5)
        _current_pos = print_status()
        return

    if sl == "open":
        _bridge.send_command({"cmd": "gripper_set", "angle": GRIPPER_OPEN})
        _current_pos[4] = GRIPPER_OPEN
        _nl(f"  szczypce otwarte ({GRIPPER_OPEN}°)")
        return

    if sl == "close":
        _bridge.send_command({"cmd": "gripper_set", "angle": GRIPPER_CLOSED})
        _current_pos[4] = GRIPPER_CLOSED
        _nl(f"  szczypce zamknięte ({GRIPPER_CLOSED}°)")
        return

    if sl in ("sonar", "dist", "d"):
        r = _bridge.send_command({"cmd": "ultrasonic"})
        _nl(f"  sonar: {r.get('distance_cm', '?')} cm")
        return

    # "cal N KAT" – jedź do kąta, trzymaj 3s, odepnij
    m_cal = re.fullmatch(r"cal\s+(\d)\s+(\d+)", sl)
    if m_cal:
        si  = int(m_cal.group(1))
        ang = int(m_cal.group(2))
        if si < 1 or si > 5:
            _nl("  Numer serwa 1–5")
            return
        ang = max(SERVO_MIN[si], min(SERVO_MAX[si], ang))
        _nl(f"  [CAL] S{si} → {ang}°  …")
        move_to(si, ang)
        for remaining in range(3, 0, -1):
            _status_line(f"  [CAL] S{si} trzymam {ang}°  — odłączam za {remaining}s  (sprawdź fizycznie oś)")
            time.sleep(1.0)
        _bridge.send_command({"cmd": "detach"})
        _current_pos[si - 1] = ang
        _nl(f"  [CAL] S{si} odłączony przy {ang}° — oś powinna wskazywać pozycję kalibracyjną")
        _nl(f"        Jeśli nie: uruchom ponownie 'cal {si} <inny_kąt>'")
        return

    m = re.fullmatch(r"(\d)\s+t\s+(\d+)\s+(\d+)-(\d+)", sl)
    if m:
        si, st, mn, mx = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        if si < 1 or si > 5:
            _nl("  Numer serwa 1–5")
            return
        if mn >= mx:
            _nl("  MIN musi być < MAX")
            return
        mn = max(SERVO_MIN[si], mn)
        mx = min(SERVO_MAX[si], mx)
        _nl(f"  Sweep S{si}: start={st}°  zakres={mn}°–{mx}°")
        start_sweep(si, st, mn, mx)
        return

    # "N KAT" lub "N +/-"
    parts = s.split()
    if len(parts) == 2:
        try:
            si  = int(parts[0])
            v   = parts[1]
            if si < 1 or si > 5:
                _nl("  Numer serwa 1–5")
                return
            tgt = (_current_pos[si - 1] + int(v)) if v[0] in "+-" else int(v)
            old = _current_pos[si - 1]
            _nl(f"  S{si} {old}° → {tgt}°")
            move_to(si, tgt)
            time.sleep(0.6)
            _current_pos = print_status()
            return
        except (ValueError, IndexError):
            pass

    _nl(f"  Nieznana komenda: '{s}'  (? = pomoc)")

# ── wątek wejścia (nie blokuje sweepowania) ───────────────────────────────────
def _input_loop():
    while True:
        try:
            if not _sweep_alive.is_set():
                sys.stdout.write(">>> ")
                sys.stdout.flush()
            line = sys.stdin.readline()
            if not line:
                sys.exit(0)
            if _sweep_alive.is_set():
                sys.stdout.write("\n")
                sys.stdout.flush()
            handle(line)
        except (EOFError, KeyboardInterrupt):
            _sweep_stop.set()
            time.sleep(0.3)
            _nl("Wyjście.")
            sys.exit(0)

# ── main ──────────────────────────────────────────────────────────────────────
def main():
    global _bridge, _current_pos
    print("Łączenie z Arduino…")
    try:
        _bridge = SerialBridge()
        print(f"Połączono: {_bridge.port}\n")
    except Exception as e:
        print(f"Błąd: {e}")
        sys.exit(1)

    _current_pos = print_status()
    print("Wpisz komendę  (? = pomoc)  |  test sweep: np.  '2 t 60 20-150'")

    t = threading.Thread(target=_input_loop, daemon=True, name="input")
    t.start()
    try:
        t.join()
    except KeyboardInterrupt:
        _sweep_stop.set()
        time.sleep(0.3)

if __name__ == "__main__":
    main()
