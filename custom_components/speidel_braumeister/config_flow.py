"""Config flow for Speidel Braumeister integration."""

import asyncio
import logging
from collections.abc import Mapping
from typing import Any, Optional

import voluptuous as vol
from aiohttp import ClientError, ClientTimeout

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from .kit_client import (
    KIT_MODE, KitAuthError, KitBusyError, KitCertificateError, KitClient, KitError,
    certificate_fingerprint, origin_for,
)

from .api import SpeidelApiError, SpeidelAuthError, SpeidelBraumeisterAPI, SpeidelConnectionError
from .const import (
    DOMAIN,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_MACHINE_UUID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    CONF_LOCAL_ONLY,
    BRIDGE_STATUS_URL,
)

_LOGGER = logging.getLogger(__name__)


async def async_bridge_devices(hass: HomeAssistant) -> list[str]:
    """Read known devices locally; a known device need not currently be online."""
    session = async_get_clientsession(hass)
    async with session.get(BRIDGE_STATUS_URL, timeout=ClientTimeout(total=2)) as response:
        response.raise_for_status()
        status = await response.json()
    if not isinstance(status, dict) or not isinstance(status.get("devices"), list):
        raise ValueError("Invalid Bridge status")
    devices = set()
    for device in status["devices"]:
        if not isinstance(device, dict) or not isinstance(device.get("device_id"), str):
            raise ValueError("Invalid Bridge device")
        device_id = device["device_id"].strip()
        if not device_id:
            raise ValueError("Empty Bridge device ID")
        devices.add(device_id)
    return sorted(devices)

# Schema for authentication
STEP_AUTH_DATA_SCHEMA = vol.Schema(
    {
        vol.Optional(KIT_MODE, default=False): bool,
        vol.Optional(CONF_LOCAL_ONLY, default=False): bool,
        vol.Optional(CONF_USERNAME): str,
        vol.Optional(CONF_PASSWORD): str,
    }
)

# Schema for machine UUID
STEP_MACHINE_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("name", default="Braumeister"): str,
        vol.Required(CONF_MACHINE_UUID): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            vol.Coerce(int), vol.Range(min=10, max=3600)
        ),
    }
)


async def validate_auth(hass: HomeAssistant, username: str, password: str) -> dict[str, Any]:
    """Validate credentials."""
    api = SpeidelBraumeisterAPI(username, password)
    try:
        await api.authenticate()
        return {
            "success": True,
            "user_id": api.user_id,
        }
    finally:
        await api.close()


class SpeidelBraumeisterConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Speidel Braumeister."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._username: Optional[str] = None
        self._password: Optional[str] = None
        self._auth_info: Optional[dict] = None
        self._kit_candidate: str | None = None

    async def async_step_user(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> FlowResult:
        """Handle the initial step (authentication)."""
        errors: dict[str, str] = {}

        if user_input is not None:
            if user_input.get(KIT_MODE):
                return await self.async_step_kit_address()
            if user_input.get(CONF_LOCAL_ONLY):
                return await self.async_step_local()
            username = user_input.get(CONF_USERNAME, "")
            password = user_input.get(CONF_PASSWORD, "")

            try:
                auth_info = await validate_auth(self.hass, username, password)
            except SpeidelAuthError as err:
                _LOGGER.error("Auth error: %s", err)
                errors["base"] = "invalid_auth"
            except (SpeidelApiError, SpeidelConnectionError) as err:
                _LOGGER.error("API error: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during authentication")
                errors["base"] = "unknown"
            else:
                self._username = username
                self._password = password
                self._auth_info = auth_info
                
                # Ask for machine UUID
                return await self.async_step_machine()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_AUTH_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_kit_address(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self._kit_origin = origin_for(user_input["address"])
                self._kit_name = user_input["name"]
                if self._kit_configured(self._kit_origin):
                    return self.async_abort(reason="already_configured")
                self._kit_pin = await certificate_fingerprint(self._kit_origin)
                return await self.async_step_kit_login()
            except (ValueError, OSError, TimeoutError):
                errors["base"] = "kit_connect"
        return self.async_show_form(step_id="kit_address", errors=errors, data_schema=vol.Schema({
            vol.Required("name", default=(user_input or {}).get("name", "Braumeister V2")): str,
            vol.Required("address", default=(user_input or {}).get("address", "https://speidel-braumeister.local:8443")): str,
        }))

    async def async_step_kit_login(self, user_input=None):
        errors = {}
        if user_input is not None:
            client = KitClient(self._kit_origin, self._kit_pin, user_input[CONF_PASSWORD])
            try:
                await client.status()
            except KitAuthError:
                errors["base"] = "kit_auth"
            except KitBusyError:
                errors["base"] = "kit_busy"
            except KitCertificateError:
                return await self.async_step_kit_certificate()
            except KitError:
                errors["base"] = "kit_connect"
            else:
                data = {"transport": KIT_MODE, "address": self._kit_origin, "certificate_sha256": self._kit_pin,
                        CONF_MACHINE_UUID: f"kit:{self._kit_origin}", CONF_LOCAL_ONLY: True,
                        CONF_PASSWORD: user_input[CONF_PASSWORD]}
                if self.source == "reauth":
                    return self.async_update_reload_and_abort(self._get_reauth_entry(), data_updates=data)
                if self.source == config_entries.SOURCE_RECONFIGURE:
                    # New address, same device: keep the machine ID so device and entity IDs stay
                    return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data_updates={
                        "address": self._kit_origin, "certificate_sha256": self._kit_pin,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    })
                # Claim the device only after sign-in. A closed password form may
                # otherwise keep a subsequent setup from reaching this step.
                await self.async_set_unique_id(data[CONF_MACHINE_UUID])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=self._kit_name, data=data)
            finally:
                await client.close()
        return self.async_show_form(step_id="kit_login", errors=errors, description_placeholders={
            "address": self._kit_origin, "fingerprint": self._kit_pin,
        }, data_schema=vol.Schema({vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD))}))

    async def async_step_kit_certificate(self, user_input=None):
        """Show a replacement certificate before accepting a password for it."""
        if user_input is not None and self._kit_candidate is not None:
            self._kit_pin = self._kit_candidate
            return await self.async_step_kit_login()

        errors = {}
        try:
            self._kit_candidate = await certificate_fingerprint(self._kit_origin)
        except (OSError, TimeoutError):
            self._kit_candidate = None
            errors["base"] = "kit_connect"
        if self._kit_candidate == self._kit_pin:
            return await self.async_step_kit_login()
        return self.async_show_form(
            step_id="kit_certificate", data_schema=vol.Schema({}), errors=errors,
            description_placeholders={"address": self._kit_origin, "previous": self._kit_pin,
                                      "candidate": self._kit_candidate or "—"},
        )

    async def async_step_local(self, user_input=None) -> FlowResult:
        """Configure a local device without creating or authenticating a cloud client."""
        errors = {}
        devices = []
        try:
            devices = await async_bridge_devices(self.hass)
        except (ClientError, asyncio.TimeoutError, ValueError):
            errors["base"] = "cannot_connect"
        else:
            if not devices:
                errors["base"] = "no_local_devices"
        if user_input is not None and "cannot_connect" not in errors.values():
            machine = user_input[CONF_MACHINE_UUID].strip()
            device_id = machine.split(".")[0].lower()
            if self._device_already_configured(machine):
                return self.async_abort(reason="already_configured")
            if device_id not in {device.split(".")[0].lower() for device in devices}:
                errors["base"] = "unknown_local_device"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input.get("name", "Braumeister"), data={
                    CONF_MACHINE_UUID: machine, CONF_LOCAL_ONLY: True,
                })
        return self.async_show_form(step_id="local", errors=errors, data_schema=vol.Schema({
            vol.Required("name", default=(user_input or {}).get("name", "Braumeister")): str,
            vol.Required(CONF_MACHINE_UUID): vol.In(devices) if devices else str,
        }))

    def _kit_configured(self, origin: str, ignore: str | None = None) -> bool:
        """A controller entry with this address exists (its ID keeps the first address)."""
        return any(
            entry.entry_id != ignore
            and (entry.unique_id == f"kit:{origin}" or entry.data.get("address") == origin)
            for entry in self._async_current_entries()
        )

    def _device_already_configured(self, machine: str) -> bool:
        """Match both cloud combined UUIDs and local long IDs, including legacy entries."""
        device_id = machine.split(".")[0].lower()
        return any(
            entry.data.get(CONF_MACHINE_UUID, "").strip().split(".")[0].lower() == device_id
            for entry in self._async_current_entries()
        )

    async def async_step_machine(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> FlowResult:
        """Handle the machine UUID entry step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            machine_uuid = user_input[CONF_MACHINE_UUID].strip()
            name = user_input.get("name", "Braumeister")
            if self._device_already_configured(machine_uuid):
                return self.async_abort(reason="already_configured")
            # Entries created before unique IDs existed are matched by their data
            self._async_abort_entries_match({CONF_MACHINE_UUID: machine_uuid})
            await self.async_set_unique_id(machine_uuid.lower())
            self._abort_if_unique_id_configured()
            scan_interval = user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

            return self.async_create_entry(
                title=name,
                data={
                    CONF_USERNAME: self._username,
                    CONF_PASSWORD: self._password,
                    CONF_MACHINE_UUID: machine_uuid,
                    CONF_SCAN_INTERVAL: scan_interval,
                },
            )

        return self.async_show_form(
            step_id="machine",
            data_schema=STEP_MACHINE_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "help_text": "Enter your Braumeister's Machine UUID. You can find this in the My Speidel app or web interface."
            },
        )

    async def async_step_reconfigure(self, user_input: Optional[dict[str, Any]] = None) -> FlowResult:
        """Change the MySpeidel login, or the address of a touchscreen controller V2."""
        entry = self._get_reconfigure_entry()
        if entry.data.get("transport") == KIT_MODE:
            return await self.async_step_reconfigure_kit()
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            try:
                await validate_auth(self.hass, username, user_input[CONF_PASSWORD])
            except SpeidelAuthError:
                errors["base"] = "invalid_auth"
            except (SpeidelApiError, SpeidelConnectionError):
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during reconfiguration")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_USERNAME: username, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")): str,
                vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),
            errors=errors,
        )

    async def async_step_reconfigure_kit(self, user_input: Optional[dict[str, Any]] = None) -> FlowResult:
        """New address of the touchscreen controller V2; certificate and sign-in are checked again."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                origin = origin_for(user_input["address"])
                if self._kit_configured(origin, ignore=entry.entry_id):
                    return self.async_abort(reason="already_configured")
                self._kit_origin = origin
                self._kit_pin = await certificate_fingerprint(origin)
                return await self.async_step_kit_login()
            except (ValueError, OSError, TimeoutError):
                errors["base"] = "kit_connect"
        return self.async_show_form(step_id="reconfigure_kit", errors=errors, data_schema=vol.Schema({
            vol.Required("address", default=(user_input or {}).get("address", entry.data["address"])): str,
        }))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """The stored password was rejected: ask for a new one."""
        if entry_data.get("transport") == KIT_MODE:
            self._kit_origin, self._kit_pin = entry_data["address"], entry_data["certificate_sha256"]
            return await self.async_step_kit_certificate()
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> FlowResult:
        """Check the new password and reload the entry with it."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await validate_auth(self.hass, entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            except SpeidelAuthError:
                errors["base"] = "invalid_auth"
            except (SpeidelApiError, SpeidelConnectionError):
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during reauthentication")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
) -> "SpeidelBraumeisterOptionsFlow":
        """Get the options flow for this handler."""
        return SpeidelBraumeisterOptionsFlow(config_entry)


class SpeidelBraumeisterOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Speidel Braumeister."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize the options flow."""
        self._config_entry = config_entry

    async def async_step_kit_options(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="kit_options", data_schema=vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=self._config_entry.options.get(CONF_SCAN_INTERVAL, 10)):
                vol.All(vol.Coerce(int), vol.Range(min=3, max=3600)),
        }))

    async def async_step_init(
        self, user_input: Optional[dict[str, Any]] = None
    ) -> FlowResult:
        """Handle options flow initialization."""
        if self._config_entry.data.get("transport") == KIT_MODE:
            return await self.async_step_kit_options(user_input)
        errors = {}
        if user_input is not None:
            if not user_input.get(CONF_LOCAL_ONLY, self._config_entry.data.get(CONF_LOCAL_ONLY, False)) and not (
                self._config_entry.data.get(CONF_USERNAME) and self._config_entry.data.get(CONF_PASSWORD)
            ):
                errors["base"] = "cloud_credentials_required"
            else:
                return self.async_create_entry(title="", data=user_input)

        options_schema = vol.Schema(
            {
                vol.Optional(CONF_LOCAL_ONLY, default=self._config_entry.options.get(
                    CONF_LOCAL_ONLY, self._config_entry.data.get(CONF_LOCAL_ONLY, False))): bool,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=self._config_entry.options.get(
                        CONF_SCAN_INTERVAL,
                        self._config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=10, max=3600)),
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=options_schema,
            errors=errors,
        )
