# Prototype Defense Test Checklist

## Web application
- [ ] Landing page appears before login.
- [ ] Student can register with ID number, full name, year level, and password.
- [ ] Student account cannot assign an RFID UID; admin performs UID assignment.
- [ ] Student sees only their own attendance and can filter by month/day.
- [ ] Light/dark toggle works and persists after refresh.
- [ ] Password show/hide works on login and registration.
- [ ] Professor can import CSV and `.xlsx` rosters with ID NO., Name, Year Level.
- [ ] Professor can export class attendance to Excel.
- [ ] Absent entries are red-filled; present/excused entries are not red-filled.
- [ ] Device online/offline status changes based on ESP32 heartbeat.

## Hardware
- [ ] RC522 powered from 3.3V only.
- [ ] Yellow LED on GPIO33 has its own 220–330Ω series resistor.
- [ ] RGB channels: R=26, G=27, B=32, with suitable current limiting.
- [ ] Passive buzzer long pin to GPIO25 and short pin to GND (only if low-current piezo type).
- [ ] ESP32 firmware compiles and uploads successfully.
- [ ] On-time, late, absent, unregistered, duplicate, offline-save, and registration feedback are tested.
- [ ] Online scan and offline queue/sync are both tested.

## Before demonstration
- [ ] Confirm the current computer IPv4 address in `SERVER_URL`.
- [ ] Confirm Wi-Fi credentials and device API key match the backend settings.
- [ ] Confirm all student/class test data is appropriate for the demonstration.
- [ ] Keep a backup of the working project and database.
