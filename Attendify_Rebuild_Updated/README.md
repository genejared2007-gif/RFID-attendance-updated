# Attendify — Offline / Online RFID Attendance System

Attendify uses a Flask + MySQL web app and an ESP32 + RC522 reader. It supports administrator, professor/instructor, and student accounts.

## Prototype-defense features

- **Admin:** manage student records, assign RFID cards, create professor accounts, manage classes and departments, and review attendance.
- **Professor / instructor:** access assigned classes, add existing students, import class rosters from CSV or Excel `.xlsx`, manage attendance, excuse absences, and export an Excel attendance sheet.
- **Student:** create a portal account using student ID, name, and year level; view their own attendance by month or specific day. The student account is not an RFID credential.
- **RFID assignment stays with the admin:** students who create portal accounts must approach the admin. The admin opens Students → Scan card and assigns the student's RFID UID.
- **Online and offline card registration:** use Wi-Fi reader registration when the ESP32 can reach the local server; use USB reader registration when the reader is offline from Wi-Fi/internet.
- **Online and offline attendance:** Wi-Fi scans post to the server. When the server is unreachable, standalone ESP32 scans are saved in the reader's flash with their original class ID; USB/browser scans use the browser's local queue. The original class context is kept when syncing.
- **Three status LEDs + blue power light:** red = absent/error/unregistered; green = accepted/on time; yellow = late/offline saved/registration waiting; the RGB module's blue channel is the steady power indicator.
- **Buzzer:** different beep patterns for scan outcomes.
- **Light/dark mode:** saved in the browser.
- **Real device status:** the app displays server status, ESP32 Wi-Fi heartbeat status, and USB-reader connection separately.
- **Password show/hide:** available on sign-in, student registration, and password fields.

## Install / run on Windows

1. Install Python 3.11+ and MySQL.
2. Open MySQL Workbench and execute `database/schema.sql` for a new installation.
3. Copy `backend/.env.example` to `backend/.env` if you do not already have a working `.env`.
4. Set your local MySQL password, a long random `SECRET_KEY`, a separate `DEVICE_API_KEY`, and a bootstrap admin password of at least 10 characters in `backend/.env`. Do not put these values in screenshots or share them.
5. Run `run_windows.bat` and keep its terminal open.
6. Open `http://127.0.0.1:3000` in Chrome or Edge.

On startup, the backend runs safe, additive migrations for student year level, linked student accounts, and device heartbeat. Existing attendance records are not deleted by these migrations. The Excel export uses `openpyxl`, which is installed by `run_windows.bat` from `backend/requirements.txt`.

## First-time setup

1. Sign in using the administrator account configured in `.env`.
2. Create professor accounts.
3. Create departments, courses, and sections.
4. Create class records and assign a professor to each section.
5. Students can create their own portal account from the landing page using their ID number, full name, year level, and password. If the profile already exists from a roster import, the name must match the existing record.
6. A student must approach the admin to have an RFID card assigned. In Admin → Students, select **Scan card** beside the student's profile. The student portal does not assign cards.
7. Professors select their class, then use Students → **Import class roster** or **Assign an existing student**. Roster file headers must be `ID NO.`, `Name`, and `Year Level`. A sample CSV is available at `frontend/roster-template.csv`.

## Adding students as an instructor

Select a class at the top right, then open **Students**. Instructors (and the admin) can:

- **Add one student:** enter IDNO, Names and YrLevel. The student is created (if new) and enrolled in the class.
- **Import a class list:** upload an Excel `.xlsx` or CSV file with the columns **IDNO | Names | YrLevel**. Download the Excel or CSV template from the same page. The file may be comma-, semicolon- or pipe-separated, may have title rows above the header, and numeric IDs from Excel are handled. Blank rows are skipped and a duplicate ID in the file is processed once.
- Existing students are never overwritten from a file: their names, RFID cards and course links stay as they are (a missing year level is filled in). If a name in the file differs from the existing record, you are told which IDs.
- **RFID cards are assigned only by the admin, in person** (Students > Scan card). Students without a card show "Needs card" (admin) or "See admin" (instructor).

## Attendance sheet export (Excel)

Open **Attendance**, choose the class at the top right, set the **From** and **To** dates and click **Export attendance sheet (Excel)**. The workbook has:

- **Attendance Sheet:** one row per student, one column per class date. `P` present, `L` late, `E` excused (no fill), `A` absent (**red fill**). Totals per student use Excel formulas, so they update if you edit a cell.
- **Details:** every record with the time in and any excuse reason; absent rows are red.
- A day is only marked absent after that class's absent cutoff has passed, and never before the student was enrolled.

## Student accounts

Students create an account on the sign-in page with their **ID number, name, year level** and a password (10 or more characters). If an instructor already added that ID, the account links to that record when the name matches. After signing in, a student sees today's classes, and can view attendance by month or by a specific day. The portal tells the student to **see the administrator in person to register the RFID card**; only the admin can assign cards.

## RFID reader and USB / Wi-Fi workflow

The `esp32/rfid_attendance/rfid_attendance.ino` sketch supports:

- Wi-Fi standalone attendance scans and ESP32 flash queue when the server is unreachable.
- USB/browser attendance scanning and the browser's offline queue.
- USB RFID registration (`SCAN_CARD`) and Wi-Fi registration mode.
- Device class selection and time synchronization from the app/server.
- Reader heartbeat through `GET /api/device/mode`; the app considers the ESP32 online only while a recent heartbeat is received.

Use **USB reader** for offline UID registration when the ESP32 cannot reach the server. The local Attendify app and MySQL database must still be running to store the new student record. Use **Wi-Fi reader** when the ESP32 is connected to the same local network as the server.

## Hardware connection guide

Follow `HARDWARE_CONNECTION_GUIDE.md` for the complete connection table for your ESP32 expansion board, RC522, separate red/green/yellow LEDs, blue RGB power indicator, and buzzer. In brief:

- RC522: SS D21, SCK D18, MOSI D23, MISO D19, RST D22, VCC 3V3, GND GND.
- Red LED D26, green LED D27, yellow LED D33 (one 220–330Ω resistor in series with each LED).
- RGB blue power channel D32 (with a resistor if the module has none; sketch defaults to common-cathode).
- Buzzer signal D25, GND to GND.

Keep the RC522 on 3.3V. Do not connect GPIO pins or the RC522 to 5V.

## Useful pages

- **Students:** Admin registers and scans the card; professors can import/add students to their own classes.
- **Live Scan:** class attendance scanning and offline queue status.
- **Attendance:** daily class roster, excuse controls, print, and Excel export.
- **My Attendance:** student-only monthly or day-filtered view.
- **Status chips:** local server, recent ESP32 Wi-Fi heartbeat, USB connection, and pending browser scans.

## Notes

- Student self-registration is a basic prototype workflow, not identity verification by a university registrar. For a real campus deployment, use a school-controlled ID verification or approval step before granting student accounts.
- The app only shows absences for class days found in the class schedule and after the student's class enrollment date. This assumes the schedule days are maintained correctly.
- The blue LED is a power indicator, not a Wi-Fi indicator. Use the website's ESP32 status chip for live reader connectivity.
- Never share `.env` values or the device's Wi-Fi/API credentials.

## Before uploading the ESP32 sketch

Open `esp32/rfid_attendance/rfid_attendance.ino` and verify `WIFI_SSID`, `WIFI_PASSWORD`, `SERVER_URL`, and `DEVICE_API_KEY` against your current network and `backend/.env`. `SERVER_URL` must use the computer's current IPv4 address and port `3000` (for example, `http://192.168.1.25:3000`). The computer and ESP32 must be connected to the same local network for Wi-Fi mode. The computer's IPv4 address can change when the router or network changes, so do not assume an older address is still correct.

The uploaded project contains your local connection settings. Keep the ZIP and ESP32 sketch private; do not post them publicly or share screenshots that expose Wi-Fi or API credentials.


## The reader picks the class by itself (class timetable)

You no longer select a class for the reader, and the class IDs are **not** stored in the sketch. Each class assignment has days, a **start time and an end time** (set when assigning an instructor to a section). When a card is tapped, the ESP32 sends the card and the time; the server finds the class **that student is enrolled in that is in session at that moment** (taps up to 15 minutes before the start count for that class) and records on time, late or absent from that class's rules. Back-to-back classes (10:00, 2:30) switch by themselves, and two sections meeting at the same time are told apart by the student.

- The ESP32 downloads the weekly timetable every minute while online, so it also knows offline whether a class is in session. Outside class hours it plays the "no class" sound instead of saving the tap.
- Taps saved while offline are sent automatically over Wi-Fi when the server is reachable again. No browser is needed.
- Optional settings in `backend/.env`: `EARLY_SCAN_MINUTES` (default 15) and `DEVICE_ONLINE_SECONDS` (default 10).
- The Dashboard shows the reader's live status (online/offline, last heard from, Wi-Fi signal, saved taps, which class it is recording for) and today's schedule. The header chip updates every 3 seconds.
- Demo data: `py database\demo_seed.py` creates the Friday timetable, four instructors and eight demo students. See `FRIDAY_STANDALONE_DEMO_SETUP.md`.

## Light and dark mode

Use the theme button on the sign-in page or in the app header. The choice is remembered on that device.

## Prototype enclosure (hard materials)

See `HARDWARE_PROTOTYPE_BUILD_GUIDE.md` and the `hardware/` folder (3D-printable case, 1:1 lid template, parts list and assembly steps).
