# Attendify ESP32 + RC522 + LED + Buzzer Connection Guide

This guide matches the updated sketch in `esp32/rfid_attendance/rfid_attendance.ino` and the ESP32 expansion/adapter board in your December 8 photo.

## 1. What the four lights mean

- **Blue RGB channel:** power indicator only. It stays on while the ESP32 is powered. It does not mean Wi-Fi is connected.
- **Green LED:** accepted / on-time attendance scan.
- **Yellow LED:** late scan, offline-queued scan, or RFID registration mode.
- **Red LED:** absent result, unregistered card, or scan error.

The buzzer gives different sound patterns for normal, late, absent, duplicate, offline, and unregistered-card conditions. The Attendify website separately reports whether the server, Wi-Fi reader heartbeat, and USB reader are connected.

## 2. ESP32 expansion-board preparation

1. Insert the ESP32 DevKit into the expansion board with the USB connector facing the board's USB opening. Make sure every pin is aligned; do not force it.
2. Use the pin labels printed on the expansion board. `D26` means ESP32 GPIO 26, `D21` means GPIO 21, and so on.
3. Power the ESP32 from one USB connection while testing. Do not connect the barrel jack or a second power supply at the same time.
4. Use the board's **3V3** pin for the RC522. Do not connect the RC522 VCC to 5V.
5. Connect one ESP32 **GND** pin to the breadboard's negative rail. All modules must share this ground.

## 3. RC522 RFID reader wiring

| RC522 pin | Connect to expansion board |
|---|---|
| SDA / SS | D21 / GPIO 21 |
| SCK | D18 / GPIO 18 |
| MOSI | D23 / GPIO 23 |
| MISO | D19 / GPIO 19 |
| RST | D22 / GPIO 22 |
| 3.3V / VCC | 3V3 |
| GND | GND |
| IRQ | Leave unconnected |

The RC522's pin labelled **SDA** is used as the SPI chip-select / SS pin in this sketch. Keep the RC522 at 3.3V.

## 4. Three separate status LEDs on the breadboard

Use one **220Ω to 330Ω resistor in series with each LED**. For each LED, connect its longer leg (anode) to the GPIO through the resistor and its shorter leg / flat-side leg (cathode) to the breadboard GND rail.

| Separate LED | GPIO pin | Adapter-board label | Meaning |
|---|---:|---|---|
| Red | 26 | D26 | Absent / unregistered / error |
| Green | 27 | D27 | Accepted / on time |
| Yellow | 33 | D33 | Late / offline saved / registration waiting |

Do not connect an LED directly between a GPIO and GND without a resistor. Do not connect the LED anodes to 5V.

## 5. Blue RGB power indicator

Use only the **B / Blue** channel of your RGB module. Leave its red and green channels disconnected. The updated sketch uses GPIO 32 for the blue channel.

- RGB module B / Blue input → **D32 / GPIO 32** (through a 220Ω–330Ω resistor if the module does not already have a current-limiting resistor).
- RGB common cathode / `-` → GND.
- Leave the R and G channels unconnected.

The sketch assumes a **common-cathode** RGB module (blue turns on when GPIO 32 is HIGH). If your module is common-anode (`+` common pin), the blue channel needs the opposite logic. Do not guess the common pin: check the markings on the module first. In that case, change `POWER_BLUE_ACTIVE_LOW` to `true` in the sketch before uploading.

## 6. Buzzer

| Buzzer terminal | Connect to |
|---|---|
| `+` / SIG | D25 / GPIO 25 |
| `-` / GND | GND |

The sketch uses `tone()` to create different pitches, so a small passive piezo buzzer is the best match. If you have an active buzzer module, it may still beep but may not reproduce the different pitches exactly. Do not connect a large speaker or a high-current buzzer directly to an ESP32 GPIO.

## 7. Complete GPIO summary

| Device | ESP32 pin |
|---|---:|
| RC522 SS | GPIO 21 |
| RC522 SCK | GPIO 18 |
| RC522 MOSI | GPIO 23 |
| RC522 MISO | GPIO 19 |
| RC522 RST | GPIO 22 |
| Red LED | GPIO 26 |
| Green LED | GPIO 27 |
| Yellow LED | GPIO 33 |
| Blue RGB power channel | GPIO 32 |
| Buzzer | GPIO 25 |

## 8. Quick testing order

1. With power disconnected, check the RC522 and LED wiring against the tables.
2. Check that every LED has a series resistor and that all grounds are connected.
3. Connect USB power. The blue RGB channel should remain lit.
4. Open the Arduino Serial Monitor at **115200 baud** only for a quick hardware check, then close it before connecting Attendify through the browser's USB reader. Do not leave Arduino Serial Monitor and the browser connected to the same COM port simultaneously.
5. In Attendify, use the admin Students page and choose **Scan card**. For USB/offline registration, choose **USB reader** and tap the card. For Wi-Fi registration, choose **Wi-Fi reader** while the ESP32 can reach the local Attendify server.
6. In a class's Live Scan page, scan a registered and enrolled student card. Check the status LED and buzzer, then confirm the attendance record in the app.

## 9. Important operating notes

- **Offline attendance:** the ESP32 stores taps with their time and sends them over Wi-Fi by itself when the server is reachable again. The server files each one under the class that was in session at that time.
- **Offline RFID registration:** connect the ESP32 to the computer by USB and use **Scan card → USB reader**. This reads the UID locally and does not require Wi-Fi or internet. The local Attendify web app and database still need to be running to save the student record.
- **Online RFID registration:** use **Scan card → Wi-Fi reader** while the ESP32 can contact the local server over Wi-Fi.
- The blue power light only confirms that the board is powered. The website's **ESP32 Online / Offline** chip is based on the reader's recent server heartbeat.
- If your board labels a pin differently from this guide, stop and compare the actual GPIO number before connecting. Never use GPIO 34–39 for these LEDs; those pins are input-only on the ESP32.


## Final Attendify light and buzzer indicators

The separate yellow LED is the power indicator and stays ON while the ESP32 firmware is running. The RGB module is OFF while idle and uses only the three primary colors (red, green, blue). Do not combine channels to create other colors.

| Event | Light | Buzzer |
|---|---|---|
| ESP32 powered/running | Separate yellow LED ON | Silent after startup |
| Idle / waiting for a card | RGB OFF | Silent |
| On-time attendance | Green | 2 short rising beeps |
| Late attendance | Blue | 2 medium, lower-pitched beeps |
| Unregistered RFID card | Red | 3 short, high-pitched beeps |
| Absent attendance | Red | 2 long, low-pitched beeps |
| System/device error | Red | 4 rapid, low-pitched beeps |
| Duplicate scan | Red | 1 very short beep |
| Excused (already excused today) | Blue | 2 quick beeps, then 1 long high beep |
| No class in session for this student | Red | High tone sliding down to a low tone |
| Wi-Fi connected / lost | none | Rising chirp / two low falling beeps |
| RFID registration mode | Blue | Silent while waiting |
| RFID registration successful | Green | 2 rising confirmation beeps |
| Offline scan saved | Green | 1 long beep followed by 1 short beep |

The buzzer patterns distinguish the different red warning events while keeping the RGB color itself consistent.
