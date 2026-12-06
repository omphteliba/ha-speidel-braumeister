"""Live touchscreen over the dashboard user's authenticated Home Assistant connection."""
import asyncio
from base64 import b64encode
from contextlib import suppress
from pathlib import Path
from secrets import token_urlsafe

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv, entity_registry as er

from .const import DOMAIN
from .kit_client import KIT_MODE, KitError, frame_mime


class KitDisplay:
    """Fan out a single conditional frame request and arbitrate simultaneous touches."""

    def __init__(self, hass, client):
        self.hass = hass
        self.client = client
        self.viewers = {}
        self._wake = asyncio.Event()
        self._input_lock = asyncio.Lock()
        self._task = None
        self._closed = False
        self._owner = None
        self._last_input = 0.0
        self._last_frame = 0.0
        self._control = False
        self._image = None

    def watch(self, viewer, send):
        self.viewers[viewer] = send
        if self._image and self.hass.loop.time() - self._last_frame < 3:
            send({**self._image, "control": self._control})
        if self._task is None:
            self._start()
        self._wake.set()

    def _start(self):
        self._task = self.hass.async_create_background_task(
            self._stream(), "Speidel local touchscreen", eager_start=False
        )

    def unwatch(self, viewer):
        self.viewers.pop(viewer, None)
        self._wake.set()

    async def close(self):
        self._closed = True
        for send in list(self.viewers.values()):
            send({"ended": True})
        self.viewers.clear()
        self._wake.set()
        if self._task is not None:
            await self._task

    async def _cancel_press(self):
        if self._owner is not None:
            self._owner = None
            with suppress(KitError):
                await self.client.display_input({"kind": "cancel"}, None)

    async def _stream(self):
        tag = None
        finished = False
        try:
            async with self.client.display_session():
                try:
                    while self.viewers and not self._closed:
                        self._wake.clear()
                        delay = 0.4
                        try:
                            frame, tag, control = await self.client.display_frame(tag)
                            packet = {"control": control}
                            if frame is not None:
                                self._image = {"mime": frame_mime(frame), "image": b64encode(frame).decode("ascii")}
                                packet.update(self._image)
                            self._last_frame = self.hass.loop.time()
                            self._control = control
                        except KitError as err:
                            self._image = None
                            self._last_frame = 0.0
                            self._control = False
                            tag = None
                            packet = {"error": str(err)}
                            delay = 2.0
                        async with self._input_lock:
                            if (not self._control or self._owner not in self.viewers
                                    or self.hass.loop.time() - self._last_input > 1.2):
                                await self._cancel_press()
                        for send in list(self.viewers.values()):
                            send(packet)
                        if self.viewers:
                            with suppress(TimeoutError):
                                await asyncio.wait_for(self._wake.wait(), delay)
                finally:
                    async with self._input_lock:
                        await self._cancel_press()
            finished = True
        finally:
            self._image = None
            self._last_frame = 0.0
            self._control = False
            self._task = None
            if finished and self.viewers and not self._closed:
                self._start()

    async def input(self, viewer, event):
        received = self.hass.loop.time()
        kind = event["kind"]
        async with self._input_lock:
            if viewer not in self.viewers:
                raise KitError("The display session has ended.")
            if kind == "cancel":
                if self._owner == viewer:
                    await self._cancel_press()
                return
            if not self._control or received - self._last_frame > 3 or self._image is None:
                raise KitError("The display is unavailable or the controller is in view-only mode.")
            if kind in ("down", "wheel"):
                if self._owner is not None:
                    raise KitError("Another touch is active.")
                if kind == "down":
                    self._owner = viewer
            elif self._owner != viewer:
                raise KitError("This touch has ended.")
            try:
                await self.client.display_input(event, received + 0.75)
            except KitError:
                await self._cancel_press()
                self._wake.set()
                raise
            self._last_input = self.hass.loop.time()
            if kind == "up":
                self._owner = None
            if kind != "heartbeat":
                self._wake.set()


def _display_for(hass, connection, msg, permission):
    entity_id = msg["entity_id"]
    if not connection.user.permissions.check_entity(entity_id, permission):
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "Access to this display was denied.")
        return None
    entity = er.async_get(hass).async_get(entity_id)
    if entity and entity.domain == "image" and entity.platform == DOMAIN and entity.config_entry_id:
        entry = hass.config_entries.async_get_entry(entity.config_entry_id)
        if (entry and entry.state is ConfigEntryState.LOADED and entry.data.get("transport") == KIT_MODE
                and entity.unique_id == f"{entry.data['machine_uuid']}_display"):
            return entry.runtime_data.display
    connection.send_error(msg["id"], "not_found", "The display of the touchscreen controller V2 is unavailable.")
    return None


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/display/subscribe", vol.Required("entity_id"): cv.entity_id,
})
@callback
def _watch(hass, connection, msg):
    display = _display_for(hass, connection, msg, POLICY_READ)
    if display is None:
        return
    viewer = (connection, token_urlsafe(12))
    entity_id = msg["entity_id"]

    def send(packet):
        if not connection.user.permissions.check_entity(entity_id, POLICY_READ):
            display.unwatch(viewer)
            connection.send_event(msg["id"], {"error": "Read access to the display was revoked."})
            return
        control = packet.get("control", False) and connection.user.permissions.check_entity(entity_id, POLICY_CONTROL)
        connection.send_event(msg["id"], {**packet, "control": control, "view": viewer[1]})

    connection.subscriptions[msg["id"]] = lambda: display.unwatch(viewer)
    connection.send_result(msg["id"])
    display.watch(viewer, send)


_POINT = {vol.Required("x"): vol.All(int, vol.Range(min=0, max=799)),
          vol.Required("y"): vol.All(int, vol.Range(min=0, max=479))}
_EVENT = vol.Any(
    {vol.Required("kind"): vol.In(("down", "move", "up")), **_POINT},
    {vol.Required("kind"): "wheel", **_POINT, vol.Required("delta"): vol.All(int, vol.Range(min=-240, max=240))},
    {vol.Required("kind"): vol.In(("heartbeat", "cancel"))},
)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/display/input", vol.Required("entity_id"): cv.entity_id,
    vol.Required("view"): vol.All(str, vol.Length(min=1, max=40)), vol.Required("event"): _EVENT,
})
@websocket_api.async_response
async def _input(hass, connection, msg):
    display = _display_for(hass, connection, msg, POLICY_CONTROL)
    if display is None:
        return
    try:
        await display.input((connection, msg["view"]), msg["event"])
    except KitError as err:
        connection.send_error(msg["id"], "input_rejected", str(err))
    else:
        connection.send_result(msg["id"])


async def async_setup_display(hass):
    filename = "upgrade-kit-display.js"
    await hass.http.async_register_static_paths([
        StaticPathConfig(f"/{DOMAIN}/{filename}", str(Path(__file__).with_name(filename)), False)
    ])
    websocket_api.async_register_command(hass, _watch)
    websocket_api.async_register_command(hass, _input)
