# Attendify — Prototype Defense Update

This update extends the existing Flask + MySQL + ESP32 project. It preserves the prior class-based attendance flow and online/offline scan queues.

## Included changes

- Student portal account registration using student ID, full name, year level, and password; students can view their own attendance by month or selected day.
- RFID card assignment remains an admin action from Students → Scan card. The student portal does not assign or change RFID UIDs.
- Landing page, light/dark theme toggle, and show/hide password controls.
- Professor class roster import from CSV or Excel `.xlsx` with `ID NO.`, `Name`, and `Year Level` columns.
- Attendance Excel export for the selected class and date, with absent rows filled red and present/late/excused rows left without a red fill.
- Device status based on a recent authenticated ESP32 heartbeat, shown separately from server and USB connection status.
- Three separate status LEDs plus the RGB module blue power indicator, and buzzer feedback patterns.
- Additive backend schema migrations for student accounts, year level, and device heartbeat. The update does not intentionally delete existing attendance records.

## Hardware mapping in the updated ESP32 sketch

- RC522: SS 21, SCK 18, MOSI 23, MISO 19, RST 22, VCC 3V3, GND GND.
- Red LED: GPIO 26 with its own 220–330Ω series resistor.
- Green LED: GPIO 27 with its own 220–330Ω series resistor.
- Yellow LED: GPIO 33 with its own 220–330Ω series resistor.
- RGB blue power channel: GPIO 32; use a series resistor if the module does not already include one. Sketch default assumes common cathode.
- Buzzer signal: GPIO 25; GND to common GND. Passive piezo is preferred for distinct tones.

See `HARDWARE_CONNECTION_GUIDE.md` before wiring.

## Validation performed

- `python -m py_compile backend/app.py` — passed.
- `node --check frontend/app.js` — passed.
- `node --check frontend/scanner.js` — passed.
- `openpyxl` import — passed (version 3.1.5).
- Arduino firmware compile and physical tests — not performed in this environment. Upload and test the sketch on the actual ESP32/RC522 hardware before relying on the indicators in a live demo.

## Important setup checks

- Confirm `SERVER_URL` in the sketch uses the computer's current LAN IPv4 address and port 3000.
- Confirm the Wi-Fi name/password in the sketch and `DEVICE_API_KEY` match your local setup.
- Confirm the RGB module's common pin (common cathode vs common anode) before powering it. The guide and sketch default to common cathode.
- Student self-registration is a prototype workflow, not official campus identity verification. For production, restrict accounts to verified school roster records or an approval process.
