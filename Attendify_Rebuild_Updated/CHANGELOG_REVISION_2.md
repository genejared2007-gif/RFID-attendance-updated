# Revision 2 (after the defense)

Items requested by the professor, and where each stands.

| # | Request | Status in this version |
|---|---|---|
| 1 | Student role | Existed. Fixed: today's classes no longer show "absent" before the class cutoff; the portal shows today's classes and an RFID-card notice; the admin can filter "Needs an RFID card"; self-registration is rate limited. |
| 2 | Landing page | Expanded: how it works, a live timetable strip, reader signals, who uses it. |
| 3 | Hard-materials prototype | New: `hardware/` (3D-printable case, 1:1 lid template) and `HARDWARE_PROTOTYPE_BUILD_GUIDE.md`. |
| 4 | Buzzer for each condition | Every result has its own pattern. New: excused, no class in session, Wi-Fi connected, Wi-Fi lost. LEDs still use primary colours only. |
| 5 | Light/dark mode | Existed; unchanged. |
| 6 | Instructors add students from CSV/Excel | Fixed: the exact columns IDNO, Names, YrLevel were rejected before. New: add one student by hand, Excel/CSV templates, no overwriting of existing names. |
| 7 | Attendance sheet export | Now a sheet by date range (one column per class date); absent cells red, present/late/excused no fill; totals use formulas; a Details sheet. |
| 8 | Show/hide password | Existed on every password field; unchanged. |
| 9 | Real-time device status | The reader reports Wi-Fi signal, saved taps and firmware with each heartbeat; the dashboard and header chip update every 3 seconds and go offline after 10 seconds without a heartbeat. |
| - | Reader selects the class by timetable | New: replaces the hard-coded Friday class IDs in the sketch. Classes have an end time; the server picks the class from the student's enrolments and the tap time. |

Other fixes:
- Assigning an RFID card to a student no longer erases their year level.
- Saved taps are now sent by the ESP32 over Wi-Fi by itself (previously only a browser connected by USB could send them).
- The sketch's wrong-device-key response no longer discards saved taps.

Database changes are applied automatically at startup (no data is deleted): `classes.school_end`, and reader health columns on `devices`.
