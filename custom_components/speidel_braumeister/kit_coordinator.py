"""Home Assistant polling for the touchscreen controller."""
from datetime import timedelta
import logging

from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .kit_client import KitAuthError, KitBusyError, KitCertificateError, KitClient, KitError
from .kit_display import read_temperature
from .kit_remote import KitDisplay


class KitCoordinator(DataUpdateCoordinator):
    api = None
    local_only = True

    def __init__(self, hass, entry, client):
        super().__init__(hass, logging.getLogger(__name__), name=entry.title, config_entry=entry,
                         update_interval=timedelta(seconds=entry.options.get("scan_interval", 10)))
        self.client = client
        self.display = KitDisplay(hass, client)
        self.machine_uuid = entry.data["machine_uuid"]
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, self.machine_uuid)},
            name=entry.title,
            manufacturer="Speidel",
            model="Braumeister with touchscreen controller V2 (also sold as an upgrade set)",
            configuration_url=entry.data["address"],
        )
        self._etag = None
        self._temperature = None
        self.frame_updated_at = None

    async def _async_update_data(self):
        try:
            frame, tag = await self.client.frame(self._etag)
            if frame is not None:
                temperature = await self.hass.async_add_executor_job(read_temperature, frame)
                self._temperature, self._etag = temperature, tag
                self.frame_updated_at = dt_util.utcnow()
        except (KitAuthError, KitCertificateError) as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="kit_auth_failed", translation_placeholders={"error": str(err)}
            ) from err
        except KitBusyError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="kit_error", translation_placeholders={"error": str(err)}, retry_after=60
            ) from err
        except (KitError, OSError, ValueError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="kit_error", translation_placeholders={"error": str(err)}
            ) from err
        return {"temperature": self._temperature, "data_source": "local_display"}


async def setup_kit(hass, entry):
    client = KitClient(entry.data["address"], entry.data["certificate_sha256"], entry.data["password"])
    coordinator = KitCoordinator(hass, entry, client)
    try:
        await client.status()
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, ["sensor", "image"])
    except (KitAuthError, KitCertificateError) as err:
        await client.close()
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="kit_auth_failed", translation_placeholders={"error": str(err)}
        ) from err
    except KitError as err:
        await client.close()
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="kit_error", translation_placeholders={"error": str(err)}
        ) from err
    except BaseException:
        await client.close()
        raise
