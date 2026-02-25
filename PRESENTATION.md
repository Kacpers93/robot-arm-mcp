# Prezentacja projektu — Autonomiczne Ramię Robotyczne z MCP + LLM

> Projekt łączy oba tematy zaliczeniowe w jeden spójny system.

---

## Cel projektu

Zbudować ramię robotyczne, które **samodzielnie wyszukuje i chwyta długopis** leżący na stole — bez podawania mu współrzędnych ani ręcznego sterowania serwami. Decyzje o tym, kiedy i jak się ruszyć, podejmuje agent LLM (GitHub Copilot) korzystając z narzędzi MCP. Kamera MacBooka dostarcza dane wizyjne w czasie rzeczywistym.

**W jednym zdaniu:** LLM widzi przez kamerę (ArUco markers), myśli, i wykonuje tool-calle które fizycznie poruszają serwomechanizmami.

---

## Pokrycie wymagań projektowych

### Projekt 1 — Arduino + MCP (smart home)

| Wymaganie | Realizacja w projekcie |
|---|---|
| Konkretny, sensowny cel | Autonomiczny chwyt obiektu — nie demo serwem |
| Komendy MCP (min. 3) | **12 narzędzi MCP** (status, move_delta, track_pen, gripper_set, …) |
| Sterowanie serwomechanizmem | 4× MG996R (S1 obrót bazy, S2 ramię, S3 łokieć, S5 chwytak) |
| Min. 1 struktura danych | Kolejka log zdarzeń (JSONL), mapa presetów, krzywa kalibracyjna (24 punkty) |
| Rozdzielona architektura | `mcp.cpp` / `logic.cpp` / `hardware.cpp` + osobny Python MCP server |
| Tryb ręczny i automatyczny | `mode_set("manual")` / `mode_set("auto")` — firmware obsługuje oba |
| Reakcja na zdarzenia | Sonar trigger, koniec zakresu, wyrównanie wizyjne, pauza przyciskiem |
| Czytelny stan systemu | `status()` zwraca JSON: pozycje, tryb, uptime, last event |
| Dane w JSON | Każda komenda i odpowiedź = ustrukturyzowany JSON |
| Interfejs użytkownika | VS Code Agent Mode (GitHub Copilot) — klient MCP |

### Projekt 2 — LLM widzi przez MCP

| Wymaganie | Realizacja w projekcie |
|---|---|
| LLM steruje przez tool-calle | GitHub Copilot wywołuje narzędzia MCP (track_pen, vision_detect_pen, arm_geometry_scan) |
| Analiza obrazu z kamery | ArUco marker detection (OpenCV 4.12, DICT_ARUCO_ORIGINAL) — 5 markerów na robocie |
| Sensowny cel | Autonomiczny chwyt — LLM nie zgaduje pozycji, pyta narzędzia wizji i sonaru |
| Logika rozdzielona od UI | MCP server (Python) ≠ serial bridge ≠ vision tool ≠ Arduino firmware |
| Host/orchestrator | VS Code Agent Mode pełni rolę hosta — odpytuje Copilot, wykonuje tool-calle, odbiera wyniki |
| Realna logika | LLM nie wymyśla "co widzi kamera" — narzędzia zwracają twarde dane (x, dx, dist_cm) |

---

## Architektura systemu

```
┌─────────────────────────────────────┐
│   GitHub Copilot (LLM)              │  ← "mózg" — decyduje co wywołać
│   VS Code Agent Mode                │
└────────────────┬────────────────────┘
                 │ MCP tool-calls (stdio JSON)
┌────────────────▼────────────────────┐
│   python/mcp_server.py              │  ← MCP server, 12 narzędzi
│   python/vision_tool.py             │  ← kamera, ArUco, MJPEG stream
│   python/serial_bridge.py           │  ← tłumacz JSON ↔ Serial
└────────────────┬────────────────────┘
                 │ USB Serial 115200 baud (JSON)
┌────────────────▼────────────────────┐
│   Arduino Uno R4 WiFi               │
│   ├── mcp.cpp    (parser JSON)      │
│   ├── logic.cpp  (presety, stany)   │
│   └── hardware.cpp (serwa, sonar)   │
└────────────────┬────────────────────┘
                 │ PWM / GPIO
         4× MG996R + HC-SR04
```

**Dlaczego tak:** każda warstwa robi jedno — Arduino nie zna MCP, Python nie zna mechaniki serwa, LLM nie zna adresów portów. Awaria jednej warstwy nie psuje reszty.

---

## Markery ArUco — "oczy" systemu

Na robocie przyklejone 5 markerów (30×30mm, DICT_ARUCO_ORIGINAL):

| ID | Miejsce | Co mówi systemowi |
|----|---------|-------------------|
| 0 | Baza (S1) | Nieruchomy punkt odniesienia |
| 1 | Oś S2 | Obrót ramienia |
| 2 | Oś S3 | Obrót łokcia |
| **3** | **Końcówka grippera** | **Gdzie jest chwytak (x w klatce)** |
| **4** | **Długopis** | **Gdzie jest cel (x w klatce)** |

Kamera zamontowana z boku — oś X kamery = głębokość w scenie. Gdy `x(ID=3) ≈ x(ID=4)` → gripper jest nad piórem → chwyt.

**Dlaczego ArUco zamiast HSV/kolorów:** unikalny ID, odporność na zmienne oświetlenie, nie myli się ze skórą ani innymi przedmiotami.

---

## Algorytm track_pen() — jak robot chwyta

```
1. Otwórz gripper → pozycja startowa S2=90°
2. Pętla wizja-guided (max 200 kroków):
   - Odczyt kamery: x ID=3 (gripper), x ID=4 (długopis)
   - dx = pen_x − gripper_x
   - dx > 30px  → S2 -= 1° (wysuwaj ramię)
   - |dx| ≤ 30px → sonar → odległość ≤ 28cm → GRAB
   - dx < -30px → cofnij S2 += 1°
   - Co 8 kroków: kontrolny odczyt sonaru (backup trigger)
3. GRAB:
   - S3 += 14° (tilt w dół — chwyta trzon, nie końcówkę)
   - Gripper zamknięty (135°)
   - Powrót do home_hold
```

**Dlaczego dwa czujniki (kamera + sonar):** kamera daje wyrównanie lateralne (lewo-prawo), sonar daje dystans (przód-tył). Samo wyrównanie kamerą nie wystarczy — można trafić w linię ale z odległości 50cm. Samo sonar nie wystarczy — chwytak musi być naprzeciwko długopisu, nie obok.

---

## Narzędzia MCP (12 sztuk)

| Narzędzie | Typ | Opis |
|---|---|---|
| `status` | query | Pozycje serw, tryb, uptime |
| `move_delta` | action | Ruch delta każdego serwa (z walidacją limitów) |
| `gripper_set` | action | Ustaw chwytak na konkretny kąt |
| `preset_go` | action | Jedź do presetu (home, reach_center, …) |
| `mode_set` | control | Przełącz manual/auto |
| `ultrasonic_read` | sensor | Odczyt HC-SR04 w cm |
| `vision_detect_pen` | vision | Jednorazowa detekcja ArUco (snapshot) |
| `vision_stream_start` | vision | Uruchom live MJPEG stream (http://localhost:5800/) |
| `vision_stream_stop` | vision | Zatrzymaj stream |
| `arm_geometry_scan` | scan | Profil zasięgu — sweep S2 z odczytem sonaru i kamery co 5° |
| `track_pen` | autonomous | Pełny autonomiczny chwyt (wizja + sonar) |
| `session_log_get` | log | Ostatnie 10 zdarzeń z timestampami |

---

## Rozdzielona architektura (firmware)

```
main.cpp      → tylko setup() i loop(), ~20 linii
hardware.cpp  → serwa, sonar, ruch fizyczny — nie zna MCP
logic.cpp     → presety, stany, auto-mode — nie zna sprzętu bezpośrednio
mcp.cpp       → parser JSON, routing komend — nie zawiera logiki biznesowej
```

**Dlaczego:** profesor sprawdza czy całość nie siedzi w jednym pliku. Tutaj każdy plik ma jedną odpowiedzialność — modyfikacja prędkości serw nie dotyka logiki presetów.

---

## Parametry systemu (config/robot_config.py)

Jedyne miejsce gdzie zmienia się parametry — zarówno dla firmware C++ (generowany `config_generated.h`) jak i dla Pythona. Przykłady:

```python
TRACK_S2_START = 90       # pozycja startowa ramienia
SCAN_S2_END    = 10       # max wysunięcie (firmware MIN = 10°)
AIM_TOL_PX     = 30       # tolerancja wyrównania [px]
SONAR_MAX_CM   = 28.0     # max dystans wyzwalający chwyt
GRAB_S3_LOWER  = 14       # tilt w dół przed chwytem [°]
```

**Dlaczego:** jeden plik = jedno miejsce naprawy. Zmiana tolerancji nie wymaga szukania jej w 5 plikach.

---

## Zabezpieczenia firmware

| Zabezpieczenie | Opis |
|---|---|
| **Limity serw** | Każda komenda `move_delta` sprawdzana przed ruchem — Arduino odrzuca ruch poza zakresem |
| **S4 = nieaktywny** | `SERVO_ENABLED[3]=false` — pin D10 nigdy nie dostaje PWM (brak silnika fizycznie) |
| **Idle-detach (8s)** | Po 8s bez ruchu `servo.detach()` — silnik nie grzeje się w bezruchu |
| **Soft startup** | Przy włączeniu każde serwo wstaje osobno z pozycji leżącej — bez szarpnięcia |
| **Wspólna masa** | GND zasilacza 7V połączony z GND Arduino — bez tego serwa dostają błędne sygnały PWM |

---

## Demo — co pokazać profesorowi

1. **`status()`** → pokazuje JSON ze stanem (pozycje, tryb, uptime)
2. **`vision_stream_start()`** → otwiera http://localhost:5800/ — widać markery ArUco w czasie rzeczywistym
3. **`mode_set("manual")` + `move_delta`** → ręczne przesunięcie serwa, status zmieniony
4. **`track_pen()`** z położonym długopisem → autonomiczny chwyt:
   - Ramię startuje na S2=90°
   - Log pokazuje `pen_x`, `green_x`, `dx` krok po kroku
   - Tilt S3+14° przed chwytem
   - Powrót do `home_hold` z długopisem
5. **Inne położenie długopisu** → kolejny `track_pen()` — system radzi sobie bez rekonfiguracji

---

## Wyniki testów

| Test | Wynik |
|---|---|
| Długopis w pozycji bliskiej | ✅ Chwyt (S2=45°, dx=+9px, sonar=7.9cm) |
| Długopis w pozycji dalszej | ✅ Chwyt (S2=38°, dx=+24px, sonar=8.3cm) |
| Długopis trzymany w ręce (drżenie) | ✅ Chwyt (S2=42°, pen_x wahał się 647–721px) |
| Różne pozycje lateralne | ✅ System dostosowuje sweep bez rekonfiguracji |

**Robustność na drżenie ręki:** `pen_x` (ID=4) aktualizowany w każdym kroku pętli — przesunięcia pióra o ~70px w osi głębokości są kompensowane na bieżąco.
