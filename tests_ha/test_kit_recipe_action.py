from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speidel_braumeister import kit_coordinator
from custom_components.speidel_braumeister.const import DOMAIN
from custom_components.speidel_braumeister.kit_client import KitBusyError


async def test_single_recipe_action_targets_the_selected_local_kit(hass):
    kit = AsyncMock()
    kit.frame.return_value = (None, None)
    kit.add_recipe.return_value = {"result": "confirmed", "name": "Wheat ale"}
    entry = MockConfigEntry(domain=DOMAIN, title="Local kit", data={
        "transport": "upgrade_kit", "machine_uuid": "test-kit", "address": "https://kit.local",
        "certificate_sha256": "11" * 32, "password": "test",
    })
    entry.add_to_hass(hass)
    classic = MockConfigEntry(domain=DOMAIN, data={"machine_uuid": "classic"})
    classic.add_to_hass(hass)
    with patch.object(kit_coordinator, "KitClient", return_value=kit):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        async def submit(entry_id):
            return await hass.services.async_call(
                DOMAIN, "add_kit_recipe", {"config_entry_id": entry_id, "recipe": {"name": "Wheat ale"}},
                blocking=True, return_response=True,
            )

        for invalid in ("unknown", classic.entry_id):
            with pytest.raises(ServiceValidationError):
                await submit(invalid)
        kit.add_recipe.assert_not_awaited()
        assert (await submit(entry.entry_id))["result"] == "confirmed"
        kit.add_recipe.assert_awaited_once_with({"name": "Wheat ale"})
        kit.add_recipe.side_effect = KitBusyError("Another session is active")
        busy = await submit(entry.entry_id)
        assert (busy["result"], busy["reason"]) == ("rejected", "session_busy")
        assert await hass.config_entries.async_unload(entry.entry_id)
