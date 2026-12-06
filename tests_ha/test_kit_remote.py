import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speidel_braumeister import kit_coordinator
from custom_components.speidel_braumeister.const import DOMAIN


async def test_live_display_over_ha_websocket(hass, hass_ws_client):
    class Device:
        def __init__(self):
            self.inputs = []
            self.closed = asyncio.Event()
            self.allow_control = True
            self.sessions = 0

        @asynccontextmanager
        async def display_session(self):
            self.sessions += 1
            try:
                yield
            finally:
                self.closed.set()

        async def display_frame(self, tag):
            return (None if tag == "a" else b"\xff\xd8image"), "a", self.allow_control

        async def display_input(self, event, deadline):
            self.inputs.append(event)

    kit = Device()
    kit.status = AsyncMock(return_value={"width": 800, "height": 480, "control": True})
    kit.frame = AsyncMock(return_value=(b"screen", "a"))
    kit.close = AsyncMock()
    entry = MockConfigEntry(domain=DOMAIN, title="Test Kit", data={
        "transport": "upgrade_kit", "machine_uuid": "test-kit", "address": "https://kit.local",
        "certificate_sha256": "11" * 32, "password": "test",
    })
    entry.add_to_hass(hass)
    with patch.object(kit_coordinator, "KitClient", return_value=kit), \
            patch.object(kit_coordinator, "read_temperature", return_value=21.5):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        image_id = next(e.entity_id for e in entries if e.domain == "image")
        sensor_id = next(e.entity_id for e in entries if e.domain == "sensor")
        first = await hass_ws_client(hass)
        second = await hass_ws_client(hass)

        async def next_result(ws):
            while True:
                message = await asyncio.wait_for(ws.receive_json(), 4)
                if message["type"] == "result":
                    return message

        async def subscribe(ws):
            await ws.send_json_auto_id({"type": f"{DOMAIN}/display/subscribe", "entity_id": image_id})
            assert (await next_result(ws))["success"]
            return (await asyncio.wait_for(ws.receive_json(), 4))["event"]

        async def send(ws, token, event, entity=image_id):
            await ws.send_json_auto_id({"type": f"{DOMAIN}/display/input", "entity_id": entity,
                                        "view": token, "event": event})
            return await next_result(ws)

        frame = await subscribe(first)
        assert frame["mime"] == "image/jpeg" and frame["image"] and frame["control"]
        view = frame["view"]
        other = (await subscribe(second))["view"]
        assert view != other and kit.sessions == 1
        point = {"x": 799, "y": 479}
        assert not (await send(first, view, {"kind": "down", "x": 800, "y": 480}))["success"]
        assert not (await send(second, view, {"kind": "down", **point}))["success"]
        assert not (await send(first, view, {"kind": "down", **point}, sensor_id))["success"]
        assert not kit.inputs
        assert (await send(first, view, {"kind": "down", **point}))["success"]
        assert not (await send(second, other, {"kind": "up", **point}))["success"]
        assert (await send(first, view, {"kind": "up", **point}))["success"]
        assert [e["kind"] for e in kit.inputs] == ["down", "up"]
        connection = next(c for (c, token) in entry.runtime_data.display.viewers if token == view)
        with patch.object(type(connection.user.permissions), "check_entity", side_effect=lambda e, p: p == "read"):
            denied = await send(first, view, {"kind": "wheel", "delta": 10, **point})
            assert denied["error"]["code"] == "unauthorized"
        kit.allow_control = False
        while (await asyncio.wait_for(first.receive_json(), 4))["event"]["control"]:
            pass
        assert not (await send(first, view, {"kind": "down", **point}))["success"]
        kit.allow_control = True
        while not (await asyncio.wait_for(first.receive_json(), 4))["event"]["control"]:
            pass
        assert (await send(first, view, {"kind": "down", **point}))["success"]
        await first.close()
        await second.close()
        await asyncio.wait_for(kit.closed.wait(), 4)
        assert kit.inputs[-1] == {"kind": "cancel"}
        assert await hass.config_entries.async_unload(entry.entry_id)
