"""Actions of the Speidel Braumeister integration.

upload_recipes replaces all recipes on the Braumeister through the Braumeister Bridge
app (option recipe_write_enabled). The recipes use the same shape as the "recipes"
attribute of the device-recipes sensor, so a list can be copied, edited and written back.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol
from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import BRIDGE_RECIPES_URL, DOMAIN
from .kit_client import KIT_MODE, KitBusyError, KitError

_LOGGER = logging.getLogger(__name__)

SERVICE_UPLOAD_RECIPES = "upload_recipes"
ATTR_RECIPES = "recipes"
ATTR_CONFIG_ENTRY = "config_entry_id"
POLL_INTERVAL = 2
UPLOAD_TIMEOUT = 180  # the Bridge gives up after 30 s + 10 s per step

SCHEMA = vol.Schema({
    vol.Required(ATTR_RECIPES): vol.All(cv.ensure_list, [dict]),
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
})


def _error(cls: type[HomeAssistantError], key: str, **placeholders: Any) -> HomeAssistantError:
    """Exception with a message from the translations (strings.json "exceptions")."""
    return cls(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={name: str(value) for name, value in placeholders.items()},
    )


def _coordinator(hass: HomeAssistant, entry_id: str | None):
    entries = {
        entry.entry_id: entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    }
    if not entry_id:
        # The recipe actions only work with the classic Wi-Fi module, so a touchscreen
        # controller V2 entry does not count when choosing the default Braumeister.
        classic = [eid for eid, entry in entries.items() if entry.data.get("transport") != KIT_MODE]
        if len(classic) != 1:
            raise _error(ServiceValidationError, "choose_braumeister")
        entry_id = classic[0]
    if entry_id not in entries:
        raise _error(ServiceValidationError, "entry_not_loaded", entry_id=entry_id)
    entry = entries[entry_id]
    if entry.data.get("transport") == KIT_MODE:
        raise _error(ServiceValidationError, "bridge_entry_required")
    return entry.runtime_data


async def _upload_recipes(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(hass, call.data.get(ATTR_CONFIG_ENTRY))
    device_id = coordinator._machine_uuid.split(".")[0]
    session = async_get_clientsession(hass)
    try:
        async with session.post(
            BRIDGE_RECIPES_URL, json={"device_id": device_id, "recipes": call.data[ATTR_RECIPES]},
            timeout=ClientTimeout(total=5),
        ) as response:
            text = await response.text()
            if response.status == 400:
                raise _error(ServiceValidationError, "bridge_rejected", detail=text)
            if response.status != 202:
                raise _error(HomeAssistantError, "bridge_error", detail=text, status=response.status)
            submitted = await response.json()
        job_id = submitted.get("job_id")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + UPLOAD_TIMEOUT
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            async with session.get(BRIDGE_RECIPES_URL, params={"job_id": job_id} if job_id else None,
                                   timeout=ClientTimeout(total=5)) as response:
                if response.status != 200:
                    raise _error(HomeAssistantError, "upload_status_unavailable", status=response.status)
                status: dict[str, Any] = await response.json()
            if status.get("result") not in ("queued", "sending") or loop.time() > deadline:
                break
    except (ClientError, asyncio.TimeoutError) as err:
        raise _error(HomeAssistantError, "bridge_unreachable", error=err or type(err).__name__) from err
    await coordinator.async_request_refresh()
    if status.get("result") != "confirmed":
        raise _error(
            HomeAssistantError, "upload_incomplete", result=status.get("result", "unknown"),
            written=status.get("written", 0), recipes=status.get("recipes", "?"),
        )
    _LOGGER.info("Uploaded %s recipes to the Braumeister", status.get("recipes"))
    return {"result": status["result"], "recipes": status.get("recipes")}


async def _recipe_request(hass: HomeAssistant, call: ServiceCall, operation: str) -> ServiceResponse:
    coordinator = _coordinator(hass, call.data.get(ATTR_CONFIG_ENTRY))
    device_id = coordinator._machine_uuid.split(".")[0]
    session = async_get_clientsession(hass)
    url = BRIDGE_RECIPES_URL
    kwargs = {"timeout": ClientTimeout(total=5)}
    method = "GET"
    if operation == "readiness":
        url += "/readiness"
        kwargs["params"] = {"device_id": device_id}
    elif operation == "status":
        kwargs["params"] = {"job_id": call.data["job_id"]}
    else:
        method = "POST"
        kwargs["json"] = {"device_id": device_id, "recipes": call.data[ATTR_RECIPES]}
    try:
        async with session.request(method, url, **kwargs) as response:
            if response.status not in (200, 202):
                detail = await response.text()
                if operation == "start" and response.status == 400:
                    raise _error(ServiceValidationError, "bridge_rejected", detail=detail)
                raise _error(HomeAssistantError, "bridge_error", detail=detail, status=response.status)
            result = await response.json()
    except (ClientError, asyncio.TimeoutError) as err:
        if operation == "start":
            raise _error(HomeAssistantError, "upload_start_uncertain") from err
        raise _error(HomeAssistantError, "bridge_unreachable", error=err or type(err).__name__) from err
    if result.get("device_id", "").lower() != device_id.lower():
        raise _error(ServiceValidationError, "job_other_device")
    return result


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's actions (once, not per config entry)."""

    async def add_kit_recipe(call):
        entry = hass.config_entries.async_get_entry(call.data[ATTR_CONFIG_ENTRY])
        if (entry is None or entry.domain != DOMAIN or entry.data.get("transport") != KIT_MODE
                or entry.state is not ConfigEntryState.LOADED):
            raise _error(ServiceValidationError, "kit_entry_required")
        try:
            return await entry.runtime_data.client.add_recipe(call.data["recipe"])
        except KitBusyError:
            return {"result": "rejected", "name": call.data["recipe"]["name"],
                    "http_status": 409, "reason": "session_busy"}
        except KitError as err:
            raise _error(HomeAssistantError, "kit_error", error=err) from err

    hass.services.async_register(DOMAIN, "add_kit_recipe", add_kit_recipe, schema=vol.Schema({
        vol.Required(ATTR_CONFIG_ENTRY): cv.string, vol.Required("recipe"): dict,
    }), supports_response=SupportsResponse.ONLY)

    async def handle(call: ServiceCall) -> ServiceResponse:
        return await _upload_recipes(hass, call)

    hass.services.async_register(
        DOMAIN, SERVICE_UPLOAD_RECIPES, handle, schema=SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )

    async def readiness(call: ServiceCall) -> ServiceResponse:
        return await _recipe_request(hass, call, "readiness")

    async def start(call: ServiceCall) -> ServiceResponse:
        return await _recipe_request(hass, call, "start")

    async def status(call: ServiceCall) -> ServiceResponse:
        return await _recipe_request(hass, call, "status")

    selection = {vol.Optional(ATTR_CONFIG_ENTRY): cv.string}
    for name, handler, schema in (
        ("recipe_upload_readiness", readiness, vol.Schema(selection)),
        ("start_recipe_upload", start, SCHEMA),
        ("recipe_upload_status", status, vol.Schema({**selection, vol.Required("job_id"): cv.string})),
    ):
        hass.services.async_register(DOMAIN, name, handler, schema=schema, supports_response=SupportsResponse.ONLY)
