# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.5.1] - 2026-12-24

### Fixed
- After a restart of the Braumeister Bridge (e.g. an app update) while the Braumeister is switched off, the entry no longer reports update errors and unavailable entities until the device is switched on. The Bridge keeps only the recipe list over a restart; that is now enough to know the device sends through the Bridge

## [3.5.0] - 2026-12-24

### Added
- README: *Community Projects* with the ESPHome displays, display card, Alexa skill and SwitchBot remote that DanielP-1337 built on this integration (#45)
- *Next Hop Addition* sensor: minutes until the next hop addition while boiling, calculated from the recipe on the device and the boil timer, with the addition's number (e.g. 2 of 2) as attributes. Lets an automation remind you a few minutes before each addition
- Repair issue under Settings → System → Repairs while the Braumeister's clock is off (**Check RTC**); it disappears once the clock is within 5 minutes again (quality scale Gold: repair issues)
- `quality_scale.yaml` with the status of every quality scale rule; all Bronze rules are done, including full test coverage of the config flow
- Braumeister Bridge: cloud forwarding, local control permissions and recipe uploads can be set per Braumeister in `device_settings`, so one Bridge can keep one kettle local while another keeps using MySpeidel. Each device has its own pending action and upload (thanks to DanielP-1337, #42)

### Changed
- *Remaining Time* keeps counting during a hop addition alarm instead of becoming unknown; the boil timer on the device keeps running
- The legacy MySpeidel fallbacks (used only when the Bridge, XHR polling and the timeseries API deliver nothing) log a one-time warning when they deliver data. They are planned for removal; if you see this warning, please open an issue with the diagnostics

### Removed
- Leftover code of the former MQTT client (including the empty `mqtt` section in the diagnostics), unused API methods and unused data models

### Fixed
- *Brew Name* stays the account recipe name (e.g. "Münchner Dunkel") with the Braumeister Bridge, also before the program starts and during a MySpeidel pause, instead of switching to the device's short name ("Muenchner Dunk"). Device and account recipes are now matched with umlauts written out, as the device stores them
- A single timeout of the Braumeister Bridge no longer makes a switched-off Braumeister show an update error for one poll; only three failed Bridge requests in a row do
- While a Braumeister that sends through the Braumeister Bridge is switched off, MySpeidel's server errors (HTTP 500) are expected and no longer logged as a warning every minute; they are logged at debug level
- A Braumeister that sends through the Braumeister Bridge but is switched off no longer keeps its entry "not ready" (retried every 10 minutes) when MySpeidel fails or asks for a pause. The entry starts and shows the device as offline, and picks up data as soon as the device is switched on

## [3.4.0] - 2026-12-07

### Added
- Reconfigure (⋮ > Reconfigure): change the MySpeidel login, or add one to a local-only entry; give a touchscreen controller V2 a new address with certificate and password check, keeping device and entities (quality scale Gold: reconfiguration flow)
- Braumeister Bridge: optional local control for the later brewing steps (confirm rest end, malt pipe removed, lid, hop addition, brew complete, whirlpool and "Prost"; start the boil; pause, resume and abort while heating to boil). Off by default; starting the boil and resuming need `program_control_enabled` and `allow_remote_heating` (thanks to DanielP-1337, #32)
- `DEVICE_PROTOCOL.md`: boil editor (temperature and time) and the later program confirmations (thanks to DanielP-1337, #31)
- *Current step* sensor: display attributes (device clock, pump/heater flags, rest timer, button labels, indicator, start-delay countdown) for display cards (thanks to DanielP-1337, #33)
- Braumeister Bridge: optional local control for mash-in (acknowledge mash temperature, confirm malt added), starting a program (water filled, delayed start, start now, cancel) and the manual-mode temperature editor (0–103 °C, only with pump and heater off). Off by default; everything that starts the program needs `program_control_enabled` and `allow_remote_heating` (thanks to DanielP-1337, #34)
- Braumeister with touchscreen controller V2 (also sold by Speidel as an upgrade set, "Update Set – Steuerung BM20"): new setup option that connects directly to the controller's local HTTPS interface with its password and a pinned certificate, no cloud. Provides a kettle temperature sensor (read from the display header, unknown when not certain) and a display image entity (thanks to DanielP-1337, #39)
- Touchscreen controller V2: live dashboard card `custom:speidel-kit-display` showing the controller's display; touch input only when allowed on the controller and in Home Assistant (thanks to DanielP-1337, #40)
- Touchscreen controller V2: action **Add one recipe to the touchscreen controller V2** (`speidel_braumeister.add_kit_recipe`) adds one recipe without replacing the existing ones and verifies the result (thanks to DanielP-1337, #41)
- Tested so far only on a 20 L Braumeister retrofitted with the upgrade set, firmware 2.0.4-rc.0; Braumeisters with a factory-installed V2 controller are not yet confirmed

### Changed
- Integration icon and logo: the Speidel and Braumeister logos, used with permission of Speidel Tank- und Behälterbau GmbH (replaces the brew kettle icon)
- Attributes that change with every update while brewing (display clock and timers, remaining time, start-delay countdown) are no longer stored in the recorder history
- Recipe upload: boil temperature up to 103 °C (was 105 °C), the maximum the Braumeister accepts (#34)
- Error messages of the actions and of setup or connection problems come from the translations, so they are shown in German too (quality scale Gold: exception translations)
- Connection Status, Subscription Required, Device Type and Last Online are diagnostic entities; Subscription Required, Device Type and Device Mode (same information as Process Status) are disabled by default for new installations. Existing entities stay enabled (quality scale Gold: entity category, entities disabled by default)
- README: table of supported devices, how data is updated, known limitations and use cases; the title no longer names a single firmware (quality scale Gold: documentation)
- Example dashboard: the temperature curve uses the M3 multi-graph card (M3 Cards) instead of the ApexCharts card, which is archived and no longer maintained

### Fixed
- Recipe actions: with one classic Braumeister and one touchscreen controller V2, `config_entry_id` is no longer required; only classic entries count when choosing the Braumeister
- Entity icons: the temperature, brew name, alarm, connection warning and RTC warning entities had a file path that does not exist as their icon instead of a Material Design icon; the icons now come from `icons.json` (Home Assistant's icon translations), problem sensors use Home Assistant's own icons, and the pump sensor shows a pump-off icon when the pump is off. The recipe actions have icons too

## [3.3.0] - 2026-11-18

### Added
- Local-only mode without MySpeidel: option **Local Bridge only (no cloud)** for existing entries, or credential-free setup that offers the devices the Braumeister Bridge knows. The integration then makes no cloud requests and polls the Bridge every 5 seconds; it also starts while the Braumeister is off. For fully cloud-free operation also set `forward_to_cloud: false` in the Bridge app. Starting the Braumeister while the internet is down is not yet confirmed to work (thanks to DanielP-1337, #29)
- Re-authentication: when My Speidel rejects the stored password, Home Assistant asks for the new one instead of the integration failing silently
- The log says once when the Braumeister stops sending data and once when it is back, and why MySpeidel requests are paused (HTTP status and endpoint)
- Braumeister Bridge 0.5.0: optional local pump and heater control in manual mode and program control (select recipe up to the water prompt, pause, abort, resume after a purge pause). Off by default, loopback API only; heating needs `allow_remote_heating` (thanks to DanielP-1337, #21, #24)
- Recipe upload without My Speidel: action **Upload recipes** (`speidel_braumeister.upload_recipes`) with Braumeister Bridge option `recipe_write_enabled` (off by default). Replaces all recipes on the device from the main menu, the same way the cloud does, each slot confirmed by the device. Same format as the Device Recipes sensor attribute; names are cut to 14 characters. Tested on a Braumeister 20 L with nine recipes
- Recipe upload for other apps and automations: actions **Check recipe upload readiness** (`recipe_upload_readiness`), **Start recipe upload** (`start_recipe_upload`) and **Recipe upload status** (`recipe_upload_status`). The Bridge gives each upload a job ID (last 32 kept) and reports whether the device's recipe list afterwards matches what was sent. Interface described in `docs/recipe-upload-api.md` (thanks to DanielP-1337, #30)

### Changed
- A delayed start chosen on the Braumeister (states 2111/2120) counts as waiting instead of running; the process status sensor has the attribute `start_delay_seconds` with the remaining time until the start (#28)
- Recipe upload accepts a boil temperature from 90 °C (was 95 °C), as MySpeidel allows. The boil timer starts at this temperature, the heater keeps heating
- README: installation through the Home Assistant Marketplace (2026.11 and newer, replaces HACS); HACS steps kept for 2026.10 and older
- Following Home Assistant's integration quality scale (Bronze) as a guideline: the same Braumeister can no longer be set up twice, a connection error during setup is reported as "cannot connect" instead of "unknown", the coordinator is kept in `entry.runtime_data`, and the config flow, options flow, setup and unload are covered by tests that run against Home Assistant (`tests_ha/`)
- Quality scale (Silver, partly): sensor platforms set `PARALLEL_UPDATES`; test coverage is not yet at the required 95 % per module
- MySpeidel overload or server errors (HTTP 429/5xx) pause cloud and web requests, honoring `Retry-After` (otherwise 30 s up to 5 min), instead of trying further endpoints and logins. A timeout only ends the current refresh. If MySpeidel is unreachable at startup, Home Assistant retries the setup later (thanks to DanielP-1337, #14)

### Fixed
- The scan interval changed under *Configure* was saved but never used; it now takes effect

### Removed
- Unused button and switch platforms from the project's start. They were never loaded and called functions that do not exist

## [3.2.0] - 2026-11-06

### Added
- Diagnostics download (Settings → Devices & services → ⋮ → Download diagnostics): data source, device type, firmware and the Cloud API v1.0 answers, with account data, IDs, tokens and signatures removed
- Read-only fallback for newer Braumeister models: process status, phase, temperature, pump and heater from the Cloud API v1.0 timeseries when neither the Bridge nor the web interface has data. Untested on real devices; the mapping is a best guess from the API documentation
- Guide and issue template for owners of newer models (`docs/NEW_DEVICES.md`)
- Passive device connection watchdog: warns on stale device timestamps and retains last-known brewing/heater permission, without extra requests or periodic recorder writes for unchanged status (thanks to DanielP-1337, #23)

### Changed
- Process status "waiting" (Waiting for start / Wartet auf Start) while a recipe is selected or the start screen "Wasser eingefüllt?" is shown (states 2015, 2030). Before, these counted as "running" although nothing heats. Automations that check for `running` no longer trigger there

### Removed
- The MQTT client: it was based on a guessed protocol, never received data and was not even started for accounts with a web login. Real-time support for newer models will be based on recorded traffic (see `docs/NEW_DEVICES.md`)

### Fixed
- Braumeister Bridge 0.4.2: recipe navigation refused devices with six or more recipes; the Braumeister holds up to nine

## [3.1.0] - 2026-11-05

### Added
- Local display texts for the current step derived from the device state ("Malz einfüllen!", "Malzrohr entnehmen!", "Hopfen zugeben" …), no cloud needed with the bridge (thanks to DanielP-1337, #12)
- Braumeister Bridge 0.3.0: loop protection for network-wide DNS rewrites, optional `cloud_dns` resolver, `dns_port: 0` allowed, deflate answers decoded (thanks to DanielP-1337, #13)
- "Elapsed Step Time" sensor: elapsed time of the current rest or boil as reported by the device, also during hop additions (thanks to DanielP-1337, #17)
- RTC diagnostics: "RTC offset" (device clock vs. Home Assistant time, in minutes) and "Check RTC", a problem sensor when the clock is off by 6 minutes or more for 3 minutes, e.g. after a DST change (thanks to DanielP-1337, #15)
- Braumeister Bridge 0.3.1: optional diagnostic summary of device exchanges, without IDs or raw data (thanks to DanielP-1337, #19)
- Braumeister Bridge 0.4.0: optional local menu navigation (off by default, no starting or heating) (thanks to DanielP-1337, #20)
- Example brewery dashboard (`examples/brewery-dashboard.yaml`, README section "Example Dashboard"): temperature gauge, status chips, progress, alarm banner, temperature curve and recipes

### Changed
- New integration icon (a brew kettle drawn by @DanielP-1337, #22) instead of the Speidel logo, and a README note that this is an unofficial project, not affiliated with Speidel

### Fixed
- Short alarms are no longer missed: with Braumeister Bridge 0.4.1, an alarm confirmed at the device between two polls (e.g. a hop addition) is still reported for one poll
- The alarm sensor could stay on after an alarm was acknowledged when no state code was available; the decoded alarm now always wins over the old phase text (thanks to DanielP-1337, #16)
- Braumeisters set to **Fahrenheit** reported their °F values as °C (e.g. 91.5 °C instead of 33 °C), and at boiling temperature the value was dropped as implausible. Temperatures are now converted to °C; Home Assistant shows them in the user's unit
- The target temperature is now only shown during a program or manual mode; in the settings menu it showed the last program's stale value (after switching °F back to °C even as 104 °C)
- With the device set to Fahrenheit, the recipe temperatures (Device Recipes sensor) were °F values labelled °C; they are converted to °C as well
- Example dashboard: the recipe table was rendered as a single line (folded YAML block instead of a literal one)

## [3.0.0] - 2026-10-31

Highlights: **alarms that actually work**, and the optional **Braumeister Bridge** app that
receives the device's data locally, every second.

### Breaking changes
- **Pump and heating sensors are enum sensors with the states `on`/`off`**, translated by Home Assistant (On/Off, Ein/Aus). They used to always show the German words "Ein"/"Aus". Automations comparing the state with "Ein"/"Aus" must use `on`/`off`
- Connection status, subscription required and process status are enum sensors with translated states as well. "Subscription required" changed from `Yes`/`No` to `yes`/`no`
- Requires Home Assistant 2025.1 or newer

### Alarms
- The **alarm binary sensor** is on while the Braumeister beeps and waits for you – the same rule the My Speidel web display uses. Before, it never triggered via XHR polling
- Recognized alarms (attribute `alarm_type`): mash-in temperature reached, rest end reached, remove lid, hop addition, brew finished. All verified in live brews
- Attribute `state_code` with the raw device state

### Braumeister Bridge app (new, optional)
- `braumeister_bridge/`: add this repository to the app store. Answers DNS for `api2.myspeidel.com`, receives the device's messages on port 80, forwards them to My Speidel (app, web interface and recipe sync keep working) and passes other port-80 traffic on (e.g. to `emulated_hue`)
- The integration reads from the bridge first and falls back to the web interface; step text, mode and device type are still taken from the web interface when reachable
- Status every second instead of every 30 s; temperature, pump, heater and alarms keep working without the cloud
- Recipe lists are kept across restarts and while the device is off
- See `braumeister_bridge/DOCS.md` and the README section "Local Mode"

### Added
- Sensor **Device Recipes** ("Rezepte auf dem Gerät"): number of recipes on the device, every recipe (mash-in, rests, boil, hop additions) as attributes
- Remaining time during rests and the boil
- Progress calculated from the device status (318 = 100 %), like the web interface
- Process status `finished` when the brew has ended
- `docs/DEVICE_PROTOCOL.md`: the device protocol, reverse-engineered from packet captures, firmware strings and MySpeidel's web display
- Tests (pytest, 78 tests), ruff, hassfest/HACS validation and app checks in GitHub Actions
- With debug logging, the integration logs once at startup what the documented cloud timeseries API returns

### Fixed
- Pump and heating were read from the wrong status fields (a seconds counter and a recipe counter); now from the actuator flags, as in MySpeidel's own display (thanks to DanielP-1337, PR #8)
- Remaining time always showed 80 minutes and the process status was always "running"
- A running brew was shown as idle (the web interface reports "wartet" even during a program); boiling now also counts as running
- Wrong recipe name: the recipe slot was read from the wrong field, and the recipe list was not reloaded after a re-sync
- Target temperature: no negative values for "no target", no stale target in the main menu; 0 °C between steps like the web interface
- "Current phase" showed the text `UNKNOWN`; in German it had the same name as "Current step"
- The alarm binary sensor had no English name
- `hacs.json` and manifest fixed for HACS validation

## [2.0.3] - 2026-03-03

### Fixed
- Fixed "'DeviceDataResult' object is not a mapping" error when converting Pydantic v2 models to dictionaries in coordinator
- Added robust conversion with multiple fallback strategies (model_dump for Pydantic v2, dict for v1, vars fallback)
- Added debug logging to help diagnose future data conversion issues
- Improved error handling for API data conversion edge cases

### Technical Details
- The issue occurred when all data sources (XHR, Web API, Cloud API) failed for a device, leaving the coordinator with a DeviceDataResult object that couldn't be converted to a dict
- The fix ensures proper conversion regardless of Pydantic version or edge cases
- Debug logging now tracks which conversion method is being used (e.g., "Using model_dump() for conversion", "Using dict() for Pydantic v1", etc.)

## [2.0.2] - Previous Release

## [2.0.1] - Previous Release

## [2.0.0] - Previous Release
