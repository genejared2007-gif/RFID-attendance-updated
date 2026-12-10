# Attendify — Passive Buzzer Wiring and Sound Patterns

## Wiring used by this firmware

For the two-pin passive buzzer described in the project conversation:

| Buzzer pin | ESP32 extender connection |
|---|---|
| Long pin (+) | **S — D25** (GPIO25 signal) |
| Short pin (−) | **G — GND** |
| V pin | **Not used** for this two-wire direct connection |

Disconnect USB power before moving wires. Do not connect the buzzer to 3.3V/5V in this direct-GPIO wiring. The sketch uses `tone()` on GPIO25 to create the alternating signal required by a passive buzzer.

**Hardware caution:** This direct connection is suitable only for a low-current piezo buzzer. A two-pin magnetic buzzer or a buzzer with a current requirement beyond the ESP32 GPIO capability needs an appropriate transistor driver and a supply matched to its rating. The buzzer's two pins and polarity alone do not prove its electrical type or current draw. Stop testing if the ESP32 resets, becomes unusually warm, or the buzzer behaves abnormally.

## Sound patterns in this firmware

| Event | Light (primary colours only) | Sound pattern |
|---|---|---|
| Startup | Yellow power LED on | Three rising notes |
| On-time / accepted scan | Green | Two short rising beeps |
| Late attendance | Blue | Two medium low-pitched beeps |
| Absent (tap after the cutoff) | Red | Two long low-pitched beeps |
| Excused (student already excused today) | Blue | Two quick beeps, then one long high beep |
| Already tapped (duplicate) | Red | One short beep |
| Card not registered | Red | Three short high-pitched beeps |
| No class in session for this student | Red | High tone sliding down to a low tone |
| Offline scan saved | Green | One longer beep, then one short beep |
| Registration accepted | Green | Two-part confirmation |
| Wi-Fi connected | none | Short rising chirp |
| Wi-Fi lost | none | Two low falling beeps |
| General error / wrong device key | Red | Four short low warning pulses |

## Important volume note

The ESP32 can change the buzzer's tone and timing, but software cannot increase the buzzer's physical maximum loudness. These patterns are intended to make conditions easier to distinguish, not to overpower the buzzer or make it uncomfortably loud. A genuinely louder output requires a correctly rated buzzer and, where needed, a suitable driver circuit. Do not increase the supply voltage beyond the buzzer's rating.

## Relevant pin assignments

- Yellow power LED: GPIO33 (220–330 Ω series resistor)
- RGB red: GPIO26
- RGB green: GPIO27
- RGB blue: GPIO32
- Passive buzzer: GPIO25
- RC522: SS 21, SCK 18, MOSI 23, MISO 19, RST 22; VCC 3.3V
