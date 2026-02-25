<!--
╬ ARCHIWUM – stary README sprzed przepisania na ArUco (24–25.02.2026) ╝

Cel: dokumentacja systemu w erze HSV — 8 narzędzi MCP, stara architektura
     vision_tool.py z detekcją koloru (nie ArUco).

Dlaczego w archiwum:
    Zastąpiony przez README.md w głównym folderze (aktualizowany na bieżąco).
    Archiwizowany dla historii — pokazuje jak system wyglądał przed refaktorem.
-->

# Robot Arm – Smart MCP System

Sterowane ramieniem robotycznym przez GitHub Copilot Agent Mode za pomocą MCP (Model Context Protocol).  
Arduino Uno R4 WiFi działa jako serwer urządzeń – przyjmuje komendy JSON przez Serial i odpowiada JSON-em.  
Copilot widzi ramię przez 8 narzędzi MCP, ma dostęp do kamery MacBooka i może autonomicznie chwytać obiekty.

---

## Architektura systemu

```
┌─────────────────────────────────────────────────────────────┐
│  GitHub Copilot Agent Mode (VS Code)                        │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  MCP Tools:  status · preset_go · move_delta        │   │
│  │              gripper_set · ultrasonic_read           │   │
│  │              mode_set · vision_detect_pen            │   │
│  │              session_log_get                         │   │
│  └────────────────────┬────────────────────────────────┘   │
└───────────────────────┼─────────────────────────────────────┘
                        │ stdio (JSON lines)
          ┌─────────────▼──────────────┐
          │   python/mcp_server.py     │  FastMCP, Python 3.11
          │   python/serial_bridge.py  │  pyserial, auto-detect port
          │   python/vision_tool.py    │  OpenCV HSV detection
          │   python/session_log.py    │  JSONL log → session.json
          └─────────────┬──────────────┘
                        │ USB Serial 115200 baud (JSON lines)
          ┌─────────────▼──────────────┐
          │   Arduino Uno R4 WiFi      │  PlatformIO
          │   src/mcp.cpp   – parser   │
          │   src/logic.cpp – state    │
          │   src/hardware.cpp – HW    │
          └─────────────┬──────────────┘
                        │ PWM signals
          ┌─────────────▼──────────────┐
          │  5× MG996R   HC-SR04       │
          │  7V/3A buck/boost PSU      │
          └────────────────────────────┘
```

---

## Struktura plików

```
Robot_arm/
├── src/
│   ├── main.cpp          ← setup() + loop() tylko, ~22 linie
│   ├── hardware.cpp      ← serwomechanizmy, HC-SR04, ruch
│   ├── logic.cpp         ← maszyna stanów, presety, logi zdarzeń
│   └── mcp.cpp           ← parser JSON, 6 komend Serial
├── include/
│   ├── hardware.h
│   ├── logic.h
│   └── mcp.h
├── python/
│   ├── mcp_server.py     ← serwer MCP (8 narzędzi dla Copilota)
│   ├── serial_bridge.py  ← JSON ↔ Serial
│   ├── vision_tool.py    ← detekcja obiektu kamerą (OpenCV HSV)
│   ├── session_log.py    ← zapis akcji do session.json (JSONL)
│   ├── requirements.txt
│   └── session.json      ← tworzony automatycznie przy pierwszym uruchomieniu
├── .vscode/
│   └── mcp.json          ← rejestracja serwera dla Copilot Agent Mode
├── platformio.ini
├── HARDWARE.md
└── FIXES.md
```

---

## Sprzęt (pinout)

| Element            | Pin Arduino | Uwagi                          |
|--------------------|-------------|--------------------------------|
| Serwo #1 (obrót)   | D5          | HOME=90°, MIN=20°, MAX=160°    |
| Serwo #2 (ramię)   | D6          | HOME=120°, MIN=20°, MAX=160°   |
| Serwo #3 (łokieć)  | D9          | HOME=90°, MIN=20°, MAX=160°    |
| Serwo #4 (nadgars.) | D10        | HOME=90°, MIN=20°, MAX=160°    |
| Serwo #5 (chwytacz)| D11         | HOME=90°, **80=otwarte, 150=zamknięte** |
| HC-SR04 TRIG       | D13         |                                |
| HC-SR04 ECHO       | D12         |                                |
| Joystick (pauza)   | A2          | INPUT_PULLUP, LOW = wciśnięty  |

Zasilanie serw: **oddzielny zasilacz 7V/3A** (buck/boost z USB PD 20V).  
GND Arduino **musi być połączone** z GND zasilacza serw.  
Szczegóły okablowania → [HARDWARE.md](HARDWARE.md).

---

## Presety ramienia

| Preset          | S1  | S2  | S3  | S4  | S5 (chwytacz) |
|-----------------|-----|-----|-----|-----|----------------|
| `home`          | 90  | 120 | 90  | 90  | 80 (otwarty)   |
| `reach_left`    | 60  | 100 | 70  | 70  | 80             |
| `reach_center`  | 90  | 100 | 70  | 70  | 80             |
| `reach_right`   | 120 | 100 | 70  | 70  | 80             |
| `grab`          | 90  | 100 | 70  | 70  | 150 (zamknięty)|
| `release`       | 90  | 100 | 70  | 70  | 80             |

---

## Jak uruchomić

### 1. Wgraj firmware na Arduino

W VS Code (PlatformIO):  
`Ctrl+Shift+P` → `PlatformIO: Upload`  
lub w terminalu:
```bash
platformio run --target upload
```

### 2. Zależności Python (jednorazowo, już zainstalowane)

```bash
/Users/spaghetti/miniconda3/bin/pip install -r python/requirements.txt
```

> **Ważne:** używaj zawsze `/Users/spaghetti/miniconda3/bin/pip` (Python 3.11), nie `pip3` (to Xcode Python 3.9 który nie ma MCP).

### 3. Uruchom Copilot Agent Mode

1. Otwórz Copilot Chat (ikonka w pasku bocznym)
2. Kliknij przycisk z literą `A` (Agent Mode) na górze pola czatu
3. VS Code automatycznie uruchamia `mcp_server.py` w tle (konfiguracja z `.vscode/mcp.json`)
4. Przy ikonce narzędzi powinno pojawić się `robot-arm` z 8 narzędziami

### 4. Test manualny bez Arduino (sprawdzenie importów)

```bash
cd Robot_arm
/Users/spaghetti/miniconda3/bin/python3 -c "
import sys; sys.path.insert(0,'python')
from mcp_server import mcp
from vision_tool import detect_pen
print('OK – wszystko działa')
"
```

### 5. Test kamery

```bash
/Users/spaghetti/miniconda3/bin/python3 python/vision_tool.py
```
Połóż ciemny długopis na jasnym tle przed kamerą, powinien zwrócić `detected: true`.

### 6. Test Arduino (Serial)

Po wgraniu firmware otwórz Serial Monitor (115200 baud) i wpisz:
```json
{"cmd":"status"}
```
Odpowiedź powinna wyglądać jak:
```json
{"mode":"manual","uptime_s":5,"last_action":"startup","paused":false,"positions":[90,120,90,90,90],"last_event":"startup"}
```

---

## Komendy JSON (Serial / MCP)

| Komenda        | Opis                                      | Przykład                                    |
|----------------|-------------------------------------------|---------------------------------------------|
| `status`       | Stan ramienia, tryb, pozycje, uptime      | `{"cmd":"status"}`                          |
| `preset_go`    | Ruch do nazwanej pozycji                  | `{"cmd":"preset_go","name":"home"}`         |
| `move_delta`   | Zmień kąty serwi o delta [s1..s5]         | `{"cmd":"move_delta","d":[0,0,0,0,10]}`     |
| `gripper_set`  | Ustaw chwytacz na konkretny kąt           | `{"cmd":"gripper_set","angle":150}`         |
| `ultrasonic`   | Odczyt HC-SR04 (śr. z 3 pomiarów, cm)    | `{"cmd":"ultrasonic"}`                      |
| `mode_set`     | Ustaw tryb `manual` lub `auto`            | `{"cmd":"mode_set","mode":"auto"}`          |

Tryb `auto`: co 2 sekundy sprawdza HC-SR04, gdy dystans < 5 cm wykonuje `grab`.

---

## Narzędzia MCP (dla Copilota)

| Narzędzie           | Co robi                                                              |
|---------------------|----------------------------------------------------------------------|
| `status()`          | Zwraca JSON ze stanem Arduino                                        |
| `preset_go(name)`   | Przesuwa ramię do presetu                                            |
| `move_delta(...)`   | Jog o delty stopni dla każdego serwa                                 |
| `gripper_set(angle)`| Ustawia chwytacz (80=otwarty, 150=zamknięty)                        |
| `ultrasonic_read()` | Mierzy odległość czujnikiem HC-SR04                                  |
| `mode_set(mode)`    | Przełącza tryb manual/auto                                           |
| `vision_detect_pen()`| Robi zdjęcie kamerą MacBooka, szuka długopisu (HSV), zwraca x/y   |
| `session_log_get()` | Zwraca ostatnie 10 akcji z session.json                              |

---

## Prompt testowy dla Copilot Agent Mode

Wklej poniższy tekst w Copilot Chat (tryb Agent):

```
Using the robot-arm MCP tools, perform this sequence and report every step:
1. status() — confirm Arduino responds and show positions
2. preset_go("home") — move arm to home position
3. ultrasonic_read() — report distance in cm
4. vision_detect_pen() — check camera for pen
5. If pen detected:
   - x < frame_width/3 → preset_go("reach_left")
   - x > 2*frame_width/3 → preset_go("reach_right")
   - else → preset_go("reach_center")
   Then loop up to 5 times:
     ultrasonic_read() → if distance > 5 cm → move_delta(0, 5, 0, 0, 0) to reach closer
6. gripper_set(150) — close gripper
7. vision_detect_pen() — verify pen is gone (grabbed successfully)
8. preset_go("home") — lift arm back
9. session_log_get() — show full session log
10. Report: SUCCESS if pen disappeared from camera, FAILURE with reason otherwise
```

---

## Tryb awaryjny (pauza)

Wciśnij joystick podłączony do **A2** — wszystkie serwa natychmiast się odłączają (detach).  
Ponowne wciśnięcie wznawia pracę i ponownie załącza serwa.  
Arduino loguje zdarzenie jako `{"event":"paused"}` lub `{"event":"resumed"}` na Serial.

---

## Jak działa detekcja kamery

Kamera MacBooka (index 0) robi **jedno zdjęcie** na żądanie (brak streamu).  
Używana jest filtracja **HSV** – szuka ciemnych, podłużnych obiektów:

- Maska HSV: H=0–180, S=0–80, V=0–75 (ciemne obiekty)
- Morphological open + close (usuwanie szumu)
- Filtr kształtu: aspect ratio > 3.5 (obiekt musi być podłużny)
- Zwraca: `{x, y, width, height, confidence, frame_width, frame_height}`

Najlepiej działa na ciemnym długopisie/markerze na jasnym (białym) tle przy dobrym oświetleniu.

---

## Wymagania

### Arduino
- PlatformIO + framework Arduino
- `arduino-libraries/Servo@^1.2.2`
- `bblanchon/ArduinoJson@^6.21.5`
- Board: `uno_r4_wifi`

### Python
- Python **3.11** z miniconda (`/Users/spaghetti/miniconda3/bin/python3`)
- Pakiety: `mcp[cli]`, `pyserial`, `opencv-python-headless==4.9.0.80`, `numpy<2`
