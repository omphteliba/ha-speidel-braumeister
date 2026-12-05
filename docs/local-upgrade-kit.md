# Local touchscreen Upgrade Kit

Home Assistant reads the current display image and kettle temperature directly from the controller over HTTPS. A MySpeidel Plus subscription is optional. The kit can coexist with a classic Braumeister in the same Home Assistant installation.

## Connect the controller

1. On the kit, open **Settings → MySpeidel → Local remote access**. Set a local device password and enable local access. The controller displays its HTTPS address, typically on port 8443. The firmware tested here turns off MySpeidel while local remote access is active.
2. In Home Assistant, open **Settings → Devices & services → Add integration → Speidel Braumeister**. Select **Local touchscreen Upgrade-Kit**. Enter the address shown on the kit and give this controller a distinct name.
3. Check the displayed SHA-256 certificate fingerprint and enter the local device password. The kit allows one local web session at a time. If its own web interface already has a session, select **Sign out** there and retry in Home Assistant.

The kit's device page lists its display image and kettle temperature. Add either entity to a dashboard. The default polling interval is 10 seconds.

The temperature sensor reads the digits in the display header. On a physical kit running firmware **2.0.4-rc.0**, the display and the Home Assistant sensor both showed **21.4 °C** in **Settings** and on the **Start menu**. Regression tests use temperature cells captured from the kit at **21.4, 21.5, 21.6, and 23.4 °C**. If the digits are too ambiguous to read, the sensor reports **unknown**.

## Add the live dashboard card

1. In Home Assistant's dashboard resources, add `/speidel_braumeister/upgrade-kit-display.js?v=1` as a **JavaScript module**. The resource is served by Home Assistant.
2. Under the kit's device page, copy the entity ID of its **Display** image. Add a **Manual** card to your dashboard and replace the example entity ID with yours.

```yaml
type: custom:speidel-kit-display
entity: image.example_kit_display
title: Braumeister touchscreen
```

Click, tap, drag, or scroll directly on the live image. A locked controller shows its own unlock slider. Enable remote control on the kit (**Bedienen erlauben** in German) to send input. A user with read-only entity access can view the display. **Pause** releases the dashboard's live view. When the last viewer leaves, Home Assistant releases the shared device session.
