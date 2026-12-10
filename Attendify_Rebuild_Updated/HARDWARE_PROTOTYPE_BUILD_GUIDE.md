# Building the reader in hard materials

The goal is to replace the loose breadboard and jumper wires with a rigid, closed reader box: the card is tapped on the lid, the lights and buzzer are fixed in the lid, and the electronics are held in place inside. This folder gives you the files for that. **The dimensions are typical values, not measurements of your parts**, so check the five measurements below before you print or cut.

## Files (folder `hardware/`)

| File | What it is |
|---|---|
| `attendify_reader_case.scad` | Parametric 3D-printable case (base + lid). Open in the free OpenSCAD, press F5 to preview, F6 then Export as STL. |
| `attendify_lid_template_1to1.svg` | The lid drawn 1:1 in millimetres. Red = cut or drill through, blue = mark only. Use it for laser cutting 3 mm acrylic or plywood, or print it at 100% and tape it on a lid to drill through. |

## Pick one build route

1. **3D print (best result).** Print the base and the lid in PETG or ABS (PLA is fine for a demo but softens in a hot car or classroom). 0.2 mm layers, 3 walls, 20% infill. Print the **lid first** as a test (about 30 minutes) and check the RC522 pocket and the LED holes before printing the base.
2. **Ready-made ABS project box plus a cut lid.** Buy a plastic project box of about 115 x 90 mm with 45 mm or more of depth, cut a new 3 mm acrylic or ABS lid using the SVG template (change the outline to match the box if it is different) and drill the box for the USB cable. No printer needed.
3. **Laser-cut acrylic or plywood.** Use the SVG for the lid and cut four sides and a base to the same outside size (112 x 92 mm), then glue or screw the corners.

## Measure these first (edit them at the top of the .scad file)

1. ESP32 expansion board: width and length in mm (`esp_w`, `esp_l`), with the USB connector facing the back wall.
2. Height from the table to the top of the tallest part when the ESP32 is plugged into the expansion board (`esp_stack_h`).
3. Where the board's corner screw holes are, measured from its edges (`esp_hole_inset`; use 0 if it has none and fix it with foam tape or hot glue).
4. The RC522 module width and depth (`rc_w`, `rc_d`; the usual blue board is 60 x 39 mm).
5. The USB plug you use: opening width and height (`usb_w`, `usb_h`).

## Parts

- Printed case or project box, with 4 self-tapping screws M3 x 8 mm for the lid
- 4 spacers or the printed standoffs under the ESP32 expansion board, 4 small screws if the board has holes
- 1 RGB LED module (result light) and 1 yellow LED (power), each with a 220 to 330 ohm resistor on every channel, plus 5 mm LED holders if you want them to clip in
- 1 passive piezo buzzer
- RC522 module, double-sided foam tape or a few dots of hot glue
- Heat-shrink tubing or hot glue to secure the jumper connections, a label for each wire
- USB cable and a 5 V phone charger; four self-adhesive rubber feet

Wire the parts exactly as in `HARDWARE_CONNECTION_GUIDE.md`. The pin assignments did not change.

## Assembly

1. **Lid first.** Press the RGB LED and the yellow LED into their holes (the RGB is the upper hole in the printed layout, the yellow below it). Glue the buzzer on the underside over the five small holes so the sound can come out.
2. **RC522.** Stick it in the pocket on the underside of the lid with the **chip side up toward the lid** and the soldered pins pointing down into the box. Do not put metal, a battery, foil or a thick sticker between the module and the lid: this is the reason the lid is only 3 mm thick with 1.8 mm over the antenna.
3. **Base.** Fix the ESP32 expansion board on the standoffs, USB connector toward the opening in the back wall.
4. **Wire it** following the connection guide, leaving enough slack in each wire to open the lid. Secure each jumper end with heat-shrink or hot glue so a knock cannot pull it loose, and make the grounds common.
5. **Close** the lid with the four screws. Put the rubber feet on the bottom, or screw the case to a wall through the two holes in the floor.
6. Mark **TAP CARD HERE** on the engraved ring (label, vinyl or permanent marker).

## Test before you present

- Power on: the yellow LED lights and the startup sound plays.
- Hold a card flat over the ring: it should read at 1 to 3 cm. If it reads only when the card touches the lid, the module is too far from the lid or something metal is close to it.
- Tap a registered card: the RGB light and buzzer pattern match the table in `BUZZER_WIRING_AND_SOUND_GUIDE.md`.
- Pull the router cable, tap, restore it: the saved tap is sent by itself and the dashboard count of saved taps returns to 0.

## What to tell your professor

The prototype now has a closed enclosure that fixes every component, protects the wiring, shows the tap zone, and keeps the antenna close to the card. Which material you used (printed PETG/ABS, ABS box or acrylic) is the "hard material" requirement.
