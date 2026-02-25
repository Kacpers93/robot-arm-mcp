# Agent Handoff – Robot Arm MCP Project

> Pełna dok. sprzętu i okablowania: **HARDWARE.md**  
> Ogólny opis systemu: **README.md**

---

## Stan projektu (25.02.2026 – DZIAŁA)

- Firmware: skompilowany i wgrany, komunikacja OK
- MCP Server: 12 narzędzi, stream MJPEG startuje **automatycznie** przy `track_pen`
- **track_pen() v4: w pełni działa** — ArUco-guided (ID=3/ID=4) + sonar, 3/3 testy zakończone chwytem
- Kalibracja: 24 punkty krzywej grippera zapisane w `config/aruco_calibration.json`
- Silnik S2 spalony → wymieniony (dawny S4). S4 hardwired, pin D10 nieaktywny.
- Strumień MJPEG: `http://localhost:5800/` (auto-start przy `track_pen`)

---

## Geometria kamery (ZAWSZE PAMIĘTAJ)

Kamera jest zamontowana **z boku** robota. W kadrze:

```
←  LEWA strona (małe x)          PRAWA strona (duże x)  →
┌──────────────────────────────────────────────────────────┐
│  baza  │  S1 (•red)  │  S2 (•red)  │  gripper (•green)  │  PEN  │
│        arm body (z lewej na prawą rośnie zasięg)         │
└──────────────────────────────────────────────────────────┘
        x≈0                                           x≈1280
```

**Kluczowe fakty:**
- Czerwone kropki (•red) = osie stawów S1 i S2 — zawsze po LEWEJ stronie długopisu
- Zielona kropka (•green) = końcówka grippera — przesuwa się w PRAWO gdy S2 rośnie
- Długopis = zawsze po PRAWEJ stronie zielonej kropki dopóki gripper do niego nie dotrze
- Fałszywe detekcje długopisu pojawiają się PO LEWEJ (x<400) — to elementy ramienia

**Co znaczą wartości x:**
- `pen_x > green_x + TOL` → długopis PRZED gripperem → zwiększaj S2 (wyciągaj ramię)
- `|pen_x - green_x| ≤ TOL` → WYRÓWNANIE → sprawdź sonar → GRAB
- `pen_x < green_x - TOL` → przejechałeś → cofnij S2 o 1°

---

## track_pen() – algorytm v3 (od 25.02)

```
Phase 0 – otwórz gripper; start PenTracker (wątek tła, ciągłe klatki)
Phase 1 – jedź do S2=100, S3=70 (pozycja bazowa zbliżania)
Phase 2 – pętla wizja-guided:
    Odczyt kamery: pen_x, green_x (gripper), red_blobs (stawy)
    FILTR: pen jest prawidłowy tylko gdy:
      - pen_x > max(red_blobs.x ∪ green_x) + 40px  ← eliminuje false positives
      - confidence > 0.02
    Oblicz dx = pen_x − green_x
    dx > +50px  → ramię W PRZÓD (S2+1, S3 śledzi trajektorię)
    |dx| ≤ 50px → WYRÓWNANIE → sonar → dist ≤ 28cm → GRAB
    dx < −50px  → przewrotka → cofnij S2-1, sprawdź sonar
    Jeśli przez 20 klatek brak ważnej detekcji → abort ("pen not visible")
Grab – gripper_set(130) w miejscu → home_hold
```

**Gdy coś nie działa — jak pomóc agentowi:**
1. Otwórz stream `http://localhost:5800/` (auto-start)
2. Sprawdź czy widać zieloną kropkę na gripperze (jeśli nie: HSV do kalibracji)
3. Sprawdź gdzie są czerwone kółka — powinny być TYLKO na stawach (max 2)
4. Sprawdź `pen_x` w logu — powinno być > 600 przy kadrze 1280px
5. Powiedz agentowi: jaki jest `pen_x`, `green_x`, czy kolory są dobrze wykryte

---

## Szybkie uruchomienie

```
1. Podłącz Arduino USB
2. Włącz zasilacz serw (7V buck/boost)
3. VS Code otworzy MCP server automatycznie (.vscode/mcp.json)
4. Sprawdź: status()
```

---

## Geometria robota (aktualna)

| Servo | Rola              | Status               | Zakres ruchu (track_pen) |
|-------|-------------------|----------------------|--------------------------|
| S1    | Obrót bazy (yaw)  | AKTYWNY              | stały 90°               |
| S2    | Shoulder – ramię  | AKTYWNY (wymieniony) | **90° → 10°** (maleje – wysuwa się) |
| S3    | Elbow – łokieć    | AKTYWNY              | 60° → ≈10° (sprzężony z S2, rate=1.0) |
| S4    | Nadgarstek        | **BRAK** – hardwired | brak                     |
| S5    | Chwytak           | AKTYWNY              | 85=otwarty, 135=zamknięty |

**HC-SR04:** TRIG=D8, ECHO=D12. Trigger window: 2–15 cm.

---

## Nowe zabezpieczenia firmware (od 24.02)

### Idle-detach (8 sekund)
Po 8s bez ruchu Arduino wywołuje `servo.detach()` → PWM znika → motor nie grzeje.
Następna komenda ruchowa automatycznie re-attachuje.  
Log w Serial: `{"event":"idle_detach"}`

### Soft startup
Przy każdym włączeniu Arduino: każde serwo włącza się **osobno**,
jedzie płynnie z `SERVO_LYING[]` do `SERVO_HOME[]`, potem następne.

```cpp
// src/hardware.cpp – wypełnić po kalibracji pozycji leżącej:
const int SERVO_LYING[5] = { 90, 170, 10, 90, 80 };  // TODO: zmierzyć
```

### SERVO_ENABLED
```cpp
const bool SERVO_ENABLED[5] = {true, true, true, false, true};
// S4 (index 3) = false → pin D10 nigdy nie dostaje PWM
```

---

## Presety (aktualne wartości)

```
home:         S1=90  S2=70  S3=140  S4=–  S5=80   ← spoczynek
home_hold:    S1=90  S2=70  S3=140  S4=–  S5=130  ← spoczynek + chwyt
reach_center: S1=90  S2=100 S3=70   S4=–  S5=80   ← start podejścia
grab:         S1=90  S2=135 S3=20   S4=–  S5=130  ← chwyt (pozycja skalibrowana)
```

---

## Komendy Serial (firmware)

```json
{"cmd":"status"}
{"cmd":"move_delta","d":[0,3,-3,0,0]}
{"cmd":"gripper_set","angle":130}
{"cmd":"preset_go","name":"reach_center"}
{"cmd":"mode_set","mode":"manual"}
{"cmd":"ultrasonic"}
{"cmd":"detach"}                          ← natychmiastowe odłączenie PWM (kalibracja)
```

---

## Narzędzia MCP (12 sztuk)

| Narzędzie | Opis |
|---|---|
| `status` | pozycje, tryb, uptime |
| `move_delta` | ruch delta |
| `gripper_set` | kąt chwytak (80–130) |
| `preset_go` | preset |
| `mode_set` | manual/auto |
| `ultrasonic_read` | sonar |
| `vision_detect_pen` | jednorazowa detekcja |
| `vision_stream_start` | MJPEG na localhost:5800 |
| `vision_stream_stop` | zatrzymaj strumień |
| `arm_geometry_scan` | profil sonaru S2=100→155 w 5° krokach |
| `track_pen` | autonomiczny chwyt |
| `session_log_get` | ostatnie 10 eventów |

---

## Narzędzia diagnostyczne (terminal)

```bash
python3 python/tools/servo_test.py
```

| Komenda | Opis |
|---|---|
| `s` | status |
| `2 90` | ustaw S2 na 90° |
| `2 +5` / `2 -5` | delta |
| `cal 2 90` | jedź na 90°, trzymaj 3s, odepnij (kalibracja 90°) |
| `2 t 60 20-150` | sweep S2: start=60°, zakres 20–150°, pętla do `stop` |
| `stop` | przerwij sweep |
| `sonar` | odczyt HC-SR04 |
| `home` / `center` / `open` / `close` | presety/chwytak |

---

## Porty i upload

```
PORT (po firmware upload): /dev/cu.usbmodem4827E2DF9BF82  (długi hex – WiFi moduł RA4M1)
  → serial_bridge.py automatycznie próbuje wszystkich portów, wybiera pierwszy odpowiadający

Upload (MCP server musi być zamknięty):
kill $(lsof -t /dev/cu.usbmodem*) 2>/dev/null; sleep 2 && \
pio run --target upload --environment uno_r4_wifi

Restart MCP: Cmd+Shift+P → MCP: Restart Server → robot-arm
```

**Uwaga:** Po firmware upload port zmienia suffix (macOS re-enumeruje USB).
`serial_bridge.py` próbuje short-suffix (np. `14101`) najpierw, potem fallback na długi hex.
Jeśli błąd `Device not configured` – wyciągnij i wsuń kabel USB.

---

## Typowe problemy

| Problem | Przyczyna | Naprawa |
|---|---|---|
| `Device not configured` | Arduino nie zakończyło boot po wielu resetach | Wyciągnij/wsuń kabel USB |
| Serial timeout | MCP server trzyma port | `kill $(lsof -t /dev/cu.usbmodem*)` |
| Arduino DFU mode | Podwójny klik RESET | Jednokrotny klik RESET |
| sonar zwraca 0 | Brak echa / S2 za mały | S2 ≥ 100, długopis bliżej |
| Serwa drżą przy ładowaniu laptopa | Ground loop (ładowarka Apple) | Odsuń ładowarkę; izolator USB; wspólna masa |
| Motor się grzeje w bezruchu | idle_detach nie zadziałał / port PWM aktywny | Sprawdź czy firmware wgrany; `detach` cmd |

---

## TODO po kalibracji

1. Zmierzyć `SERVO_LYING[]` przy użyciu `cal N KAT` → zapisać w [src/hardware.cpp](src/hardware.cpp)
2. Zmierzyć nowe HOME dla S2 (wymieniony silnik może mieć inne zerowanie mechaniczne)
3. Po kalibracji: wgrać firmware i przetestować soft startup

---

## System wizji – ArUco (✅ wdrożony i działający)

### Markery na robocie (fizycznie naklejone, 30×30mm, DICT_ARUCO_ORIGINAL)

| Marker ID | Miejsce | Rola | Uwagi |
|---|---|---|---|
| 0 | Baza robota (S1) | S1-base | **Nieruchomy** – punkt odniesienia układu |
| 1 | Oś serwa S2 | S2-shoulder | Rotuje wraz z S2 |
| 2 | Oś serwa S3 | S3-elbow | Rotuje wraz z S3 |
| 3 | Końcówka szczypiec | gripper-tip | **Śledzony w track_pen** (x = pozycja grippera) |
| 4 | Marker długopisu | pen-target | **Cel chwytu** (x = pozycja pióra) |

### Kalibracja (config/aruco_calibration.json)

Zapisana krzywa `gripper_curve`: 24 punkty S2 → x_grippera z sesji kalibracyjnej
(S2: 155→25, krok 5°). Używana do interpolacji `green_ref` gdy ID=3 niewidoczny.

> ⚠️ Zakres sweepowania zmieniony na S2: 90→10°. Przy najbliższej okazji wykalibruj ponownie
> aby uzupełnić krzywą dla zakresu S2=10–25° (`calibrate.py --step 5`).

Aby przekalibrować (po zmianie mechaniki / nowym montażu):
```bash
.venv/bin/python python/tools/calibrate.py --step 5
```

### Tester live
```bash
/Users/spaghetti/miniconda3/bin/python3 python/tools/aruco_test.py
# q=quit  s=save  p=print stats  i=overlay  +/-=brightness
```

### Kluczowe parametry (config/robot_config.py)

| Parametr | Wartość | Opis |
|---|---|---|
| `TRACK_S2_START` | 90° | pozycja startowa S2 (połowa zakresu) |
| `SCAN_S2_END` | 10° | maksymalne wysunięcie (firmware MIN=10°) |
| `TRACK_S3_RATE` | 1.0 | stopni S3 na 1° S2 |
| `AIM_TOL_PX` | 30 px | tolerancja wyrównania ID=3 nad ID=4 |
| `SONAR_MAX_CM` | 28.0 cm | max dystans wyzwalający chwyt |
| `GRAB_S3_LOWER` | 14° | tilt szczypiec w dół przed zamknięciem |


> Pełna dokumentacja sprzętu i architektury: README.md + HARDWARE.md  
> **Ten plik jest wystawiany jako MCP Resource** (`file://robot-arm/agent-handoff`) –  
> agent ładuje go automatycznie przy starcie serwera. Aktualizuj go po każdym teście.


