# Speidel Braumeister Home Assistant Integration

[![hacs][hacs-badge]][hacs]
[![GitHub Release][release-badge]][release]
[![License][license-badge]][license]
[![Tests][tests-badge]][tests]

A Home Assistant integration for Speidel Braumeister brewing systems via the My Speidel Cloud API. This integration allows you to monitor your Braumeister brewing process with real-time data and recipe information. Not every Braumeister works yet, see [Device Requirements](#device-requirements).

## Features

### Braumeister with touchscreen controller V2

Home Assistant reads the display and kettle temperature directly over HTTPS. This was tested on the BM20 retrofit sold by Speidel as an upgrade set. [Connect the touchscreen controller V2](docs/local-upgrade-kit.md).

### Local-only Bridge mode

Enable **Local Bridge only (no cloud)** in the integration options and set
`forward_to_cloud: false` in the Bridge app. The integration then starts without
cloud authentication and polls the local Bridge every five seconds, with no
cloud metadata requests or cloud fallback. Existing entries and entity IDs are
preserved. New local entries select a device discovered by the Bridge, without a
MySpeidel account. Initial setup checks that the Bridge is reachable and knows
the device; already configured entries can still start offline.
See [setup, behavior and test coverage](docs/local-bridge-mode.md).

### Device connection warning

The diagnostic **Check device connection** binary sensor warns after 120 seconds
without advancing device timestamps. It retains last-known brewing and heater
permission for notification/dashboard use, without issuing device commands.
See [behavior, limits and hardware observations](docs/device-connection-monitor.md).

### Sensors

| Sensor | Description |
|--------|-------------|
| Connection Status | Shows the connection status: `online`, `offline`, or `invalid_uuid` |
| Temperature | Current temperature reading from the Braumeister |
| Target Temperature | The target temperature for the current phase |
| Pump Status | Current pump state (Ein/Aus - German for On/Off) |
| Heating Status | Current heating element state (Ein/Aus) |
| Process Status | Current brewing process status: idle, waiting for start (recipe selected), running, finished |
| Current Phase | Current brewing phase as reported by the device in German (e.g. Einmaischen = mash-in, Rast = rest, Kochen = boil) |
| Elapsed Step Time | Device-reported elapsed rest or boil time in seconds, including hop-addition prompts; unknown outside timed steps |
| Remaining Time | Estimated remaining time for the current phase |
| Next Hop Addition | Minutes until the next hop addition while boiling, from the recipe on the device and the boil timer; `0` while its alarm is shown, unknown outside the boil and after the last addition. Attributes: `number` and `total` (e.g. 2 of 2), `minutes_before_end` as set in the recipe |
| Brew Name | Name of the current brew/recipe |
| Device Type | Braumeister model (e.g., "Braumeister 20 Liter"); disabled by default |
| Device Mode | Current mode as reported by the device (e.g. Automatik = automatic program, wartet = waiting); disabled by default, Process Status covers the same in fixed states |
| Current Step | Full step name (e.g., "Stone IPA – Einmaischen") |
| Brewing Progress | Progress percentage of the current brew |
| Last Online | Last time the device was online |
| Device Recipes | Number of recipes stored on the Braumeister; each recipe (mash-in, rests, boil time, hop additions) is listed in the `recipes` attribute |
| Subscription Required | Whether MySpeidel reports that a subscription is needed; disabled by default |

Connection Status, Subscription Required, Device Type, Last Online and RTC offset are diagnostic entities (shown under *Diagnostic* on the device page). Disabled entities can be enabled on the device page.

RTC diagnostics compare the device display clock with Home Assistant local time using fresh, advancing device timestamps. **RTC offset** reports signed minutes; **Check RTC** warns when the absolute offset is at least 6 minutes for 3 minutes. Missing or stale samples are unknown, and offline devices are unavailable. While **Check RTC** is on, a repair issue under **Settings → System → Repairs** shows the offset; it disappears once the clock is within 5 minutes again. The integration does not set the device clock.

### Binary Sensors

| Binary Sensors | Description |
|-----------------|-------------|
| Alarm | Turns `on` when the Braumeister shows an alarm and waits for you: mash-in temperature reached, rest end reached, remove lid, hop addition, or brew finished. The attribute `alarm_type` tells which one |

#### Alarms

The alarm is `on` while the Braumeister beeps and waits for you, the same rule the My Speidel web display uses. The `alarm_type` attribute names it:

| `alarm_type` | Braumeister shows |
|---|---|
| `mash_in_temperature_reached` | Mash-in temperature reached – add the malt |
| `rest_end_reached` | Rest end reached |
| `remove_lid` | Remove the lid (just before the boil) |
| `hop_addition` | Add hops |
| `brew_finished` | Brew finished |

Example automation – a push message for every alarm:

```yaml
automation:
  - alias: Braumeister alarm
    triggers:
      - trigger: state
        entity_id: binary_sensor.braumeister_alarm
        to: "on"
    actions:
      - action: notify.notify
        data:
          title: Braumeister
          message: "{{ state_attr('binary_sensor.braumeister_alarm', 'alarm_type') | replace('_', ' ') }}"
```

Short alarms such as hop additions can be missed with the default 30-second web polling. With the [Braumeister Bridge](#local-mode-braumeister-bridge-optional) the device reports every second.

### Recipe Information

The Brew Name sensor includes additional attributes:
- `recipe_slot` - Which device slot (0-8) the recipe is loaded from
- `recipe_matched` - Whether the recipe was found in your account
- `account_recipe_id` - The account recipe ID if matched
- `recipe_date` - Recipe creation date

### Translations

The integration includes translations for:
- 🇬🇧 English (default)
- 🇩🇪 German (Deutsch)

Sensor names are automatically displayed in your Home Assistant language.

## Installation

### Marketplace (Home Assistant 2026.11 and newer, recommended)

Since Home Assistant 2026.11, HACS is built in as the **Marketplace**. This integration is not in its default list, so add it by link:

1. Go to **Settings** > **Marketplace**
2. Select **Add from link** in the upper right corner
3. Enter `omphteliba/ha-speidel-braumeister` (or the full GitHub URL) and select **Add**. If the Marketplace asks for the type, choose **Integration**
4. The first time, the Marketplace asks you to connect GitHub: select **Continue**, open the link, enter the code shown and approve. No password is entered in Home Assistant
5. Open **Speidel Braumeister** and select **Install**, then **Install** again
6. Set it up as described under [Configuration](#configuration). If Home Assistant shows a repair asking for a restart, restart first

Updates appear under **Settings** > **Updates**; after updating, restart Home Assistant.

### HACS (Home Assistant 2026.10 and older)

1. Open HACS, select the ⋮ menu in the upper right corner and then **Custom repositories**
2. Enter `https://github.com/omphteliba/ha-speidel-braumeister`, choose the category **Integration** and select **Add**
3. Search for "Speidel Braumeister", open it and select **Download**
4. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/speidel_braumeister` directory to your Home Assistant `custom_components` folder
2. Restart Home Assistant

## Configuration

### Via UI (Recommended)

1. Go to **Settings** > **Devices & Services**
2. Click **Add Integration**
3. Search for "Speidel Braumeister"
4. Enter your My Speidel credentials:
   - **Username**: Your My Speidel account username
   - **Password**: Your My Speidel account password
5. Enter the device settings:
   - **Device Name**: the name of the device in Home Assistant, e.g. "Braumeister"
   - **Machine UUID**: see [Finding Your Machine UUID](#finding-your-machine-uuid)
   - **Scan Interval**: how often data is fetched, 10 to 3600 seconds (default 30)

If the login fails, the dialog shows whether the credentials were wrong or My Speidel could not be reached, and you can try again. A Braumeister that is already set up cannot be added a second time.

To change the scan interval later: **Settings** > **Devices & Services** > **Speidel Braumeister** > **Configure**.

If you change your My Speidel password, Home Assistant asks you under **Settings** > **Devices & Services** to re-authenticate the integration. Enter the new password there; the integration does not have to be removed and set up again.

### Changing the Setup

**Settings** > **Devices & Services** > **Speidel Braumeister**, ⋮ menu of the entry > **Reconfigure**:

- Braumeister with the classic Wi-Fi module: change the MySpeidel username and password. A local-only entry gets a MySpeidel login this way, so cloud mode can then be switched on in the options.
- Touchscreen controller V2: enter a new address when the controller got a new IP address. The certificate and the local password are checked again; device and entities stay the same.

Polling interval and local/cloud mode are in the options (**Configure**).

### Removing the Integration

1. Go to **Settings** > **Devices & Services** > **Speidel Braumeister**
2. Click the ⋮ menu of the entry and select **Delete**
3. Optional: remove the files: in the Marketplace open **Speidel Braumeister**, ⋮ > **Uninstall** (on older versions in HACS ⋮ > **Remove**), or delete the `custom_components/speidel_braumeister` folder, and restart Home Assistant

Nothing is changed on the Braumeister or in your My Speidel account. If you use the Braumeister Bridge, uninstall the app under **Settings** > **Apps** and set the DNS server in the Braumeister's WiFi settings back to automatic.

## Actions

### Add one recipe to the touchscreen controller V2

Use the local action to add a new recipe and verify the saved contents. [Recipe format and outcomes](docs/upgrade-kit-recipes.md).

### Upload recipes (`speidel_braumeister.upload_recipes`)

Replaces **all** recipes on the Braumeister with the list you pass, without My Speidel. It needs the [Braumeister Bridge](#local-mode-braumeister-bridge-optional) with the app option `recipe_write_enabled` turned on (off by default), and the Braumeister must show the main menu with pump and heater off.

| Field | Meaning |
|---|---|
| `recipes` | 1 to 9 recipes in the order of the device slots |
| `config_entry_id` | Only needed if you have more than one Braumeister |

The format is the same as the `recipes` attribute of the **Device Recipes** sensor, so the easiest way is to copy that list (Settings > Developer tools > States), change it and upload it:

```yaml
action: speidel_braumeister.upload_recipes
data:
  recipes:
    - name: Weizen
      mash_in_temperature: 40
      rests:
        - {temperature: 44, minutes: 20}
        - {temperature: 63, minutes: 35}
        - {temperature: 78, minutes: 10}
      boil_minutes: 90
      hop_additions: [90, 15]
```

- `name`: letters, digits and punctuation without umlauts; longer names are cut to 14 characters
- `mash_in_temperature` and rest temperatures: 20 to 80 °C; 1 to 5 `rests` of 1 to 180 minutes each
- `boil_minutes`: 1 to 180; optional `boil_temperature`: 90 to 103 °C (default 103). The boil timer starts at this temperature; the heater stays on
- `hop_additions`: up to 6, in minutes before the end of the boil

The action waits until the Braumeister has confirmed every recipe (about 2 seconds each) and fails with a message if it does not. If an upload stops halfway, the device holds only the recipes written so far; upload again. While the Bridge forwards to My Speidel, My Speidel can later replace the list with the recipes of your account again.

## Example Dashboard

[`examples/brewery-dashboard.yaml`](examples/brewery-dashboard.yaml) is a ready-made brewery dashboard: temperature gauge, pump/heater/timer chips, progress bar, a pulsing alarm banner with the alarm text, the temperature curve with the target, and the current recipe plus all recipes on the device.

It needs these dashboard cards from the Marketplace (or HACS): **Mushroom**, **M3 Cards** ([j0sp0r/m3-cards](https://github.com/j0sp0r/m3-cards), for the temperature curve), **Bar Card** and **card-mod**. The ApexCharts card used before is archived and no longer maintained.

1. Settings → Dashboards → Add dashboard → New dashboard from scratch.
2. Open it, ⋮ → Edit dashboard → ⋮ → Raw configuration editor, and paste the file.
3. The file uses the entity IDs of an English installation with the device named "Braumeister" (e.g. `sensor.braumeister_temperature`). If yours differ – German entity names, or a `_2` suffix with several devices – replace them; the list is at the top of the file.

## Use Cases

- Get a push message when the Braumeister waits for you (malt, rest end, lid, hops, brew finished), see the [alarm automation](#alarms).
- Get ready for the next hop addition: a `numeric_state` trigger on **Next Hop Addition** (e.g. below 3 minutes) can remind you to weigh the hops.
- Follow temperature and target temperature of a brew in a dashboard or the history.
- Keep the recipe list of the device in Home Assistant, edit it and write it back with **Upload recipes**.
- Switch a fan or light when the boil starts, using *Process Status* and *Current Phase*.

## Local Mode: Braumeister Bridge (optional)

The Braumeister sends its status to the My Speidel cloud about once per second over plain HTTP. The **Braumeister Bridge** app receives this traffic directly in Home Assistant and forwards it to My Speidel, so the app and web interface keep working:

- status every second instead of every 30 s, so short alarms (hop additions) are not missed
- temperature, pump, heater and alarms keep working when the cloud is down
- the recipe list of the device is kept, also while it is off

**Setup** (Home Assistant OS / supervised only):

1. Settings → Apps → App store → ⋮ → Repositories → add `https://github.com/omphteliba/ha-speidel-braumeister`
2. Install and start **Braumeister Bridge**.
3. In the Braumeister's WiFi settings, set the **DNS server** to the IP of your Home Assistant. Only the Braumeister uses it.
4. Switch the Braumeister off and on. The integration uses the bridge automatically (debug log: `Got data via Braumeister Bridge`).

The Braumeister always connects to port 80. If another service already uses port 80 on your Home Assistant host (e.g. `emulated_hue`), see the app's [documentation](braumeister_bridge/DOCS.md). Protocol details: [docs/DEVICE_PROTOCOL.md](docs/DEVICE_PROTOCOL.md).

## Finding Your Machine UUID

The Machine UUID is a unique identifier for your Braumeister device. The Speidel Cloud API uses a combined format.

### Method 1: From the My Speidel Web Interface HTML (Most Reliable)

1. Log in to [My Speidel](https://www.myspeidel.com)
2. Go to your Braumeister's control page
3. Right-click on the page and select "View Page Source" or "Inspect"
4. Search for `data-machine=` or `var-device=` in the HTML
5. The full machine identifier is in this attribute

For example, if you find:
```html
<li class="teaser-box-item online" id="device_123" data-machine="1234567890ABCDEF.123" ...>
```

Then your Machine UUID is: **`1234567890ABCDEF.123`** (the full `data-machine` value)

### Method 2: From the URL

1. Log in to [My Speidel](https://www.myspeidel.com)
2. Navigate to your Braumeister's control page
3. Look at the URL in your browser's address bar
4. The number at the end is the short ID

For example:
```
https://www.myspeidel.com/braumeister/control/123
```

The short ID is `123`. **However**, the API may require the full combined format. Use Method 1 to get the full identifier.

### Which UUID Format to Use?

The integration supports multiple UUID formats and will try them automatically:
- **Combined format** (recommended): `1234567890ABCDEF.123`
- **Short ID**: `123`
- **Long UUID**: `1234567890ABCDEF`

**We recommend using the combined format** from the `data-machine` or `var device` attribute for best results.

## Prerequisites

### My Speidel Account

You need a **My Speidel account** with your Braumeister registered. The integration uses XHR polling (the same method as the web interface) which works for all users without requiring a subscription.

### Device Requirements

| Device | Firmware | Status |
|---|---|---|
| Braumeister 20 L with WiFi module | V1.1.27 | Works: MySpeidel cloud and Braumeister Bridge |
| Braumeister 20 L PLUS | V1.1.27 | Works: MySpeidel cloud and Braumeister Bridge |
| Braumeister 20 L with touchscreen controller V2 (Speidel's "Update Set – Steuerung BM20") | 2.0.4-rc.0 | Works locally: temperature, display image, live card, adding recipes |
| Braumeister PLUS 50 L with touchscreen controller V2 | 2.0.4-rc.0 | Local display image and temperature sensor work ([owner report in #7](https://github.com/omphteliba/ha-speidel-braumeister/issues/7#issuecomment-7652699954)) |
| Braumeister PLUS 50 L | 1.8.3-rc.0 | No data updates after setup ([earlier report in #7](https://github.com/omphteliba/ha-speidel-braumeister/issues/7#issuecomment-4207128286)) |
| Braumeister with factory-installed touchscreen controller V2 | – | Untested |

Other models and firmware versions are untested. Please report what works for yours. Does it not work? See [Helping with newer Braumeister models](docs/NEW_DEVICES.md): a diagnostics download is all we need to start.

- Device connected to your local WiFi network
- For cloud mode: device registered with My Speidel

## How It Works

### Data Fetching Priority

The integration uses multiple data sources for maximum reliability:

1. **Braumeister Bridge (optional)** - Local data from the device, if the app is installed and receiving
2. **XHR Polling** - Same method used by the My Speidel web interface
3. **Device Info JSON** - Additional metadata (device type, mode, step, progress)
4. **Cloud API v1.0 timeseries (fallback)** - Read-only process, phase, sensor and actor data, most likely only for newer Braumeister models (may require a subscription). The mapping is a best guess until owners of such devices confirm it, see [Helping with newer Braumeister models](docs/NEW_DEVICES.md)

### How Data Is Updated

- **MySpeidel cloud:** polled every 30 seconds by default (10–3600 s, option *Configure*). After HTTP 429 or 5xx errors, requests to MySpeidel pause for 30 seconds up to 5 minutes, or as long as MySpeidel asks ([details](docs/http-backoff.md)).
- **Braumeister Bridge:** the Braumeister sends its status about once per second; the integration reads it from the Bridge every 5 seconds in local-only mode and on every cloud poll otherwise.
- **Touchscreen controller V2:** the display image is read every 10 seconds by default (3–3600 s); the temperature is read from it.

### XHR Polling

The integration polls the web interface endpoints to get real-time data:

- **Status Endpoint**: `/braumeister/getDeviceStatusControl/{device_id}`
- **Device Info**: `/braumeister/getDeviceStatus/{device_id}` (JSON with metadata)
- **Recipes**: `/braumeister/getDeviceRecipes/{machine_id}`
- **Account Recipes**: `/recipes/index/my_recipes`

### Recipe Matching

The integration automatically matches recipes stored on your Braumeister device (up to 9 slots) with recipes in your My Speidel account:

1. **Exact match** - Recipe names match exactly (case-insensitive)
2. **Partial match** - Device recipe name is contained in account recipe name (e.g., "Low Rider Pale" matches "Low Rider Pale Ale")

This allows you to see the account recipe ID, creation date, and style for the currently brewing recipe.


## Known Limitations

- The Braumeister does not report the remaining time; *Remaining Time* is estimated, and *Elapsed Step Time* is only known during timed steps.
- Without the Braumeister Bridge, short alarms such as hop additions can be missed between cloud polls.
- The Braumeister Bridge needs the Braumeister's DNS server pointed at Home Assistant and only runs on Home Assistant OS or supervised installations.
- Recipe names are cut to 14 characters; boil temperatures go up to 103 °C, the maximum the Braumeister accepts.
- Touchscreen controller V2: the local interface reports no temperature, step or timers, so the temperature is read from the display image and is unknown when it cannot be read reliably. The controller allows one local session at a time, and enabling local remote access turns off MySpeidel on firmware 2.0.4-rc.0.
- The integration does not set the device clock; *Check RTC* only warns.
- Newer models with firmware 1.8.x are not supported yet, see [Supported devices](#device-requirements).

## Troubleshooting

### Connection Status Shows "invalid_uuid"

This means the Machine UUID you entered is not recognized by the Speidel Cloud API. 

1. Verify the UUID by following the steps in the **Finding Your Machine UUID** section above
2. Make sure you're using the correct account (the same one you see your Braumeister in on the My Speidel website)

### Connection Status Shows "offline"

This means:
- The Braumeister exists in your account but is not currently sending data
- The device may be turned off or not actively brewing
- The device may not be connected to WiFi

Check that:
1. Your Braumeister is powered on
2. The device is connected to WiFi
3. You can see live data in the My Speidel app/website

### Sensors show "Unknown"

If sensors show "Unknown" after setup:
1. Check that your Braumeister is online in the My Speidel app
2. Verify your credentials are correct
3. Check the Home Assistant logs for errors
4. Try reloading the integration from Settings > Devices & Services

## Debug Logging

To enable debug logging for this integration, add the following to your `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.speidel_braumeister: debug
```

## Community Projects

Projects by other Braumeister owners that build on this integration. They are maintained by their authors, not here.

- [ESPHome/LVGL displays](https://github.com/DanielP-1337/crowpanel-home-assistant) by DanielP-1337: a 7″ CrowPanel touchscreen and a 2.1″ rotary display for the Braumeister, using [Braumeister Local Menu](https://github.com/DanielP-1337/braumeister-menu-companion) and the Bridge for menu control (#45)
- [Braumeister display card](https://github.com/DanielP-1337/braumeister-display-card) by DanielP-1337: a multilingual dashboard card, e.g. for a wall tablet (#35)
- [Alexa skill](https://github.com/DanielP-1337/braumeister-alexa-skill) by DanielP-1337: read-only status by voice, in German (#27)
- [SwitchBot Universal Remote, local](https://github.com/DanielP-1337/homeassistant-switchbot-universal-remote-local) by DanielP-1337: a Bluetooth remote with four keys for the Braumeister's display buttons (#36)

Built something yourself? Tell us in an issue.

## Contributing

Contributions are welcome! Please read our contributing guidelines before submitting a pull request.

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## License

MIT License - see [LICENSE](LICENSE) file for details.

This is an unofficial community project. It is not affiliated with, endorsed by or supported by Speidel Tank- und Behälterbau GmbH. "Speidel" and "Braumeister" are trademarks of their respective owner and are used here to name the supported devices. The Speidel and Braumeister logos are used with kind permission of Speidel Tank- und Behälterbau GmbH; they are not covered by the MIT License.

## Support

- **Issues**: [GitHub Issues](https://github.com/omphteliba/ha-speidel-braumeister/issues)
- **Discussions**: [GitHub Discussions](https://github.com/omphteliba/ha-speidel-braumeister/discussions)

## Credits

- Speidel for the Braumeister brewing system and Cloud API
- The Home Assistant community for inspiration and support

This project was developed with AI assistance: the first version (up to v2.0.3) with GLM 5.3 by Z.AI, later changes with Claude by Anthropic. AI-assisted commits are marked with an `Assisted-by:` trailer.

[hacs]: https://github.com/custom-components/hacs
[hacs-badge]: https://img.shields.io/badge/Marketplace%20%2F%20HACS-Custom-orange.svg
[release]: https://github.com/omphteliba/ha-speidel-braumeister/releases
[release-badge]: https://img.shields.io/github/v/release/omphteliba/ha-speidel-braumeister
[license]: LICENSE
[license-badge]: https://img.shields.io/github/license/omphteliba/ha-speidel-braumeister
[tests-badge]: https://github.com/omphteliba/ha-speidel-braumeister/actions/workflows/tests.yml/badge.svg
[tests]: https://github.com/omphteliba/ha-speidel-braumeister/actions/workflows/tests.yml

Generic asynchronous recipe uploads and readiness checks: [API contract](docs/recipe-upload-api.md).
