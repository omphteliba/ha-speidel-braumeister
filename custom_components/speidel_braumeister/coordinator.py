"""Data coordinator for the Speidel Braumeister integration."""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SpeidelBraumeisterAPI, SpeidelAuthError, SpeidelApiError, SpeidelPaymentRequiredError
from .request_policy import PollingError
from .const import BRIDGE_MAX_AGE, BRIDGE_STATUS_URL, DEFAULT_SCAN_INTERVAL, DOMAIN, LOCAL_SCAN_INTERVAL
from .cloud_timeseries import from_timeseries
from .device_protocol import brew_name_from_step, from_bridge, next_hop_addition, recipes_from_bridge
from .rtc_monitor import RTCMonitor

_LOGGER = logging.getLogger(__name__)

# Failed Bridge requests in a row before a device known to the Bridge is no longer
# treated as switched off (about 90 s at the default interval)
BRIDGE_FAILURES_BEFORE_FORGET = 3

# Invalid values that indicate "no real data"
INVALID_TEMPS = {-1000, -999, -1, None}


class SpeidelBraumeisterDataCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator to manage data updates for Speidel Braumeister."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: Optional[SpeidelBraumeisterAPI],
        machine_uuid: str,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
        *, local_only: bool = False,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name="Speidel Braumeister",
            update_interval=timedelta(seconds=LOCAL_SCAN_INTERVAL if local_only else scan_interval),
        )
        self.local_only = local_only
        self._api = api
        self._machine_uuid = machine_uuid
        self.web_auth: Optional[Any] = None
        
        # Track last online time
        self._last_online: Optional[datetime] = None
        # Store last known good data for device info
        self._last_device_info: dict[str, Any] = {}
        # Last known recipe slots on the device, shown also while it is off
        self._recipes: list[dict[str, Any]] = []
        self._rtc_monitor = RTCMonitor()
        # Last logged device connection ("online"/"offline"), to log each change once
        self._logged_connection: Optional[str] = None
        # Bridge time of the previous successful poll, to catch alarms confirmed in between
        self._bridge_seen: Optional[float] = None
        # The Bridge has received messages from this device before (it sends via the Bridge)
        self._bridge_knows_device = False
        # Failed Bridge requests in a row; a single timeout does not clear the flag above
        self._bridge_failures = 0
        # Cloud API v1.0 timeseries: last raw answer (for diagnostics) and retry backoff
        self.cloud_series: Optional[dict[str, Any]] = None
        self._cloud_retry_at = 0.0

    def _is_valid_temp(self, temp: Any) -> bool:
        """Check if temperature value is valid."""
        if temp is None:
            return False
        try:
            temp_float = float(temp)
            return temp_float not in INVALID_TEMPS and -50 < temp_float < 200
        except (TypeError, ValueError):
            return False

    def _is_valid_pump_heating(self, value: Any) -> bool:
        """Check if pump/heating value is valid (clear on/off state)."""
        if value is None:
            return False
        value_str = str(value).lower().strip()
        return value_str in ("ein", "on", "true", "1", "aus", "off", "false", "0")

    def _get_offline_result(self) -> dict[str, Any]:
        """Return a default result for offline devices, preserving last online info."""
        self._rtc_monitor.reset()
        return {
            "rtc_offset": None,
            "rtc_warning": None,
            "connection_status": "offline",
            "temperature": None,
            "target_temperature": None,
            "pump": "unknown",
            "heating": "unknown",
            "process_status": "idle",
            "brew_name": None,
            "remaining_time": None,
            "elapsed_time": None,
            "payment_required": False,
            "device_type": self._last_device_info.get("device_type"),
            "device_name": self._last_device_info.get("device_name"),
            "device_mode": self._last_device_info.get("device_mode"),
            "device_recipe_details": self._recipes,
            "last_online": self._last_online,
        }

    def _update_last_online(self, data: dict[str, Any]) -> None:
        """Update last online timestamp and device info when device is online."""
        self._last_online = datetime.now(timezone.utc).replace(microsecond=0)
        
        if data.get("device_type"):
            self._last_device_info["device_type"] = data.get("device_type")
        if data.get("device_name"):
            self._last_device_info["device_name"] = data.get("device_name")
        if data.get("device_mode"):
            self._last_device_info["device_mode"] = data.get("device_mode")

    def _remember_recipes(self, recipes: Optional[list[dict[str, Any]]]) -> None:
        """Keep the latest non-empty recipe list."""
        if recipes:
            self._recipes = recipes

    def _clean_data(self, data: dict[str, Any]) -> dict[str, Any]:
        """Clean and validate data, removing invalid/stale values."""
        cleaned = data.copy()
        if data.get("time_display") and data.get("device_timestamp"):
            cleaned.update(self._rtc_monitor.observe(
                data, dt_util.now(), time.monotonic()
            ))
        else:
            self._rtc_monitor.reset()
            cleaned.update(rtc_offset=None, rtc_warning=None)
        cleaned["device_recipe_details"] = self._recipes
        
        # Clean temperature values
        temp_valid = self._is_valid_temp(data.get("temperature"))
        target_valid = self._is_valid_temp(data.get("target_temperature"))
        
        if not temp_valid:
            cleaned["temperature"] = None
        if not target_valid:
            cleaned["target_temperature"] = None
        
        # Clean pump/heating - only keep clear on/off states
        pump_val = data.get("pump")
        if not self._is_valid_pump_heating(pump_val):
            cleaned["pump"] = "unknown"
        else:
            pump_str = str(pump_val).lower().strip()
            cleaned["pump"] = "on" if pump_str in ("ein", "on", "true", "1") else "off"
        
        heating_val = data.get("heating")
        if not self._is_valid_pump_heating(heating_val):
            cleaned["heating"] = "unknown"
        else:
            heating_str = str(heating_val).lower().strip()
            cleaned["heating"] = "on" if heating_str in ("ein", "on", "true", "1") else "off"
        
        # Check for idle indicators
        current_phase = str(data.get("current_phase", "")).lower().strip()
        device_mode = str(data.get("device_mode", "")).lower().strip()
        process_status = str(data.get("process_status", "")).lower().strip()
        brew_name = data.get("brew_name")
        remaining_time = data.get("remaining_time")
        
        # Phases that indicate NOT brewing (German and English)
        idle_phases = [
            "hauptmenü", "hauptmenu", "main menu", "menu",
            "idle", "wartet", "waiting", "ready", "bereit"
        ]
        
        # Modes that indicate NOT brewing
        idle_modes = [
            "waiting", "wartet", "idle", "ready", "bereit"
        ]
        
        is_idle_phase = current_phase in idle_phases
        is_idle_mode = device_mode in idle_modes
        if process_status == "waiting" and data.get("state_code") is not None:
            # Recipe selected but not started: keep the selected recipe, no times
            cleaned["remaining_time"] = None
            if not target_valid:
                cleaned["target_temperature"] = None
            return cleaned
        if data.get("state_code") is not None:
            # The device's own state code is authoritative. The web interface's
            # device_mode stays "wartet" even while a program is running.
            is_idle = process_status not in ("running", "finished")
        else:
            is_idle = is_idle_phase or is_idle_mode
        
        # If phase/mode indicates idle, clear ONLY brew-specific data
        # Keep pump/heating states as they can be controlled manually
        if is_idle:
            cleaned["process_status"] = "idle"
            cleaned["brew_name"] = None
            cleaned["remaining_time"] = None
            if not target_valid:
                cleaned["target_temperature"] = None
            _LOGGER.debug("Device in idle state (phase=%s, mode=%s), cleared brew data but kept pump/heating", current_phase, device_mode)
            return cleaned
        
        # Brewing indicators: valid target temp, brew name, or remaining time
        has_brewing_indicators = (
            target_valid or 
            (brew_name and str(brew_name).strip()) or
            (remaining_time is not None and remaining_time > 0)
        )
        
        # If process_status is "running" but no brewing indicators, set to idle
        if process_status == "running" and not has_brewing_indicators:
            cleaned["process_status"] = "idle"
            cleaned["brew_name"] = None
            cleaned["remaining_time"] = None
            _LOGGER.debug("Process was 'running' but no brewing indicators found, set to idle")
        elif process_status not in ("running", "paused", "finished", "aborted", "idle"):
            cleaned["process_status"] = "idle"

        slot = cleaned.get("recipe_slot")
        recipe = next((r for r in self._recipes if r.get("slot") == slot), None) if slot is not None else None
        cleaned["next_hop_addition"] = next_hop_addition(
            recipe, cleaned.get("state_code"), cleaned.get("remaining_seconds")
        )

        return cleaned

    async def _fetch_bridge(self) -> Optional[dict[str, Any]]:
        """Latest status from the Braumeister Bridge app, or None if unavailable."""
        device_id = self._machine_uuid.split(".")[0]
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                BRIDGE_STATUS_URL, params={"device": device_id}, timeout=ClientTimeout(total=2)
            ) as response:
                if response.status != 200:
                    return None
                status = await response.json()
        except (ClientError, asyncio.TimeoutError, ValueError) as err:
            _LOGGER.debug("Braumeister Bridge not reachable: %s", str(err) or type(err).__name__)
            self._bridge_failures += 1
            if self._bridge_failures >= BRIDGE_FAILURES_BEFORE_FORGET:
                self._bridge_knows_device = False
            return None
        self._bridge_failures = 0
        # The device sends through the Bridge if the Bridge has its status or its recipe
        # list; after a Bridge restart only the recipe list is restored (from disk)
        self._bridge_knows_device = any(
            device.get("device_id", "").lower() == device_id.lower()
            and (device.get("bm_stat") or device.get("rz"))
            for device in status.get("devices", [])
        )
        self._remember_recipes(recipes_from_bridge(status, device_id))
        data = from_bridge(status, device_id, (10 if self.local_only else BRIDGE_MAX_AGE), self._bridge_seen)
        self._bridge_seen = status.get("now") if data is not None else None
        if data is None:
            _LOGGER.debug("Braumeister Bridge reachable, but no fresh data for %s", device_id)
        return data

    def _account_brew_name(self, device_name: Optional[str]) -> Optional[str]:
        """The account recipe name for the device's short recipe name, if it is known.

        The Bridge only knows the device name ("Muenchner Dunk"); the account name
        ("Münchner Dunkel") otherwise appears only while MySpeidel's step text is
        available. Uses the account recipes loaded at login, also during a cloud pause.
        """
        lookup = getattr(self.web_auth, "account_name_for", None) if self.web_auth else None
        name = lookup(device_name) if callable(lookup) and device_name else None
        return name if isinstance(name, str) and name else device_name

    async def _add_web_texts(self, result: dict[str, Any]) -> None:
        """Add optional web metadata without overwriting the local step text.

        Optional: if the cloud is unreachable, the local values are kept as they are.
        """
        if not self.web_auth:
            return
        try:
            info = await self.web_auth.get_device_info(self._machine_uuid)
        except Exception as err:  # cloud down: local data is enough
            _LOGGER.debug("No web device info for bridge data: %s", err)
            return
        if not info:
            return
        for key, source in (("device_type", "device_type"), ("device_name", "device_name"),
                            ("device_mode", "device_mode"),
                            ("current_stage", "current_stage"), ("screen_function", "screen_function")):
            if info.get(source) is not None:
                result[key] = info[source]
        if result.get("progress") is None and info.get("progress") is not None:
            result["progress"] = info["progress"]
        if result.get("process_status") in ("running", "finished"):
            step_name = brew_name_from_step(info.get("screen_title"))
            if step_name:
                result["brew_name"] = step_name

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data and log once when the Braumeister goes offline or comes back."""
        data = await self._fetch_data()
        status = data.get("connection_status")
        if status in ("online", "offline") and status != self._logged_connection:
            if status == "offline" and self._logged_connection is not None:
                _LOGGER.info("Braumeister is not sending data (switched off or no WiFi)")
            elif status == "online" and self._logged_connection == "offline":
                _LOGGER.info("Braumeister is sending data again")
            self._logged_connection = status
        return data

    async def _fetch_data(self) -> dict[str, Any]:
        """Fetch data from the sources in priority order."""
        _LOGGER.debug("Starting data update for machine %s", self._machine_uuid)
        
        result: dict[str, Any] = {"payment_required": False, "last_online": self._last_online}
        
        # PRIORITY 1: local Braumeister Bridge app (if installed and receiving)
        bridge_data = await self._fetch_bridge()
        # A device known to the Bridge that sends nothing is switched off. MySpeidel
        # then answers with server errors; they are expected and not worth a warning.
        policy = getattr(self._api, "request_policy", None)
        if policy is not None:
            policy.quiet = self._bridge_knows_device and not bridge_data
        if bridge_data:
            _LOGGER.debug("Got data via Braumeister Bridge")
            result.update(bridge_data)
            result["connection_status"] = "online"
            result["data_source"] = "bridge"
            result["brew_name"] = self._account_brew_name(result.get("brew_name"))
            if not self.local_only:
                await self._add_web_texts(result)
            _LOGGER.debug(
                "Bridge data: state=%s temp=%s target=%s pump=%s heating=%s alarm=%s progress=%s brew=%s step=%s recipes=%s",
                result.get("state_code"), result.get("temperature"), result.get("target_temperature"),
                result.get("pump"), result.get("heating"), result.get("alarm"), result.get("progress"),
                result.get("brew_name"), result.get("current_step"), len(self._recipes),
            )
            self._update_last_online(result)
            result["last_online"] = self._last_online
            return self._clean_data(result)

        if self.local_only:
            offline = self._get_offline_result()
            offline["data_source"] = "bridge"
            return offline

        # PRIORITY 2: XHR Polling
        if self.web_auth:
            try:
                xhr_data = await self.web_auth.get_device_status(self._machine_uuid)
                
                if xhr_data and xhr_data.get('temperature') is not None:
                    _LOGGER.debug("Got data via XHR polling")
                    
                    result['temperature'] = xhr_data.get('temperature')
                    result['target_temperature'] = xhr_data.get('target_temperature')
                    result['remaining_time'] = xhr_data.get('remaining_time')
                    result['remaining_seconds'] = xhr_data.get('remaining_seconds')
                    result['elapsed_time'] = xhr_data.get('elapsed_time')
                    result['start_delay_seconds'] = xhr_data.get('start_delay_seconds')
                    result['heating'] = xhr_data.get('heating', 'unknown')
                    result['heater_enabled'] = xhr_data.get('heater_enabled')
                    result['pump'] = xhr_data.get('pump', 'unknown')
                    result['process_status'] = xhr_data.get('process_status', 'unknown')
                    result['state_code'] = xhr_data.get('state_code')
                    result['data_source'] = 'xhr'
                    result['device_timestamp'] = xhr_data.get('device_timestamp')
                    result['time_display'] = xhr_data.get('time_display')
                    self._remember_recipes(xhr_data.get('device_recipe_details'))
                    result['alarm'] = xhr_data.get('alarm')
                    result['connection_status'] = 'online'
                    result['brew_name'] = xhr_data.get('brew_name')
                    result['recipe_slot'] = xhr_data.get('recipe_slot')
                    result['recipe_matched'] = xhr_data.get('recipe_matched', False)
                    result['recipe_account_id'] = xhr_data.get('recipe_account_id')
                    result['recipe_date'] = xhr_data.get('recipe_date')
                    result['device_type'] = xhr_data.get('device_type')
                    result['device_name'] = xhr_data.get('device_name')
                    result['device_mode'] = xhr_data.get('device_mode')
                    result['current_step'] = xhr_data.get('current_step')
                    result['current_phase'] = xhr_data.get('current_phase')
                    result['progress'] = xhr_data.get('progress')
                    
                    self._update_last_online(result)
                    result["last_online"] = self._last_online
                    
                    return self._clean_data(result)
                    
                # XHR returned data but no temperature = device offline
                _LOGGER.debug("XHR returned data but device appears offline")
                result = self._get_offline_result()
                return result
                    
            except PollingError as err:
                return self._cloud_unavailable(err)
            except Exception as err:
                _LOGGER.debug("XHR polling error: %s", err)

        # PRIORITY 2: Cloud API v1.0 timeseries (devices not using api2.myspeidel.com)
        try:
            cloud_data = await self._fetch_cloud_timeseries()
        except PollingError as err:
            return self._cloud_unavailable(err)
        if cloud_data:
            result.update(cloud_data)
            if cloud_data.get("connection_status") == "online":
                self._update_last_online(result)
            result["last_online"] = self._last_online
            return self._clean_data(result)

        # PRIORITY 3: legacy cloud/web status endpoints
        try:
            api_data = await self._api.get_latest_data(self._machine_uuid)
            
            if self._api.payment_required:
                result["payment_required"] = True
            
            # Debug: log what we received
            _LOGGER.debug("API returned data of type: %s", type(api_data).__name__)
            
            # Convert Pydantic model to dict
            # Use model_dump() for Pydantic v2
            try:
                if hasattr(api_data, 'model_dump'):
                    _LOGGER.debug("Using model_dump() for conversion")
                    api_dict = api_data.model_dump()
                elif hasattr(api_data, 'dict'):
                    # Pydantic v1 fallback
                    _LOGGER.debug("Using dict() for Pydantic v1")
                    api_dict = api_data.dict()
                elif isinstance(api_data, dict):
                    _LOGGER.debug("API data is already a dict")
                    api_dict = api_data
                else:
                    # Last resort: try to convert to dict manually
                    _LOGGER.debug("Using vars() for manual conversion")
                    api_dict = {k: v for k, v in vars(api_data).items() if not k.startswith('_')}
            except Exception as conv_err:
                _LOGGER.error("Failed to convert api_data to dict: %s", conv_err)
                raise
            
            # Check if we got valid data
            if api_dict.get('temperature') is not None or api_dict.get('connection_status') == 'online':
                result = {**api_dict, "payment_required": result["payment_required"]}
                self._update_last_online(result)
                result["last_online"] = self._last_online
                return self._clean_data(result)
            
            # No valid data - device is offline
            result = self._get_offline_result()
            if api_dict.get("device_type"):
                result["device_type"] = api_dict.get("device_type")
            return result

        except PollingError as err:
            return self._cloud_unavailable(err)
        except SpeidelPaymentRequiredError:
            _LOGGER.debug("Payment required - device may be offline")
            return self._get_offline_result()
            
        except SpeidelAuthError as err:
            # Starts Home Assistant's reauthentication flow
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed", translation_placeholders={"error": str(err)}
            ) from err
            
        except SpeidelApiError as err:
            _LOGGER.debug("API error (device may be offline): %s", err)
            return self._get_offline_result()
            
        except Exception as err:
            _LOGGER.debug("Unexpected error (device may be offline): %s", err)
            return self._get_offline_result()

    def _cloud_unavailable(self, err: PollingError) -> dict[str, Any]:
        """MySpeidel failed or asked for a pause.

        If the device sends through the Bridge and the Bridge has no fresh message,
        the device is off: report it offline instead of failing setup or the update.
        Otherwise the state is unknown and the update fails.
        """
        if self._bridge_knows_device:
            _LOGGER.debug("MySpeidel unavailable (%s); Bridge has no fresh data, device is offline", err)
            offline = self._get_offline_result()
            offline["data_source"] = "bridge"
            return offline
        raise UpdateFailed(
            translation_domain=DOMAIN, translation_key="cloud_paused", translation_placeholders={"error": str(err)}
        ) from err

    async def _fetch_cloud_timeseries(self) -> Optional[dict[str, Any]]:
        """Status from the Cloud API v1.0 timeseries, or None.

        Only reached when neither the Bridge nor the web interface has data. Without
        usable timeseries (older devices, no subscription) it is retried rarely.
        """
        if time.monotonic() < self._cloud_retry_at:
            return None
        try:
            series = await self._api.get_timeseries(self._machine_uuid)
        except PollingError:
            raise
        except SpeidelPaymentRequiredError:
            self.cloud_series = {"status": {"process": 402}}
            self._cloud_retry_at = time.monotonic() + 3600
            return None
        except Exception as err:  # noqa: BLE001 - fall back to the other sources
            _LOGGER.debug("Cloud timeseries error: %s", err)
            self._cloud_retry_at = time.monotonic() + 600
            return None
        self.cloud_series = series
        data = from_timeseries(series)
        if not data:
            self._cloud_retry_at = time.monotonic() + 600
            return None
        _LOGGER.debug("Cloud timeseries data: %s", data)
        return data

    @property
    def machine_uuid(self) -> str:
        """Return the machine UUID."""
        return self._machine_uuid

    @property
    def api(self) -> Optional[SpeidelBraumeisterAPI]:
        """Return the API client."""
        return self._api
