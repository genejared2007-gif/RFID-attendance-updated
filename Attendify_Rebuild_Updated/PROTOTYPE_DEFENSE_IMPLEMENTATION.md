# Attendify — Prototype Defense Implementation

This package combines the prototype-defense web application/backend with the latest yellow-power-LED + RGB + passive-buzzer ESP32 firmware.

## Professor's requirements represented in this build

- Student role: student account registration with student ID, name, and year level; student-only daily/monthly attendance view.
- RFID assignment remains an admin task; students are told to approach the administrator for card assignment.
- Public landing page before sign-in, including student account registration.
- Passive buzzer sound patterns for attendance/device outcomes (firmware feedback routines).
- Hardware indicator plan: separate yellow power LED plus RGB red/green/blue status channels.
- Light/dark theme toggle.
- Professor roster import from CSV or Excel `.xlsx` with ID NO., Name, and Year Level columns.
- Professor attendance export to `.xlsx`, with absent cells/rows highlighted red and present/excused not red-filled.
- Password show/hide controls.
- Device status uses ESP32 heartbeat/last-seen information rather than only server availability.

## Current hardware pins

- RC522: SS/SDA GPIO21, SCK GPIO18, MOSI GPIO23, MISO GPIO19, RST GPIO22, VCC 3.3V, GND GND.
- Yellow power LED: GPIO33 through its own 220–330 ohm series resistor; short leg to GND.
- RGB module (common-cathode assumption): Red GPIO26, Green GPIO27, Blue GPIO32. Use a current-limiting resistor per channel unless the module already has resistors.
- Two-pin passive buzzer: long (+) to GPIO25, short (-) to GND. Direct GPIO drive is suitable only for a low-current piezo buzzer. A magnetic or higher-current buzzer requires an appropriate driver circuit. Do not connect the buzzer to the extender's V pin in this direct-drive arrangement.

## Important setup checks

1. Confirm the RGB module is common-cathode before using the default firmware setting `RGB_COMMON_ANODE false`. If common-anode, set it to `true` and verify its common pin is connected to the appropriate supply.
2. Confirm the ESP32 sketch's Wi-Fi SSID/password, `SERVER_URL`, and `DEVICE_API_KEY` match your current local network and backend `.env` values. The server URL must use the computer's current LAN IPv4 address and port 3000.
3. Keep the RC522 on 3.3V. Never feed it 5V.
4. The yellow GPIO LED indicates firmware-running status, not raw USB power before firmware starts.
5. The buzzer code changes tone/pattern, not physical maximum loudness. Do not exceed the buzzer's rated voltage/current.
6. Back up the current folder before replacing it. The database schema includes migrations; review the README before running SQL. Do not drop the database unless you intentionally want to erase test data.

## Validation note

Python and JavaScript syntax can be checked locally with the included instructions. The ESP32 sketch still needs to be compiled in Arduino IDE and tested on the actual board; hardware behavior cannot be guaranteed from a software-only check.
