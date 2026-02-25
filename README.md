# Robot Arm – MCP System

Ramię robotyczne sterowane przez GitHub Copilot Agent Mode (MCP).  
Arduino Uno R4 WiFi → przyjmuje komendy JSON przez Serial → odpowiada JSON.  
Python MCP server pośredniczy między VS Code a Arduino.

---

## Quick Start (świeże repo)

```bash
# 1. Klon repo
git clone <url> Robot_arm && cd Robot_arm

# 2. Wirtualne środowisko Python 3.11+ (wymagane przez mcp[cli])
python3.11 -m venv .venv          # lub: python3 -m venv .venv (musi być >= 3.10)
.venv/bin/pip install -r python/requirements.txt

# 3. Wgraj firmware na Arduino (MCP server musi być zamknięty)
# VS Code: Ctrl+Shift+P → Tasks: Run Task → PlatformIO: Upload
# lub terminal:
pip install platformio          # tylko raz
pio run --target upload --environment uno_r4_wifi

# 4. Uruchom VS Code
code Robot_arm.code-workspace
# MCP server startuje automatycznie (.vscode/mcp.json)

# 5. Test: w Copilot Agent Mode napisz:
#    status()
```

> **Wymagania wstępne:** Python 3.11+, VS Code z rozszerzeniem GitHub Copilot, PlatformIO CLI  
> **Sprzęt:** Arduino Uno R4 WiFi, 4× MG996R, HC-SR04, zasilacz 7V, markery ArUco ID=0–4 (30×30mm)

---

## Architektura

```
VS Code Copilot Agent
        │ stdio (JSON lines)
python/mcp_server.py       ← FastMCP, 12 narzędzi
python/serial_bridge.py    ← JSON ↔ Serial, auto-detect portu
python/vision_tool.py      ← detekcja ArUco (OpenCV 4.12, PenTracker, MJPEGServer)
python/session_log.py      ← JSONL log → session.json
config/robot_config.py     ← JEDYNE miejsce parametrów (firmware + Python)
        │ USB Serial 115200 baud
Arduino Uno R4 WiFi
  src/mcp.cpp              ← parser JSON
  src/logic.cpp            ← stan, presety, eventy
  src/hardware.cpp         ← serwa, HC-SR04, ruch
  src/main.cpp             ← setup + loop
        │ PWM / GPIO
4× MG996R (S1/S2/S3/S5)  +  HC-SR04  +  7V/3A buck/boost PSU
```

---

## Struktura plików

```
Robot_arm/
├── src/
│   ├── main.cpp           ← setup() + loop(), ~20 linii
│   ├── hardware.cpp       ← serwa, HC-SR04, ruch krok-po-kroku
│   ├── logic.cpp          ← stan, presety, JSON statusu
│   └── mcp.cpp            ← parser JSON, dyspozycja komend
├── include/
│   ├── hardware.h
│   ├── logic.h
│   ├── mcp.h
│   └── config_generated.h ← auto-generowany z robot_config.py
├── python/
│   ├── mcp_server.py      ← 12 narzędzi MCP (główny serwer)
│   ├── serial_bridge.py   ← komunikacja serial
│   ├── vision_tool.py     ← ArUco (DICT_ARUCO_ORIGINAL), PenTracker, MJPEGServer
│   ├── session_log.py     ← log eventów
│   ├── config.py          ← re-eksport z config/robot_config.py
│   ├── requirements.txt
│   ├── session.json       ← runtime log (JSONL, czyszczony ręcznie)
│   └── tools/
│       ├── aruco_test.py      ← live tester markerów ArUco
│       ├── calibrate.py       ← kalibracja krzywej zasięgu grippera
│       ├── servo_test.py      ← interaktywny tester serw
│       ├── vision_preview.py  ← debug widok kamery
│       └── generate_markers.py ← generator PNG markerów
├── config/
│   ├── robot_config.py        ← JEDYNE miejsce parametrów (firmware + Python)
│   └── aruco_calibration.json ← krzywa kalibracyjna grippera (24 punkty, S2: 155→25)
├── _archive/
│   ├── markers/           ← wygenerowane PNG markerów (referencja)
│   └── docs/              ← stare dokumenty
├── platformio.ini
├── AGENT_HANDOFF.md       ← operacyjna dokumentacja dla agenta (MCP Resource)
└── HARDWARE.md            ← schemat zasilania, pinout
```

---

## Hardware

| Element | Pin Arduino | Uwagi |
|---|---|---|
| Serwo S1 (obrót bazy) | D5 | AKTYWNY |
| Serwo S2 (ramię/shoulder) | D6 | AKTYWNY (wymieniony 24.02) |
| Serwo S3 (łokieć/elbow) | D9 | AKTYWNY |
| Serwo S4 (nadgarstek) | D10 | **BRAK SERWA** – na sztywno, pin nieaktywny |
| Serwo S5 (chwytak) | D11 | 85=otwarty, 135=zamknięty |
| HC-SR04 TRIG | D8 | sonar na chwytaku |
| HC-SR04 ECHO | D12 | |
| Przycisk pauzy | A2 | INPUT_PULLUP |

**Limity serw (z hardware.cpp):**

| Serwo | MIN | HOME | MAX | Uwagi |
|---|---|---|---|---|
| S1 | 20° | 90° | 160° | |
| S2 | 10° | 60° | 170° | wymieniony 24.02; ↑ kąt = ramię cofnięte |
| S3 | 10° | 50° | 180° | |
| S4 | — | — | — | brak serwa, pin nieaktywny |
| S5 | 85° | 85° | 135° | 85=otwarty, 135=zamknięty |

**Zabezpieczenia firmware:**
- `SERVO_ENABLED[3]=false` – S4 nigdy nie dostaje PWM
- Auto-detach po 8s bezczynności (`idle_detach`) – motor nie grzeje się w bezruchu
- Soft startup: przy włączeniu serwa wstają jedno po drugim z pozycji leżącej
- Więcej: [HARDWARE.md](HARDWARE.md)

---

## Presety

| Preset | S1 | S2 | S3 | S4 | S5 | Opis |
|---|---|---|---|---|---|---|
| `home` | 90 | 70 | 140 | — | 85 | pozycja spoczynkowa |
| `home_hold` | 90 | 70 | 140 | — | 135 | spoczynek + chwytak zamknięty |
| `reach_center` | 90 | 100 | 70 | — | 85 | start podejścia do długopisu |
| `grab` | 90 | 135 | 20 | — | 135 | skalibrowana pozycja chwytu |
| `reach_left/right/release` | 90 | 100 | 70 | — | 85 | alias reach_center |

---

## Komendy Serial (JSON)

```
{"cmd":"status"}                         → stan, pozycje, tryb
{"cmd":"move_delta","d":[0,3,-3,0,0]}    → ruch delta (wszystkie 5 serw)
{"cmd":"gripper_set","angle":130}        → chwytak na kąt
{"cmd":"preset_go","name":"home_hold"}   → preset
{"cmd":"mode_set","mode":"manual"}       → manual / auto
{"cmd":"ultrasonic"}                     → dystans w cm
{"cmd":"detach"}                         → natychmiast odepnij PWM (kalibracja)
```

Ruch: 1°/krok, 100 ms/krok (maks. ~14s dla 140° zakresu).  
`move_delta` waliduje wszystkie serwa przed ruchem – odrzuca jeśli któreś wyjdzie poza limit.

---

## Narzędzia MCP (Python)

| Narzędzie | Opis |
|---|---|
| `status` | pozycje serw, tryb, uptime |
| `move_delta(s1..s5)` | ruch delta każdego serwa |
| `gripper_set(angle)` | ustaw chwytak (80–130) |
| `preset_go(name)` | jedz do presetu |
| `mode_set(mode)` | manual / auto |
| `ultrasonic_read` | odczyt sonaru |
| `vision_detect_pen` | jednorazowa detekcja długopisu kamerą |
| `vision_stream_start` | uruchom strumień MJPEG na `http://localhost:5800/` |
| `vision_stream_stop` | zatrzymaj strumień |
| `arm_geometry_scan` | skan zasigęu ramion (S2/S3 sweep 5°/krok + sonar + kamera) |
| `track_pen(max_iterations)` | autonomiczne podejście i chwyt długopisu |
| `session_log_get` | ostatnie 10 eventów |

---

## Narzędzia diagnostyczne (terminal)

```bash
# interaktywny tester serw
python3 python/servo_test.py
```

Komendy w testerze:

| Komenda | Działanie |
|---|---|
| `s` | status wszystkich serw |
| `2 90` | ustaw S2 na 90° |
| `2 +10` | przesuń S2 o +10° |
| `cal 2 90` | jedz do 90°, trzymaj 3s, odepnij PWM (kalibracja) |
| `2 t 60 20-150` | sweep S2: start=60°, waha się 20°←50ℱ50° w pętli |
| `stop` | przerwij sweep |
| `home` / `center` | presety |
| `sonar` | odczyt HC-SR04 |
| `open` / `close` | szczypce |
| `q` | wyjście |

---

## track_pen() – jak działa (ArUco-guided, v4)

Autonomiczny chwyt oparty na wizji ArUco + potwierdzeniu sonarowym.

```
Phase 0  – otwórz gripper; start PenTracker (wątek tła) + MJPEGServer (http://localhost:5800/)
Phase 1  – jedź do S2=90°, S3=60° (pozycja startowa podejścia)
Phase 2  – pętla (maks. 200 kroków):
  Kamera: pen_x z ID=4; green_x z ID=3 (końcówka grippera)
  Filtr: zignoruj ID=3 gdy x < 5% szerokości klatki (spoza kadru)
  Oblicz dx = pen_x − green_x

  dx > +30px  → zbliż ramię (S2 -= 1, S3 sprzężone: TRACK_S3_RATE = 1.0°/°)
  |dx| ≤ 30px → WYRÓWNANIE → sonar → dist ≤ 28cm → GRAB
  dx < -30px  → przewrotka → cofnij (S2 += 1), sprawdź sonar

  Co 8 kroków: backup-sonar (gdy dist ≤ 28cm i |dx| ≤ 60px → GRAB)
  Koniec zakresu S2=10°: ostateczny sonar + dx check → GRAB albo FAIL

GRAB:
  1. S3 += GRAB_S3_LOWER (=14°) → tilt szczypiec w dół (chwyt trzonu, nie końcówki)
  2. gripper_set(135) → zamknięcie
  3. preset_go("home_hold") → powrót
```

**Kierunek S2 (ważne!):** Po wymianie S2↔S4 serwo zamontowane jest odwrotnie.
- S2 maleje (90→10) = ramię wysuwa się w kierunku długopisu
- S2 rośnie = ramię cofa się

---

## Porty szeregowe (UNO R4 WiFi)

```
/dev/cu.usbmodem14101    ← CDC sketch Serial  ← UŻYWAJ TEGO
/dev/cu.usbmodem14201    ← drugi CDC
/dev/cu.usbmodemXXXXXXXX ← WiFi ESP32 (długi suffix) ← nie używaj
```

`serial_bridge.py` filtruje automatycznie (suffix ≤ 8 znaków po "usbmodem").

---

## Upload firmware

```bash
# MCP server musi być zamknięty (trzyma port)
kill $(lsof -t /dev/cu.usbmodem14101) 2>/dev/null; sleep 2 && \
pio run --target upload --environment uno_r4_wifi --upload-port /dev/cu.usbmodem14101
```

**Reset:** jeden klik RESET = normalny restart. Dwa kliki = tryb DFU (bootloader), firmware nie startuje.

---

## Restart MCP server

Po każdej zmianie `python/*.py`:  
`Cmd+Shift+P` → `MCP: Restart Server` → `robot-arm`

---

## Środowisko Python

**VS Code (Pylance + MCP server):** conda base – Python 3.11
```
/Users/spaghetti/miniconda3/bin/python3
zainstalowane: mcp[cli], pyserial, opencv-python-headless==4.9.0.80, numpy<2
```

**Terminal (`.venv`):** Python 3.9 – podstawowe paczki (bez mcp)
```
.venv/bin/python3
zainstalowane: pyserial, opencv-python-headless==4.9.0.80, numpy<2
BRAK: mcp/fastmcp (wymaga Python ≥ 3.10)
```
→ `mcp_server.py` z terminala uruchamiaj przez `/Users/spaghetti/miniconda3/bin/python3 python/mcp_server.py`

**`python/session.json`** – plik JSONL (jedna linia = jeden JSON event). VS Code otwiera go jako plaintext (`files.associations` w `.vscode/settings.json`).
