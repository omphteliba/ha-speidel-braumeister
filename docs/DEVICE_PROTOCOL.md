# Braumeister Device ↔ Cloud Protocol

Reverse-engineered from a packet capture of a Braumeister talking to the My Speidel
cloud (Fritzbox packet capture, 2026-10-30, ~5.5 minutes, 281 requests).
Everything marked *hypothesis* is inferred from a single capture and needs confirmation.

Device used for the capture:

| Property | Value |
|---|---|
| Firmware | `V1.1.27 Sep 12 2018` |
| WLAN module | Redpine Signals (MAC OUI `00:23:A7`) |
| Local services | none — all 65535 TCP ports closed/filtered, device is client-only |
| Power saving | WLAN drops off the network intermittently; first ping after idle takes ~250 ms |

## Transport

- **Plain HTTP, no TLS**: `POST http://api2.myspeidel.com/braumeister/connect` (port 80).
- One short-lived TCP connection per request.
- Interval: ~1.2 s on average, up to ~5 s.
- Request body is URL-encoded (`%20` for spaces, etc.); the first `=` separates the
  message type from the payload.
- No DNS query was seen during the capture, so it is still open whether the device
  resolves `api2.myspeidel.com` or uses a hard-coded IP. Capture a device power-cycle
  to find out — this decides whether a DNS override can redirect it.

## Device → Server

All messages share the same envelope:

```
<type>=<firmware>;<device_id>;<unix_time>;<payload>;<constant>;<signature>
```

| Field | Example | Notes |
|---|---|---|
| `firmware` | `V1.1.27 Sep 12 2018` | |
| `device_id` | `1234567890ABCDEF` | 16 hex chars, the "long UUID" |
| `unix_time` | `1793383969` | Device clock, seconds since epoch (UTC). Previously misnamed `session_id` in the code |
| `payload` | see below | |
| `constant` | 8 hex chars | Same value in every message of one device |
| `signature` | 8 hex chars | Changes per message. Not CRC32/Adler32/MD5/SHA1/SHA256 of any obvious substring — probably keyed. A local server does not need to verify it |

### `bm_stat` — status (sent continuously)

Payload is 19 fields separated by `X`:

```
0X18:12XCX101X-1000X 24.5X4800X82X1X0X0X0X0XEMSRXphX000X0X0X0
```

| Pos | Observed values | Meaning |
|---|---|---|
| 0 | `0` | Display language (MySpeidel `language`; `0` = German). Not used by the integration |
| 1 | `18:12` | Device clock, HH:MM (as shown on the display) |
| 2 | `C`, `F` | **Temperature unit** as set on the device. With `F`, fields 4 and 5 are in °F (seen live: 33.0 °C → `91.5`, target 40 °C → `1040`); the parser converts them to °C. The recipe list (`rz`) then is in °F too (e.g. mash-in `104`, boil `217`) although it carries no unit itself; it is converted with the unit from the status message |
| 3 | `101`, `2xxx`, `3xxx`, `4006`, `4007`, `6010` | **State / screen code** (see below) |
| 4 | `-1000`, `0`, `380`…`1030` | **Target temperature × 10**; `-1000` = none, `0` between steps (shown as 0 °C, like MySpeidel's web interface). Only meaningful during a program (2xxx/3xxx) or manual mode (4xxx); in menus (101, 8xxx, 6010, 0) it still holds the last program's target – after a °F→°C switch even in °F – and the parser ignores it |
| 5 | ` 24.5` | **Current temperature** in °C (leading space, 0.5 °C steps) |
| 6 | `4800`, `4500`, `1200`, `900`, `60`, `0` | **Duration of the current program step in seconds**: rest (`60` for a 1-min rest, `4500` for 75 min), boil (`1200` for 20 min). Set when the step is entered (`2800`/`2810`, `3010`). Outside timed steps it keeps the boil time of the selected recipe. Remaining time = field 6 − field 7 during `2820` (rest) and `3070` (boil) |
| 7 | `0`…`167` | **Seconds since the current state was entered**, resets on state change |
| 8 | `0`…`9` | Number of recipes on the device (up to 9; seen with 6). Dropped to 0 after `$d=A`, then counted up by one per `$rz` |
| 9 | `0`…`4` | **Recipe slot of the running program** (`0` for Weizen, `2` for the test recipe). Briefly `4` after entering manual mode, so only meaningful during a program |
| 10 | `0`…`5` | **Index of the current rest** (0 = first rest, also during mash-in), counted up when the next rest starts (`2810`). After the last rest it is `5` until the end of the program (seen in a full brew with five rests, 2026-12-19) |
| 11 | `0`, `1`, `2`, `-1` | **Hop additions done**: counts up when a hop addition is confirmed (`3080` → `3070`); `-1` when all are done or at the end of the program (`3450`). In a full brew with two additions: `0` → `1` → `2` → `-1` |
| 12 | `0`…`318` | **Program progress**, `318` = 100 % (MySpeidel's web display computes `a[12] / 318 * 100`). Not linear in time: in a 5.5-hour brew it rose by 0.8–1.1 per minute and reached `314` at "brew finished"; resets to `0` after the program |
| 13 | `EMSR`, `APHT`, `ADUS`, `A000`, `A00F`, `A00S`, `000S` | **Labels of the four display buttons**, one character per button from left to right; `0` = no button. `E`instellungen (settings), `M`anuell, Brau`s`tart, `R`ezept in the main menu; `A`bbrechen (cancel), `P`ump, `H`eater, `T`emperature in manual mode; `D`own, `U`p, `S`elect. A key command `$k=n` presses button n |
| 14 | `ph`, `Ph`, `pH`, `PH`, `qh`, `qH`, `Pi`, `pi` | **Actuator flags**, as read by MySpeidel's own web display (`parseStatus`/`updateScreen` in `bm_controll.min.js`): 1st char pump, 2nd char heater. `P`/`H` = active, `q`/`i` = shown as inactive, `p`/`h` = unmarked. The parser maps `q`/`i` to off. `q` appears during the boil, `i` near the target temperature |
| 15 | `000`, `010`, `0D0`, `00T`, `120` | **Alarm indicator** (middle character): `1` = alarm (mash-in temperature reached, rest end, brew finished), `D` = remove lid (from 99 °C while heating to boil). `00T` while editing the manual-mode target temperature, `120` together with `A00F` |
| 16 | `0` | Unknown |
| 17 | `0`, `46800`…`1`, `14` | **Delayed start: remaining seconds** while in `2120` (counts down once per second, `0` otherwise). The delay is chosen in 30-minute steps; the countdown does not survive a power cut. Seen as `14` once at the start of a boil (meaning unknown there) |
| 18 | `0`, `9`, `39`, `19`, `65535` | *Hypothesis:* **minutes until the next hop addition, or until the end of the boil** after the last one. Seen only at state changes in a 70-min boil with additions after 10 and 50 min: `9` at the start of the boil, `65535` (−1) during each hop alarm, `39` after the first and `19` after the second addition, `0` at the end. `0` outside the boil |

#### State codes (field 3) — *hypotheses*

| Code | Field 13 | Observed context |
|---|---|---|
| `101` | `EMSR` | Main menu / idle |
| `8101`, `8706` | | Settings menu (changing the temperature unit). Entering it pauses a running program (field 15 `120`) |
| `4006` | `APHT` | Manual mode, target 38.0 °C, pump toggled here |
| `4007` | `ADUS` | Manual mode, editing target temperature (38.0 → 39.0) |
| `6010` | `ADUS` | Some sub-menu, entered with `$k=4`, left with `$k=1` |
| `2300` | `A000` | Program started, **pump venting** ("Pumpe wird entlüftet"): alternates with `2310` every 4–5 s for about 50 s, pump on in `2300`, then `2410` |
| `2301` | `A000` | Program, briefly before returning to 101 |
| `2310` | `A000` | Pump-off half of the venting cycle (alternates with `2300`, pump flag `p`). Not a pump pause: pump pauses during rests keep `2820` |
| `2410` | `A000` | Heating to mash-in (pump + heater on) |
| `2510` | `A00S` | **Alarm:** mash-in temperature reached; web step text "… – Einmaischen Temp. erreicht" |
| `2610` | `A00S` | Mash-in temperature reached, waiting for the user to add the malt (seen without beep) |
| `2015` | `ADUS` | Recipe list, a recipe highlighted, before the start screen `2030` |
| `2111` | `ADUS` | Choosing a delayed start (Up/Down = ±30 min, not reported while choosing). Select with a delay goes to `2120`, with no delay straight to `2300` |
| `2120` | `A00S` | **Delayed start counting down** (field 17 = seconds left), pump and heater off. Cancel returns to `101`; Select starts at once (`2300`). The countdown did not survive a power cut |
| `2705` | `ADUS` | "Malz eingefüllt?" (malt added?) after `2610`; Up/Down have no visible effect. Confirming goes to the first rest (`2810`) |
| `2800` | `A00S` | About 2 s at the change to the next rest (new target and duration set), then `2810` |
| `2801` | `A00S` | About 3 s at the **end of a pump pause**, then back to `2820` with the pump on. Pump pauses come every 10 minutes and last one minute (pump flag `q`, heater `i`), during rests (`2820`) and while heating to the next rest (`2810`, where no `2801` was seen) |
| `2810` | `A000` | Heating to the next rest (pump + heater on) |
| `2820` | `A00S` | Holding a rest |
| `2930`, `2960` | `A00S` | After rest end, waiting for the user (*hypothesis:* remove malt pipe). Target `0`, pump and heater off, no beep. Follows `2910` once the alarm is confirmed; after the next confirmation the device goes to `3010` |
| `2030` | `ADUS` | Program start screen ("Automatik – <recipe> starten") |
| `2910` | `A00S` | **Alarm:** rest end reached ("Rastende erreicht"), field 15 `010` |
| `3010` | `A00S` | Heating to boil (target = the recipe's boil temperature, e.g. 103.0 °C). The pump flag changes from `P` to `q` at about 88 °C (pump switched off for the boil). From 4 °C below the target (99 °C for 103, 86 °C for 90) field 15 is `0D0` = **alarm "Deckel entfernen"** until confirmed |
| `3070` | `A00S` | Boiling; starts when the boil temperature is reached. The heater stays on: with a boil temperature of 90 °C the wort still rose to 99.5 °C, so the setting is the threshold for the boil timer, not a limit. Field 7 counts the boil time. Field 11 changes from `0` to `-1` at the hop addition. Hop additions set earlier than the boil time (e.g. 11 and 10 min before the end of a 5-min boil) are skipped: field 11 is `-1` right at the start of the boil, without a beep |
| `3075` | `A00S` | Shown for about 3 s right before a hop addition (`3080`), at the hop time (e.g. field 7 `600` for a 60-min addition in a 70-min boil). A confirmed hop addition may last only a few seconds, shorter than a 30-s poll; the Bridge keeps the last alarm message (`alarm_bm_stat`) so it is not missed |
| `3080` | `A00S` | **Alarm:** hop addition ("Hopfen zugeben"), field 15 `010`. The boil timer keeps running; after confirmation back to `3070`. Field 11 counts the hop additions and is `-1` when all are done |
| `3450` | `A00S` | **Alarm:** brew finished ("Brauvorgang beendet"), pump and heater off, field 15 `010` |
| `0` | | Briefly (about 5 s) between confirming "brew finished" and the main menu `101` |

The thousands digit is the program phase: `2xxx` = mashing, `3xxx` = boiling; both count as a
running program. An alarm is active while field 15 signals a beep (`1`/`2`) or the lid (`D`), as in
MySpeidel's own display; `device_protocol.ALARM_STATES` only names it by state code. Codes from
`2410` on come from two live brews where the web interface was polled every 30 s, so short
states can be missed (e.g. the moment of an abort).

Cancel during a program first pauses it (pump and heater off, field 15 `120`); a second Cancel ends the program and the device goes back to `101`. Hop additions are state `3080` with a
beep (seen second-by-second via the Braumeister Bridge; the 30 s web polling missed them).
Field 15 `00Z` was confirmed as the boil-time editor in state `3010` (see below).
Its meaning in other contexts, including rests, is not established by that capture.

The heater flag is often `i` near the target temperature and while holding a rest; MySpeidel's display
shows it as inactive. Field 13 `A00S` is not an alarm marker: it holds the labels of the display buttons.

### `rz` — recipe slots (sent on connect / after changes)

The payload starts with the number of slots, then one line per slot (separated by `\r\n`):

```
rz=<fw>;<id>;<time>;5
0X40X44X20X52X20X63X35X73X35X78X10X90X103X90X15X0X0X0X0.Weizen
1X55X55X10X63X45X72X25X78X5X0X0X70X103X60X10X10X0X0X0.Belgisches Gol
...
4X40X40X5X52X20X63X20X73X35X78X20X80X103X60X20X10X0X0X0.NEIPA Nectaron;<constant>;<signature>
```

Each slot line has 20 `X`-separated numbers followed by `.` and the name:

| Pos | Example (Weizen) | Meaning |
|---|---|---|
| 0 | `0` | Slot number (0–4) |
| 1 | `40` | Mash-in temperature °C |
| 2–11 | `44 20 52 20 63 35 73 35 78 10` | 5 rests as (temperature °C, minutes); unused = `0 0` (or `40 0` on the device) |
| 12 | `90` | Boil time, minutes |
| 13 | `103` | Boil temperature °C: the boil timer starts when it is reached (the heater keeps heating). Usually 103; 90, 100 and 102 seen |
| 14–19 | `90 15 0 0 0 0` | Hop additions, minutes before end of boil; `0` = unused |

The name is truncated to 14 characters (`Belgisches Gol…`).

## Server → Device

Every request gets an HTTP response with this body:

```
Start\r\n
[$<command>\r\n]
OK\r\n
Done
```

There is no signature, so the device appears to accept unsigned commands.
At most one command per response was observed.

| Command | Observed effect — *hypotheses* |
|---|---|
| `$k=1`…`$k=4` | **Press display button 1–4** (left to right); the effect is the button's label in field 13. Seen: `$k=2` in `EMSR` opens manual mode (`4006`); `$k=4` in `EMSR` opens the recipe menu (`6010`); `$k=2` in `APHT` toggles the pump; `$k=4` in `APHT` opens the target editor (`4007`); in `ADUS`/`4007` `$k=3` = +1 °C, `$k=2` = −1 °C, `$k=4` confirms (back to `4006`), `$k=1` cancels to `101`; `$k=1` in `APHT` or `6010` returns to `101` |
| `$d=A` | *Hypothesis:* delete/reset all recipe slots — field 8 dropped to 0 and was followed by `$rz` for all 5 slots |
| `$rz=<slot line>` | Write one recipe slot, same format as the `rz` lines above. The device reports it back in its next `rz` message |

A recipe sync from the cloud (in the sniffed capture) was `$d=A`, then `$rz` for slots 0, 1, 2, 3, 4 in order,
one command per response about 2 s apart. Slots 2 and 4 were sent twice, so the cloud apparently
resends until the device confirms. Hop additions keep the entered order (`10X11X11`). Writing a
single slot without `$d=A` was never observed. The Bridge's recipe upload replays this sequence.

What a `$k` key press does depends on the screen the device currently shows (field 3).

### Boil editor and later program confirmations

Observed on a Braumeister 20 L Plus, firmware `V1.1.27 Sep 12 2018`, on
November 18, 2026. User-operated MySpeidel and HA button presses were correlated with Bridge-recorded
commands, subsequent status messages, and the displayed prompts. These are
observations for this device/firmware, not a generic control allowlist.

While heating to boil (`3010`), successive Select presses (`$k=4`) cycle through
the normal view, temperature editor, time editor, and back to the normal view:

| View | Field 13 | Field 15 | Observed arrow effect |
|---|---|---|---|
| Normal | `A00S` | `000` | No arrow buttons |
| Temperature editor | `ADUS` | `00T` | `$k=2` / `$k=3`: field 4 changes by −10 / +10 (−1 / +1 °C) |
| Time editor | `ADUS` | `00Z` | `$k=2` / `$k=3`: field 6 changes by −60 / +60 seconds |

The live boil duration was changed from 10 to 12 minutes and later to 3 minutes.
This is the running step's duration; it must not be confused with the stored
recipe schedule. Cancellation, limits, held keys, and Fahrenheit behavior were
not established by this trial. State, button labels, and field 15 must be read
together: a lid warning was also seen as `0DT`, and acknowledging it left `00T`
while the buttons changed from `ADUS` to `A00S`.

The following exact transitions were also observed. Tuples are
**field 3 / field 14 / field 15** (screen / actuator flags / indicator).

| Prompt/action | Key | Before | After |
|---|---|---|---|
| Resume timed rest | `$k=4` | `2820/ph/120` | `2820/PH/000` |
| Confirm remove-lid warning | `$k=4` | `3010/qH/0D0` | `3010/qH/000` |
| Confirm editor-associated lid warning | `$k=4` | `3010/qH/0DT` | `3010/qH/00T` |
| Pause hop prompt | `$k=1` | `3080/qH/010` | `3080/ph/120` |
| Resume hop prompt | `$k=4` | `3080/ph/120` | `3080/qH/010` |
| Acknowledge hop addition | `$k=4` | `3080/qH/010` | `3070/qH/000` |
| Pause brewing-complete prompt | `$k=1` | `3450/ph/010` | `3450/ph/120` |
| Resume brewing-complete prompt | `$k=4` | `3450/ph/120` | `3450/ph/010` |
| Confirm brewing complete | `$k=4` | `3450/ph/010` | `3510/ph/000` |
| Confirm "Start whirlpool now" | `$k=4` | `3510/ph/000` | `3610/ph/000` |
| Confirm "Prost!" / Cheers | `$k=4` | `3610/ph/000` | `101/ph/000` |

Resuming a paused hop or completion prompt returns to that prompt; it does not
acknowledge it. At `3450`, field 13 was `A00S` normally and `A00F` while paused.
Both `3510` and `3610` showed `000S` (Select only). Final Cancel from the paused
hop/completion prompts was not verified in this trial.

#### Rest-end confirmation and heating-stage Cancel

Additional captures distinguish a normal heating screen (`000`), an active lid
warning (`0D0`), and the paused dialog (`120`), even though all use screen `3010`.
These are exact observed tuples, not combinations inferred from separate flags.
HA denotes a key-bearing recorder entry with source `local_control`; subsequent
status entries can still have source `cloud`.

| Action | Key | Before | After | Command evidence |
|---|---|---|---|---|
| Confirm rest end | `$k=4` | `2910/Pi/010` | `2930/pi/000` | HA, 21:27:32–33 |
| Confirm rest end | `$k=4` | `2910/Pi/010` | `2930/pH/000` | MySpeidel, 18:50:44–48 |
| Confirm rest end | `$k=4` | `2910/PH/010` | `2930/pH/000` | HA, 21:00:05–06 |
| Pause heating to boil | `$k=1` | `3010/PH/000` | `3010/ph/120` | HA, 20:02:59–20:03:01 |
| Pause heating to boil | `$k=1` | `3010/qH/000` | `3010/ph/120` | HA, 20:36:36–38 |
| Cancel active lid warning | `$k=1` | `3010/qH/0D0` | `3010/ph/120` | MySpeidel, 18:15:22–24; HA, 20:31:50–52 |
| Resume heating to boil | `$k=4` | `3010/ph/120` | `3010/PH/000` | HA, 18:03:23–25 |
| Resume heating to boil | `$k=4` | `3010/ph/120` | `3010/qH/000` | HA, 20:35:44–47 |
| Final abort from heating-stage pause | `$k=1` | `3010/ph/120` | `101/ph/000` | MySpeidel, 18:15:27–29; HA, 20:03:39–41 |

All times are November 18, 2026, Europe/Berlin (UTC+01:00). The pH target at
21:00:06 changed to pi at 21:00:08 without another key press. Target actuator flags
need not remain unchanged indefinitely. The Pi-source/pH-target row has cloud
evidence; it is not the same HA test as the PH-source row.

At `3010`, field 13 changed from `A00S` to `A00F` on pause, then to `EMSR` on
final abort to `101`. Cancel at the normal lid warning first pauses; a separate
Cancel from that pause ends the program. The HA permanent-abort confirmation
dialog is user-reported UI behavior, not a separate device-protocol step.
These observations do not establish Cancel at `0DT` or final abort from paused
hop/completion states.

A hot-water restart also reached `2910/qi/010`, where HA rejected acknowledgment.
At 21:27:21 it changed to `2910/Pi/010`, before the successful HA key 4 at
21:27:32. The user observed pump release below 84 °C; MySpeidel's pump-protection
notice specified shutdown at 88 °C and release at 84 °C. This supports a
temperature-protection interpretation of q in this context, but does not establish
a universal meaning for q or a successful Select from `2910/qi/010`.
That rare hot-start case remains an explicitly unverified follow-up.

Evidence summaries (no raw captures or device identifiers):

- [Editor cycle and time adjustments](https://github.com/DanielP-1337/braumeister-display-card/blob/f9db3d5/docs/boil-editor-followup-2026-11-18.md).
- [HA heating pause and final abort](https://github.com/DanielP-1337/braumeister-display-card/blob/f9db3d5/docs/ha-heating-abort-2026-11-18.md).
- [Lid Cancel and qH heating pause](https://github.com/DanielP-1337/braumeister-display-card/blob/f9db3d5/docs/lid-cancel-2026-11-18.md).
- [Rest-end flags and hot-start limits](https://github.com/DanielP-1337/braumeister-display-card/blob/f9db3d5/docs/rest-end-qi-hot-start-2026-11-18.md).
- [Pi-source/pH-target cloud observation](https://github.com/DanielP-1337/braumeister-display-card/blob/f9db3d5/docs/hardware-todo.md).

### Manual mode (4006)

| Action | Key | Flags before → after |
|---|---|---|
| Pump on / off | `$k=2` | `ph`↔`Ph`, `pH`↔`PH`, `pi`↔`Pi` (heater flag unchanged) |
| Heater on | `$k=3` | `ph` → `pH` or `pi`, `Ph` → `PH` or `Pi` |
| Heater off | `$k=3` | `pH`/`pi` → `ph`, `PH`/`Pi` → `Ph` |

`i` is a regulation pause: the heater stays enabled and resumes on its own below the
target. Switching the heater off during a pause clears it (`Pi` → `Ph`).

### Observed program control transitions

| Action | Source state / flags / indicator | Confirmed target | Key |
|---|---|---|---|
| Select recipe | 2015 / ph / 000 | 2030 / ph / 000 (water prompt) | 4 |
| Pause purging | 2300 / ph or Ph / 000 | 2300 / ph / 120 | 1 |
| Pause heating | 2410 / active program / 000 | 2410 / ph / 120 | 1 |
| Final abort | 2300 or 2410 / ph / 120 | 101 / ph / 000 | 1 |
| Resume purging | 2300 / ph / 120 | 2300 / Ph / 000 | 4 |

Indicator 120 identifies the paused dialog, not the main menu. Screen code alone
is insufficient to confirm pause. The user reported successful purge Cancel and
heating pause/final abort tests on 2026-11-06. Resume has synthetic coverage but
is not claimed as hardware-validated here.

### Security implications

- Device ↔ cloud traffic is **plain HTTP**: status, recipes and commands can be read by anyone
  on the network path.
- Server responses carry **no signature**. Whoever can answer the device's requests instead of
  the real server (DNS spoofing, ARP spoofing, a compromised router) can send it commands,
  including key presses that start a program or switch on the heater.
- The signature on the device's own messages does not protect the device, because the device
  never checks anything coming back.
- Only Speidel can fix this (TLS with certificate validation, signed responses).

## Relation to the web interface XHR string

The string returned by the My Speidel XHR endpoint is the device's `bm_stat` message,
passed through unchanged:
`firmware;device_id;unix_time;payload;constant;signature`.

It is parsed by `custom_components/speidel_braumeister/device_protocol.py`.
Earlier versions misread it: they took remaining time from pos 6 (a constant, so it always
showed 80 min and "running") and pump/heating from bits of pos 7/8 (a seconds counter and
the recipe count). They also took the recipe slot from field 0 instead of field 9.

### Request and response details

The device sends `Content-Length:` without a space, a static `Authorization: Basic …` header,
`User-Agent: Mozilla/4.0` and `Connection: close`; the body ends with `\r\n `.
The server answers `200`, `Transfer-Encoding: chunked`, `Content-Type: text/plain; charset=UTF-8`,
body `Start\r\n[$command\r\n]OK\r\nDone\r\n`.

## Local integration path

Because the protocol is plain HTTP with unsigned server responses, Home Assistant can
take the cloud's place:

1. Redirect `api2.myspeidel.com` to a local endpoint (DNS override; the device uses DNS, see below).
2. Answer `POST /braumeister/connect` with `Start\r\nOK\r\nDone` and parse `bm_stat`/`rz`.
3. Optionally forward requests to the real cloud (proxy mode) to keep the app working.

This is implemented by the **Braumeister Bridge** app in `braumeister_bridge/` (see its
`DOCS.md`). The Braumeister's WiFi settings allow a manual DNS server, so only the
Braumeister needs to use the app's DNS server.

## Firmware analysis (public updater package)

Source: `BraumeisterSoftwareUpdater-1.1.27-120918.zip` from the official
[download page](https://www.speidels-braumeister.de/en/service/downloads.html). It contains
the controller firmware `BrewControl-1-1-26.hex` and `BrewControl-1-1-27.hex`, a
`WiFiUpdater.hex` and the flashing tools. The controller is an Atmel AVR (`AVROSP.exe` is
Atmel's programmer). Only the readable strings were examined; nothing was executed or flashed.

- **The device uses DNS (verified).** Both versions contain the Redpine WiFi module commands
  `dnsget=` / `dnsserver=`, the hostnames are stored as text (`api2.myspeidel.com`,
  `firmware.myspeidel.com`), and the server IP does not appear anywhere in the firmware.
  A capture of a power cycle confirmed it: DHCP Discover/Request → ARP for the gateway →
  `A api2.myspeidel.com` to the DNS server from DHCP (the router) → answer `79.99.80.214`,
  TTL 7200 s → first `POST /braumeister/connect` 0.5 s later. The device resolves only
  once when it connects, which is why the earlier capture of a running device showed no
  DNS traffic. A DNS override therefore takes effect after the next power cycle (whether it
  re-resolves after the TTL expires is unknown).
- **Cloud endpoints (1.1.27):** `POST /braumeister/connect` on `api2.myspeidel.com`, firmware
  check `GET /version.txt` and `GET /getfw.php?` on `firmware.myspeidel.com` / `api2.myspeidel.com`.
  1.1.26 used `gaermeister.myspeidel.com` for the firmware check. 1.1.27 added the e-mail
  registration (`Enter Mail:`, `Register`).
- **Local web server:** both versions contain an HTTP server (`ltcp=` = listening TCP socket,
  `HTTP/1.1 200 OK`, `404 Not found`) with these paths:
  `/index.html`, `/bm.html`, `/bm.txt`, `/ui.txt`, `/rz.txt`, `/vs.txt`, plus `image/bmp`
  output (probably a screenshot of the display).
  With 1.1.26 this server was reachable in the local network. The third-party tool
  [speidel-ui](https://gitlab.com/vegard.vesterheim/speidel-ui) uses it:
  - `GET /bm.txt`: status
  - `GET /rz.txt`: list recipes (same format as the `rz` message)
  - `POST /rz.txt` with body `rz=<slot line>`: write a recipe
  - `GET /rz.txt?d=<slot>`: delete a recipe

  With 1.1.27 no TCP port was open on the test device, although the code is still present.
  Its author reports that local access stopped working with 1.1.27. Whether it can be
  re-enabled by a setting is unknown (would need disassembly).
- **Display texts** that match the program steps and alarms: `Wasser eingefüllt?`,
  `Malz eingefüllt?`, `Rastende erreicht`, `Malzrohr entnehmen!`, `Start Hopfenkochen?`,
  `Hopfen zugeben`, `Deckel entfernen`, `Jetzt Whirlpool...`, `Brauvorgang beendet`, `Prost!`,
  `Abbruch`, `Pumpenpause` (supports the 2310 = pump pause hypothesis) and
  `Pumpe wird entlüftet` (supports `q` in the actuator flags = pump venting).

### BrewControl 1.1.31 (Speidel Updater 1.2.5)

In late 2026 the download page replaced the package above with
`Speidel-Updater-1.2.5-DE-EN.zip` (one .NET updater, `Speidel-Updater.exe` dated
2026-11-05, for the older Braumeister controller, the first-generation Gärmeister and the
GärspundMobil2). The firmware is embedded in the program as Intel HEX text:
`BrewControl-1-1-27.hex` (byte-identical to the image analysed above),
`BrewControl_V1.1.31.hex` (version string `V1.1.31 Sep 16 2026`), and `CoolControl`
1.1.5 and 1.1.6 for the Gärmeister. As before, only the readable strings were compared;
nothing was executed or flashed.

- **Unchanged:** server `api2.myspeidel.com`, `POST /braumeister/connect`, the `bm_stat=`
  and `rz=` fields, the firmware check on `firmware.myspeidel.com`, the local web server
  paths (`/bm.txt`, `/rz.txt`, …) and all display texts. A local endpoint such as the
  Braumeister Bridge should therefore work unchanged.
- **New: stricter response parsing.** 1.1.31 contains `HTTP/1.`, `Transfer-Encoding:`,
  `chunked`, `Done` and `ERROR`, none of which are in 1.1.27. The firmware now evidently
  reads the status line and the chunked body of the server answer. The Bridge already
  answers like the real server (chunked, `Start\r\n[…]OK\r\nDone\r\n`), see
  [Request and response details](#request-and-response-details).
- **New WiFi handling:** the error message `Scan error %04X` and further Redpine module
  commands (`psk=`, `snd=`, `cls=`).
- **Polling interval:** not visible in the strings. In an emulator test
  ([#43](https://github.com/omphteliba/ha-speidel-braumeister/issues/43)) status and
  recipes reached the Bridge, but a command expired with the default five-second command
  timeout and succeeded with 90 seconds. The emulator ran much slower than real time, so
  this may be an emulator artefact; a test on a physical device with 1.1.31 is pending.

## My Speidel Cloud API (api.cloud.myspeidel.com)

Documented at <https://api.cloud.myspeidel.com/> (OpenAPI 3.0, v1.0; the
v2.0-test spec links return "Cannot GET"). Probed 2026-10-30 with an account that
has a subscription and one Braumeister with firmware V1.1.27 as described above.

- The server validates every request against the OpenAPI spec. Undocumented
  paths (`/account/machines`, `/machine/{uuid}/status`, which older versions of
  `api.py` used) return `404` just like made-up paths.
- Login: `POST /v1.0/auth/authentication` with `username` and `pass` → bearer token.
- Only timeseries are available (`process`, `phase`, `sensor`, `actor`). There is no
  live-status endpoint and no control endpoint.
- Query values must be URL-encoded (`:` → `%3A`), otherwise `400`.
  `actor` rejects `granularity` (`400 Unknown query parameter`), contrary to the spec.
- Machine IDs: the short numeric ID (the part after the `.`) is accepted. The
  16-hex device ID and the combined form return `404`; IDs longer than 64 characters return `400`.
- **All timeseries were empty** (`200 []`), including the last 24 h, although the
  device had run manual mode and an automatic program a few hours earlier.
  `/account/timeseries/process` is empty too. So data from this device (firmware V1.1.27,
  `api2.myspeidel.com`) does not reach the cloud API.
- The public `/v1.0/firmware` list observed on 2026-10-30 included the image
  name `image-speidel-swu-imx6ul-var`, pointing to an i.MX6UL build target.

## Braumeister PLUS Control V2.0 reset packages

Speidel documents a Variscite-branded SWUpdate interface on local port 8080.
The service page lists a separate download link for recovery when an over-the-air
update fails. [Download the recovery package from Speidel](https://oc.speidel-services.de/index.php/s/LcWbtFwa5mj2kJF) · [Direct update guide, page 2](https://www.speidels-braumeister.de/files/braumeister/downloads/service/downloads/braumeister-software/Software-Update-Direct-BraumeisterPLUS-2021-January%202021.pdf#page=2) · [Speidel downloads](https://www.speidels-braumeister.de/en/service/downloads.html)

On 2026-11-07 a contributor shared archive listings for
`MySpeidel_BMCv2_Software_Download.zip`. It contained
`image-speidel-swu-imx6ul-var-dart-1.4.0-rc.0.swu` and
`image-speidel-swu-imx6ul-var-dart-1.6.0-rc.0.swu`. Both names identify an
i.MX6UL build target and point to the Variscite DART family. The exact module
revision and its use across individual Braumeister models remain open.

The listing and installer excerpt for **1.4.0-rc.0** give these details:

- The archive contains `image-speidel-swupdate-imx6ul-var-dart.tar.gz.enc`,
  `sw-description`, `sw-description.sig` and `update.sh`. The names suggest an
  encrypted payload and a manifest signature. The listing alone leaves the
  algorithms and verification behavior undetermined.
- In `preinst`, the script reads the active root device from `/proc/cmdline`,
  selects the other partition (1 or 2), formats it as ext4 and points
  `/dev/update` at it. In `postinst`, it sets the U-Boot variables
  `mmcbootpart` and `mmcrootpart` to the selected partition. This documents an
  A/B update scheme. Automatic rollback after a failed boot remains unconfirmed.
- The installer checks for `gpmi-nand` and configures the eMMC environment
  tools when that debug path is absent. Determining the storage fitted to a
  particular appliance requires device-specific evidence.

These observations describe firmware installation. The appliance-to-cloud
transport remains open. [How to interpret diagnostics from a newer device](NEW_DEVICES.md)

## Open questions

- Does the device resolve the hostname via DNS or use a hard-coded IP?
- Meaning of field 16, and confirmation of field 18 (a capture of every message during a
  boil, not only state changes, would show whether it counts down). The *Next Hop Addition*
  sensor does not use field 18; it calculates from the recipe and the boil timer, and
  matched field 18 + 1 in the full brew.
- Full `$k` key mapping, and the meaning of `$d=A`.
- Behaviour during an alarm (e.g. hop addition, "add malt pipe").
- Firmware 1.1.31 on a physical device: polling interval and whether Bridge commands are
  picked up within the default timeout (see [BrewControl 1.1.31](#brewcontrol-1131-speidel-updater-125)).
