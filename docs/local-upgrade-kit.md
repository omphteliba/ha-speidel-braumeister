# Braumeister with touchscreen controller V2

Home Assistant reads the display and kettle temperature directly over local HTTPS without a MySpeidel Plus subscription. You can add the controller alongside a classic Braumeister.

We tested a 20 L Braumeister retrofitted with Speidel’s upgrade set, **Update Set - Steuerung BM20**, part **00092**. The set includes the **Braumeistersteuerung V2**. The controller ran firmware **2.0.4-rc.0**. [Speidel product page](https://shop.speidels-braumeister.de/de/zubehoer/ersatzteile-braumeister/update-set-steuerung-bm20).

Speidel sells the upgrade set for other kettle sizes too: **Update Set - Steuerung BM10**, **Update Set - Steuerung BM20**, and **Update Set - Steuerung für BM50** with one or two pumps ([Speidel spare parts](https://shop.speidels-braumeister.de/de/zubehoer/ersatzteile-braumeister)). Only the BM20 set has been tested so far.

A [Braumeister PLUS 50 L owner](https://github.com/omphteliba/ha-speidel-braumeister/issues/7#issuecomment-7652699954) also confirmed that the local display image and temperature sensor work on **2.0.4-rc.0**. The report does not specify whether the V2 controller was factory-installed or retrofitted.

## Connect the controller

1. On the controller, open **Settings → MySpeidel → Local remote access**. Set a local device password and enable local access. The controller displays its HTTPS address, typically on port 8443. The firmware tested here turns off MySpeidel while local remote access is active.
2. In Home Assistant, open **Settings → Devices & services → Add integration → Speidel Braumeister**. Select **Braumeister with touchscreen controller V2 (also sold as an upgrade set)**. Enter the address shown on the controller and give it a distinct name.
3. Check the displayed SHA-256 certificate fingerprint and enter the local device password. The controller allows one local web session at a time. If its own web interface already has a session, select **Sign out** there and retry in Home Assistant.

The controller’s device page lists its display image and kettle temperature. Add either entity to a dashboard. The default polling interval is 10 seconds.

MySpeidel Plus connection and DNS behavior have not been tested on this controller. Whether an AdGuard Home DNS rewrite could direct it to the classic bridge is an open question.

## Temperature source

Two authenticated `GET /status` responses from the tested BM20 contained exactly four fields (`control`, `expiresIn`, `height`, and `width`). The sensor reads the temperature digits from the header of the 800 × 480 image returned by `/frame`. On the physical controller, the display and the Home Assistant sensor both showed **21.4 °C** in **Settings** and on the **Start menu**. Regression tests use display samples at **21.4, 21.5, 21.6, and 23.4 °C**. If the digits are too ambiguous to read, the sensor reports **unknown**.

## Add the live dashboard card

1. In Home Assistant's dashboard resources, add `/speidel_braumeister/upgrade-kit-display.js?v=1` as a **JavaScript module**. The resource is served by Home Assistant.
2. On the controller's device page, copy the entity ID of its **Display** image. Add a **Manual** card to your dashboard and replace the example entity ID with yours.

```yaml
type: custom:speidel-kit-display
entity: image.braumeister_v2_display
title: Braumeister V2
```

Click, tap, drag, or scroll directly on the live image. A locked controller shows its own unlock slider. Enable remote control on the controller (**Bedienen erlauben** in German) to send input. A user with read-only entity access can view the display. **Pause** releases the dashboard's live view. When the last viewer leaves, Home Assistant releases the shared device session.
