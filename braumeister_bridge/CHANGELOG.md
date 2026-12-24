# Changelog

## Unreleased

## 0.8.0

- Set cloud forwarding, local control permissions, and recipe uploads per Braumeister
  in `device_settings`. Each device inherits any options it omits and has its own pending commands and uploads (thanks to DanielP-1337, #42)

## 0.7.0

- App icon and logo: the Speidel and Braumeister logos, used with permission of Speidel
- Local control for the later brewing steps: confirm rest end, malt pipe removed, lid,
  hop addition, brew complete, whirlpool and "Prost"; start the boil; pause, resume and
  abort while heating to boil. Off by default; starting the boil and resuming need
  `program_control_enabled` and `allow_remote_heating` (thanks to DanielP-1337, #32)
- Local control for mash-in (acknowledge mash temperature, confirm malt added), starting a
  program (water filled, delayed start, start now, cancel) and the manual-mode temperature
  editor (0–103 °C, only with pump and heater off). Off by default; everything that starts
  the program needs `program_control_enabled` and `allow_remote_heating` (thanks to DanielP-1337, #34)
- Recipe upload accepts a boil temperature up to 103 °C (was 105 °C), the device maximum

## 0.6.0

- The state log line shows the display buttons and all status fields, and is written whenever
  a field other than the clock, temperature, timers and the start-delay countdown changes
- Recipe upload accepts a boil temperature from 90 °C (was 95 °C)
- Recipe upload without My Speidel (`recipe_write_enabled`, off by default): replaces all
  recipes on the device via the loopback API, replaying the cloud's observed delete-and-write
  sync, each slot confirmed by the device's recipe count. Only from the main menu
- Recipe upload jobs: each upload gets a job ID (the last 32 are kept), `/api/recipes/readiness`
  says whether an upload can start, and the job reports whether the device's recipe list
  matches what was sent. The device state is checked again before the final step (thanks to
  DanielP-1337, #30)

## 0.5.0

All new actions use the loopback API only, need `control_enabled`, a fresh matching
device status and are confirmed by the next status. Everything is off by default.

- Manual mode: pump on/off (`manual_pump_enabled`), heater on (`allow_remote_heating`)
  and heater off (only `control_enabled`, also during a regulation pause) (thanks to
  DanielP-1337, #21)
- Program control: select the highlighted recipe (stops at "Wasser eingefüllt?"), pause
  during pump purging or heating to mash-in, and abort from the pause dialog. Resuming
  after a purge pause additionally needs `program_control_enabled` and
  `allow_remote_heating` (thanks to DanielP-1337, #24)

## 0.4.2

- Recipe navigation accepts up to nine recipes on the device (it refused six or more)

## 0.4.1

- Keeps the last device message with an alarm, so the integration also sees alarms that
  were confirmed between two polls (a hop addition confirmed after 6 seconds was missed)

## 0.4.0

- New option `control_enabled` (off by default): local menu navigation through
  `POST /api/control` on the loopback API (settings, manual mode, recipe list, moving the
  recipe highlight). One action at a time, sent only when pump and heater are off and
  confirmed by the next device status. Works with and without cloud forwarding. Nothing
  is started or heated (thanks to DanielP-1337, #20)

## 0.3.1

- New option `diagnostics_enabled` (off by default): writes a compact summary of each device
  exchange (time, response source, HTTP status, key commands, screen code, actuator flags)
  to `/data/diagnostics-summary.jsonl`, capped at 1 MiB. No device IDs, signatures, account
  data, recipes or raw messages (thanks to DanielP-1337, #19)

## 0.3.0

- Cloud lookups reject private/local answers, so a network-wide DNS rewrite (e.g. AdGuard
  with `dns_port: 0`) can no longer loop the bridge back to itself. New option `cloud_dns`
  for an explicit resolver in that setup; by default the host resolver is used as before.
- `dns_port: 0` is accepted (disables the DNS server, as documented).
- Deflate-compressed cloud answers are unpacked for the device; redirects are not followed.
  (thanks to DanielP-1337, #13)

## 0.2.2

- After a restart the restored recipe list was written again on the first message; now only
  real changes are saved.

## 0.2.1

- The state-change log also shows the temperature unit (field 2) and the display language
  (field 0) and logs when they change.

## 0.2.0

- The recipe list of each device is saved in the app's data folder and restored after a
  restart, so the integration can show the recipes also while the Braumeister is off.

## 0.1.3

- **Fix:** answers from the cloud reached the device gzip-compressed, because aiohttp asked
  for compression on its own. The device could not read them: recipe syncs and other
  commands were lost and it reported only every ~4 s. The bridge now asks for plain text
  and unpacks compressed answers.
- Debug log: status, duration and answer of every request forwarded to the cloud.

## 0.1.2

- Log every command the cloud sends to the device (`$k`, `$rz`, `$d`, ...), e.g. to follow a
  recipe sync.

## 0.1.1

- Log every change of state code, pump/heater flags and alarm indicator, so short
  events (e.g. a hop-addition beep) show up in the app log.

## 0.1.0

- First version: DNS answer for `api2.myspeidel.com`, receiver on port 80 with forwarding to
  My Speidel, passthrough of other port-80 traffic, local status API for the integration.
