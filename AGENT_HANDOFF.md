# Agent Handoff – Robot Arm MCP Project

> Pełna dok. sprzętu i okablowania: **HARDWARE.md**  
> Ogólny opis systemu: **README.md**

---

## Stan projektu (27.02.2026 – STABILNY ✅)

- Firmware: skompilowany i wgrany, komunikacja OK
- MCP Server: **17 narzędzi**, stream MJPEG startuje **automatycznie** przy `track_object`
- **track_object() v2 – finalny algorytm** — S1 statyczne na 90°, S2+S3 sterowane wizyjnie:
  - S2 kontroluje zasięg (dx), S3 koryguje wysokość (above) niezależnie
  - Znacznik #0 jako skala referencyjna → stabilne przy zmianie nachylenia kamery
  - Potwierdzenie sonarem po chwycie (`held_home=true`)
- **Eksperymentalne (zarchiwizowane):** radar scan + dynamiczna korekcja S1 → `_archive/radar_and_s1_3d/`
- **System uczenia**: `learning_lesson_run` + `learning_lesson_confirm` + `learning_reset`
  - **Model: 7 udanych chwytów** (27.02.2026)
  - Adaptacyjny start S2 z modelu (skraca czas podejścia)
- Kalibracja: 24 punkty krzywej grippera zapisane w `config/aruco_calibration.json`
- Silnik S2 spalony → wymieniony (dawny S4). S4 hardwired, pin D10 nieaktywny.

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

## track_object() – algorytm v2 (od 27.02.2026)

```
Zmienne kluczowe (obliczane z klatki kamery):
  scale        = marker0.pixel_size / MARKER_SIZE_MM   [px/mm]
                 → stabilne przy zmianie nachylenia kamery (marker #0 = stały punkt odniesienia)
  dx           = marker4_x − marker3_x
                 +ve = obiekt dalej przed gripperem → zmniejszaj S2 (wysuń ramię)
  above        = marker4_y − marker3_y
                 +ve = gripper jest powyżej obiektu w obrazie = prawidłowa strona
  above_cm     = above / (scale * 10)
  TARGET       = GRAB_TARGET_ABOVE_MM * scale = 30mm*scale  [px]
                 gripper powinien być dokładnie 1 znacznik (30mm) nad obiektem

Faza 0 – otwórz gripper; start PenTracker + stream
Faza 1 – jedź do S1=90, S2=TRACK_S2_START (lub adaptive z modelu), S3=TRACK_S3_START
Faza 2 – pętla wizja-guided (co ~0,12s):
    Odczyt kamery: m3 (gripper, ID=3), m4 (obiekt, ID=4), m0 (baza, ID=0)
    FILTR: obie pary muszą być widoczne; jeśli nie – recovery step (extend S2 o 1°)

    S1 (yaw):   co S1_NUDGE_INTERVAL=15 klatek:
                  jeśli dostępne tvec (3D PnP): nudge S1 wg lateral_err = tvec4[X] − tvec3[X]
                  jeśli nie: sonar hill-climb przy dx wyrównane

    S2 (zasięg):
      dx > +TOL_X_PX  → S2-1 (wysuń), S3 śledzi trajektorię + korekcja
      dx < -TOL_X_PX  → S2+1 (cofnij), sprawdź sonar → grab jeśli blisko
      |dx| ≤ TOL_X_PX → przejdź do korekcji S3

    S3 (wysokość, niezależnie od S2 gdy |dx| ≤ TOL):
      above < TARGET − TOL_Y → S3-1 (tilt w górę, gripper wyżej)
      above > TARGET + TOL_Y → S3+1 (tilt w dół, gripper niżej)
      |above − TARGET| ≤ TOL_Y → sonar potwierdza → GRAB

Trigger grabu:  |dx| ≤ AIM_TOL_PX  AND  |above − TARGET| ≤ 40%*TARGET
Grab – tilt S3+GRAB_S3_LOWER → gripper_set(CLOSED) → home_hold
```

**Kluczowe różnice vs v1 (track_pen):**
| v1 (track_pen) | v2 (track_object) |
|---|---|
| S3 tylko przez trajektorię S2 | S3 niezależnie koryguje wysokość gdy|dx|≤TOL |
| `above=0.00cm` zawsze (bug skali) | `above` obliczane z `marker0.pixel_size` |
| S1 zablokowane na 90° | S1 koryguje yaw (3D tvec lub sonar) |
| Brak modelu uczenia | System uczenia z feedbackiem |
| Cel: wyrównanie x | Cel: gripper 30mm (1 znacznik) nad obiektem |

---

## System uczenia (od 27.02.2026)

```
learning_lesson_run()           – jedna próba chwytania + zapis do learning_pending.json
                                   Zwraca: run_result + "Czy udało się podnieść obiekt?"
learning_lesson_confirm(T/F, "feedback") – potwierdzenie wyniku z opcjonalnym opisem
                                   Tylko success=True trafia do learning_model.json
learning_lesson_pending()       – czy jest oczekujące potwierdzenie
learning_reset()                – czyści model i pending (reset nauki od zera)

Model: python/learning_model.json  (lista udanych chwytów z pozycją obiektu)
Adapter: przy starcie track_object szuka w modelu bliskiej pozycji obiektu
         i startuje od grab_s2+8 zamiast TRACK_S2_START (skraca podejście)
```

**Workflow uczenia:**
1. `learning_reset()` — raz, aby zacząć od zera
2. Ustaw obiekt **wprost przed ramieniem** (S1=90°)
3. `learning_lesson_run()` — uruchom próbę
4. LLM widzi wynik + **pyta** „Czy udało się podnieść obiekt?”
5. `learning_lesson_confirm(True, „np. chwyciło trochę za nisko”)` — tylko dla udanych
6. Powtarzaj od 3. — model będzie proponował lepszy start S2

**Status modelu: 7 udanych chwytów** (27.02.2026).

---

## Tryb produkcyjny — mały model (grab_object)

Gdy model uczenia jest wyuczony przez duży LLM, mały model potrzebuje tylko **jednego narzędzia**:

```
grab_object()   – złap obiekt (używa wyuczonego modelu do adaptive start S2)
                  Zwraca: {ok, grabbed, held_home, sonar_home_cm, model_size, message}
```

**Instrukcja dla małego modelu:**
1. Użytkownik mówi: „złap obiekt" / „chwyć" / „weź to"
2. Powiedz użytkownikowi: *„Ustaw obiekt przed ramieniem (marker #4 widoczny, ~20-30cm) i potwierdź"*
3. `grab_object()`
4. Odczytaj wynik:
   - `ok=true` + `held_home=true` → sukces: *„Złapałem!"*
   - `grabbed=true` + `held_home=false` → *„Chwyciłem, ale obiekt wypadł w drodze"*
   - `grabbed=false` → *„Nie widzę obiektu / obiekt za daleko"*

> `grab_object` **nie wymaga** `learning_lesson_confirm()` — brak pętli uczenia.
> Mały model nie powinien wywoływać `learning_*` ani `learning_reset`.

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

| Servo | Rola              | Status               | Zakres ruchu (track_object) |
|-------|-------------------|----------------------|-----------------------------|
| S1    | Obrót bazy (yaw)  | AKTYWNY              | **stałe 90°** (obiekt zawsze wprost) |
| S2    | Shoulder – ramię  | AKTYWNY (wymieniony) | **90° → 10°** (maleje – wysuwa się) |
| S3    | Elbow – łokieć    | AKTYWNY              | 60° → ≈5° (trajektoria + korekcja wysokości) |
| S4    | Nadgarstek        | **BRAK** – hardwired | brak                        |
| S5    | Chwytak           | AKTYWNY              | 85=otwarty, 135=zamknięty  |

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

## Narzędzia MCP (16 sztuk)

| Narzędzie | Opis |
|---|---|
| `status` | pozycje, tryb, uptime |
| `move_delta` | ruch delta |
| `gripper_set` | kąt chwytak (85–135) |
| `preset_go` | preset |
| `mode_set` | manual/auto |
| `ultrasonic_read` | sonar |
| `vision_detect_pen` | jednorazowa detekcja (legacy) |
| `vision_stream_start` | MJPEG na localhost:5800 |
| `vision_stream_stop` | zatrzymaj strumień |
| `arm_geometry_scan` | profil sonaru S2=100→155 w 5° krokach |
| `track_pen` | legacy – chwyt bez ArUco (backward compat.) |
| **`track_object`** | **główny algorytm v2: S2+S3 + above=30mm, S1=90°** |
| **`grab_object`** | **tryb produkcyjny — złap obiekt bez pętli uczenia** |
| **`learning_lesson_run`** | **jedna lekcja chwytania + pytanie o wynik** |
| **`learning_lesson_confirm`** | **potwierdź wynik lekcji (success + feedback)** |
| **`learning_lesson_pending`** | **sprawdź czy jest oczekujące potwierdzenie** |
| **`learning_reset`** | **reset całej nauki od zera** |
| `session_log_get` | ostatnie 10 eventów |

> Narzędzia **radar scan** (`arm_scan_radar`) i dynamiczne S1 są zarchiwizowane → `_archive/radar_and_s1_3d/`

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
| `TRACK_S2_START` | 90° | pozycja startowa S2 (adaptacyjnie obniżana przez model) |
| `SCAN_S2_END` | 10° | maksymalne wysunięcie (firmware MIN) |
| `TRACK_S3_RATE` | 0.5 | stopni S3 na 1° S2 (trajektoria bazowa); 0.5 = S3 nie spada na podłogę przy pełnym wysuwie |
| `AIM_TOL_PX` | 30 px | tolerancja dx (poziom), ~5mm przy typowej skali |
| `GRAB_TARGET_ABOVE_MM` | 30.0 mm | docelowa wysokość grippera nad obiektem (1 znacznik) |
| `MARKER_SIZE_MM` | 30.0 mm | fizyczny rozmiar każdego znacznika ArUco |
| `SONAR_MAX_CM` | 28.0 cm | max dystans wyzwalający chwyt |
| `GRAB_S3_LOWER` | 14° | tilt szczypiec w dół przed zamknięciem |
| `AIM_S1_SIGN` | 1 | (nieaktywny – S1 statyczne) |

> Narzędzia eksperymentalne (radar, dynamiczne S1): `_archive/radar_and_s1_3d/`  
> Pełna dokumentacja sprzętu i architektury: README.md + HARDWARE.md  
> **Ten plik jest wystawiany jako MCP Resource** (`file://robot-arm/agent-handoff`) –  
> agent ładuje go automatycznie przy starcie serwera. Aktualizuj go po każdym teście.


