# Hardware – Robot Arm

> Ostatnia aktualizacja: 24.02.2026 – po wymianie S2 (spalony) na dawne S4

---

## Schemat łańcucha zasilania

```
Laptop MacBook Pro 2015
  │
  ├── USB-A ──────────────────────────────────────────────────  Arduino Uno R4 WiFi
  │                                                              (5V z USB, logika)
  └── USB-C ───┼
              │
Ladowarka 65W USB-C
  └── kabel USB-C ↔ USB-C (100W)
       └── PD Decoy Board (USB-C PD 2.0/3.0, 100W/5A)  →  wybrany profil: 20V
            └── DC-DC Buck/Boost Converter
                   wejście: 5.5–30V | wyjście: 0.5–30V, 4A, 35W, LCD
                   ► USTAWIONY NA: 7V / 3A
                        │
              7V (+) ───┼─────────────────────── [5× serwo MG996R, linia VCC]
                        │
             GND (−) ───┼─────────────────────── [5× serwo MG996R, linia GND]
                        │
                     └─────────────────────── Arduino GND pin  ← WSPÓLNA MASA!
```

## Wspólna masa – OBOWIĄZKOWE

**GND zasilacza serw (7V buck/boost) musi być połączony z GND Arduino.**

Zasilania są fizycznie oddzielne (5V USB dla Arduino, 7V dla serw), ale
mas tobyć wspólny punkt odniesienia dla sygnałów PWM.
Bez tego potencjał masy się rozjeżdża → serwa dosta ją nieprawidłowe sygnały PWM
→ losowe, niekontrolowane ruchy lub drgania.

```
Arduino GND pin ───────────────── (−) wyjście Buck/Boost
Arduino 5V      ── TYLKO USB, NIE podłączaj do 7V!
```

---

## Kondensatory filtrujące (na szynie 7V zasilania serw)

| Ilość | Typ             | Napięcie | Pojemność | Rola |
|------|-----------------|----------|-----------|------|
|  7×  | elektrolityczny | 25V      | 100 µF    | Filtr szerokopasmowy (piki prądu serw) |
|  4×  | elektrolityczny | 25V      | 4700 µF   | Bufor energii (wymienione z 2×100µF + 1×470µF) |
|  1×  | elektrolityczny | 25V      | 680 µF    | Bufor energii (główny) |
|  9×  | ceramiczny      | —        | 10 µF     | Filtr VF (szum przełączający Buck/Boost) |

Wszystkie kondensatory równolegle: (+) na szynę 7V, (−) na masę.

---

## Pinout Arduino → urządzenia

```
   Arduino Uno R4 WiFi
   ┌─────────────────────┐
   │  D5  ──────────────  Serwo S1  (PWM, sygnał żółty/pomarancz.)
   │  D6  ──────────────  Serwo S2  (PWM)
   │  D9  ──────────────  Serwo S3  (PWM)
   │  D10 ──────────────  Serwo S4  (PWM, aktualnie BRAK serwa – pin nieaktywny)
   │  D11 ──────────────  Serwo S5  (PWM, chwytak)
   │   D8 ──────────────  HC-SR04 TRIG
   │  D12 ──────────────  HC-SR04 ECHO
   │   A2 ──────────────  Przycisk pauzy (INPUT_PULLUP, joystick switch)
   │  GND ──────────────  GND Buck/Boost + GND serw + GND HC-SR04
   │  VIN / 5V ───────  NIE podłączone do zewn. zasilania
   └─────────────────────┘
```

## Podłączenie servomechanizmów MG996R

Każde serwo ma 3 przewody:

| Kolor  | Podłączenie |
|--------|-------------|
| Czerwony (VBEC / +) | Szyna 7V (+) Buck/Boost |
| Czarny / Brązowy (−) | Szyna GND wspólna |
| Żółty / Pomarańczowy (Signal) | Pin PWM Arduino (patrz tabela powyżej) |

## Podłączenie HC-SR04

| Pin HC-SR04 | Podłączenie |
|---|---|
| VCC | 5V (można z Arduino 5V, prąd ~15 mA) |
| GND | Wspólna masa |
| TRIG | Arduino D8 |
| ECHO | Arduino D12 |

Uwaga: HC-SR04 można zasilać z 5V Arduino (nie 7V).

---

## Aktualne przypisanie serw (po remoncie 24.02.2026)

| Nr | Rola | Pin | HOME | MIN | MAX | Status |
|----|------|-----|------|-----|-----|--------|
| S1 | Obrót bazy (yaw) | D5 | 90° | 20° | 160° | AKTYWNY |
| S2 | Ramię główne (shoulder) | D6 | 60° | 20° | 170° | AKTYWNY (wymieniony 24.02) |
| S3 | Łokieć (elbow) | D9 | 30° | 10° | 170° | AKTYWNY |
| S4 | Nadgarstek | D10 | — | — | — | **BRAK SERWA** – złącze na sztywno, pin nieaktywny |
| S5 | Chwytak | D11 | 90° | 80° | 130° | AKTYWNY (max 130° – ochrona przed spaleniem) |

**Historia S2/S4:**
Oryginalny silnik S2 (pin D6) spalił się wskutek długotrwałego przeciążenia.
Wstawiono na jego miejsce silnik, który wcześniej pełnił rolę S4.
Pozycja S4 jest teraz połączona na sztywno (brak swobodnego ruchu),
firmware ma `SERVO_ENABLED[3] = false` – pin D10 nie wysł PWM.

---

## Zabezpieczenia przed spaleniem serwa (firmware)

### 1. SERVO_MAX ograniczone
```cpp
const int SERVO_MAX[5] = {160, 170, 170, 160, 130};  // S5 max=130, nie 180
```

### 2. Auto-detach po bezczynności (8 sekund)
Po 8s bez ruchu firmały wywołuje `servo.detach()` na wszystkich serwach →
sygnał PWM znika → motor nie walczy ze sobą i nie pobiera prądu.
Nastepna komenda automatycznie ponownie podłącza PWM.
Log: `{"event":"idle_detach"}`

### 3. SERVO_ENABLED
```cpp
const bool SERVO_ENABLED[5] = {true, true, true, false, true};
```
S4 (index 3) ma `false` – firmware nigdy nie wysyła PWM na ten pin.

### 4. Soft startup (przy włączeniu Arduino)
Serwa włączają się jedno po drugim z pozycji `SERVO_LYING[]`,
płynnieprzesuwając się do `SERVO_HOME[]`.
Nie ma gwałtownego skoku całego ramienia przy włączeniu zasilania.

---

## Problem: serwa drżą gdy laptop się ładuje

**Przyczyna:** Pętla masy (ground loop). Zasilacz impulsowy ładowarki Apple
wprowadza szum przełączający na masę laptopa → przez USB trafia na GND Arduino
→ potencjał masy Arduino "pływa" względem masy zasilacza serw
→ serwa widzą błędne sygnały PWM.

**Rozwiązania (od najprostszego):**

1. **Odepnij ładowarkę** podczas pracy robota (najprost sze)
2. **Sprawdź wspólną masę** – GND Arduino ↔ GND buck/boost (kablem bezpośrednio)
3. **Izolator USB** (np. ADuM3160) – galwaniczna separacja między laptopem a Arduino
4. **Ferryt na kablu USB** przy złączu Arduino (częściowe)
5. **Zasilaj Arduino z buck/boost** → regulator LDO 7V→5V → pin `5V` Arduino
   (laptop tylko do programowania, nie zasila Arduino na co dzień)

---

## Kamera (detekcja długopisu)

- MacBook Pro 2015, wbudowana kamera (index 0)
- Zamocowana z boku sceny, pań trzy na robot
- Wykrywa długopis przez filtr HSV (kolor kaptuczka)
- **Uwaga:** otwarta w P ython jako `cv2.VideoCapture(0)` – tylko jeden proces może ją używać naraz
- Strumień MJPEG dostępny na `http://localhost:5800/` po wywołaniu `vision_stream_start()`

---

## Łańcuch zasilania serw

```
Ładowarka USB 65W
  └─ kabel USB-C ↔ USB-C (100W)
       └─ PD Decoy Board (100W 5A, USB-C PD 2.0/3.0) → ustawiona na 20V
            └─ DC-DC Buck/Boost Converter (5.5–30V → 0.5–30V, 4A, 35W, LCD) → ustawiony na 7V 3A
                 └─ kabel zasilający → 5x serwo MG996R
```

## Zasilanie Arduino

Arduino Uno R4 WiFi zasilane z portu USB laptopa (MacBook Pro 15" 2015).

## Kondensatory filtrujące (na linii 7V zasilania serw)

| Ilość | Typ           | Napięcie | Pojemność |
|-------|---------------|----------|-----------|
|  8×   | elektrolityczny | 25V    | 100 µF    |
|  4×   | elektrolityczny | 25V    | 4700 µF   |
|  1×   | elektrolityczny | 25V    | 680 µF    |
|  9×   | ceramiczny      | —      | 10 µF     |

## Podłączenie GND – WAŻNE

**Masa Arduino i masa zasilacza serw muszą być ze sobą połączone.**

Napięcia zasilania są oddzielne (5V USB dla Arduino, 7V dla serw), ale GND musi być wspólne dla całego układu — bez tego Arduino i serwa nie mają wspólnego punktu odniesienia dla sygnałów PWM, co powoduje losowe, niekontrolowane ruchy serw.

```
Arduino GND ──────────────── GND (–) wyjście Buck/Boost
Arduino 5V  ──── (tylko USB, NIE łączyć z 7V)
```

## Problem: serwa szaleją przy podłączeniu laptopa do ładowania

**Przyczyna:** Pętla masy (ground loop). Zasilacz impulsowy ładowarki Apple wprowadza szum przełączający i prądy upływnościowe na masę laptopa, które przez USB trafiają na masę Arduino. Potencjał masy Arduino zaczyna "pływać" względem masy zasilacza serw → serwa widzą błędne sygnały PWM.

**Rozwiązania (od najprostszego):**

1. **Sprawdź wspólną masę** – upewnij się, że GND Arduino jest połączone z GND (–) buck/boost. Często to wystarczy.
2. **Izolator USB** (np. na ADuM3160) – wstawiony między laptopa a Arduino, przerywa pętlę masy galwanicznie. Laptop może dalej ładować.
3. **Zasilaj Arduino zewnętrznie** – dodaj mały regulator LDO (7V → 5V lub 7805) zasilany z buck/boost i podaj 5V na pin `5V` Arduino. Laptop pełni wtedy tylko rolę programatora.
4. **Ferryt na kablu USB** – nawleczony rdzeń ferrytowy przy złączu Arduino redukuje szum (rozwiązanie częściowe).

## Pinout serw

| Serwo | Pin Arduino | HOME | MIN  | MAX  |
|-------|-------------|------|------|------|
| #1    | D5          | 90°  | 20°  | 160° |
| #2    | D6          | 90°  | 45°  | 145° |
| #3    | D9          | 90°  | 20°  | 160° |
| #4    | D10         | 90°  | 20°  | 160° |
| #5    | D11         | 90°  | 0°   | 180° |

Przycisk awaryjnej pauzy (joystick switch): pin **A2**
