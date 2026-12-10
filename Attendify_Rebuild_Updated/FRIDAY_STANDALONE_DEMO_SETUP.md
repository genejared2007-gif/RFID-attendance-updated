# Friday demonstration: ESP32 picks the class by itself

## The timetable

| Time (Asia/Manila) | Class that must be selected automatically |
|---|---|
| 7:30 to 10:00 AM | Data Structures and Algorithms |
| 10:00 to 11:30 AM | PATHFIT |
| 1:00 to 2:30 PM | Discrete Mathematics 2 |
| 2:30 to 4:00 PM | Embedded Systems |

This timetable now lives **in the database**, not in the sketch. `py database\demo_seed.py` creates it (meeting on Friday) together with four instructors and eight demo students. You can also build it by hand: Classes > Create class, then under each class assign an instructor to section 2A with the days and times above.

## How the reader decides

1. A card is tapped. The ESP32 sends the card number and its clock time to the server.
2. The server looks at the classes that student is enrolled in and picks the one in session at that time (taps up to 15 minutes before the start also count).
3. The result is recorded under that class and the ESP32 shows it with its light and buzzer.

Nothing is selected in the app, and no class IDs are typed into the sketch. At 10:00 and at 2:30 PM the class changes by itself because the timetable changes.

## Offline behaviour

- The ESP32 downloads the weekly timetable every minute while it can reach the server and keeps it in memory.
- If the server or Wi-Fi is down, a tap inside class hours is saved on the device with its time and sent automatically when the server returns. A tap outside class hours gets the "no class" sound and is not saved.
- If the ESP32 is restarted while offline it has no clock until Wi-Fi returns (no battery-backed clock), so it cannot save taps until then.
- If you have just added or changed a class and the reader has not downloaded the new timetable yet, online taps still work because the server decides.

## Preparing for Friday

1. In `backend/.env`, set `DEVICE_API_KEY`. In the sketch, set `WIFI_SSID`, `WIFI_PASSWORD`, `SERVER_URL` (your computer's current IPv4 address and port 3000) and the same `DEVICE_API_KEY`. Do not share these in chat or screenshots.
2. Start the server, then run `py database\demo_seed.py` once. Note the instructor password it prints.
3. Sign in as admin > Students. For each demo student click **Scan card** and tap a card (admin assigns cards in person).
4. Upload the sketch. In the Serial Monitor (115200) you should see `SCHEDULE_OK sessions=4`.
5. Open the Dashboard: the reader chip should say **Online**, and "Recording attendance for" shows the class in session.
6. Rehearsing on another day? Run `py database\demo_seed.py --days Mon,Tue,Wed,Thu,Fri` (it only adds what is missing; edit an assignment to change its days later).
7. Test one tap in each time window, then unplug the router for a minute, tap, restore it and watch the Dashboard "saved taps" count drop to 0.

## What the classes need

Every class assignment needs: days, start time, **end time**, grace minutes and absent cutoff (cutoff between the start and the end). Assignments created before this update have no end time: the app treats the absent cutoff as the end until you edit them and set one.
