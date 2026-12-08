"""Repair issue for a Braumeister clock that is off (quality scale Gold: repair-issues)."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speidel_braumeister.const import DOMAIN
from custom_components.speidel_braumeister.rtc_repair import (
    async_remove_rtc_issue,
    async_update_rtc_issue,
    rtc_issue_id,
)


async def test_rtc_issue_raised_kept_while_unknown_and_cleared(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Braumeister 20L", data={})
    entry.add_to_hass(hass)
    registry = ir.async_get(hass)
    issue_id = rtc_issue_id(entry)

    async_update_rtc_issue(hass, entry, {"rtc_warning": None, "rtc_offset": None})
    assert registry.async_get_issue(DOMAIN, issue_id) is None

    async_update_rtc_issue(hass, entry, {"rtc_warning": True, "rtc_offset": -12})
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_key == "rtc_offset"
    assert issue.translation_placeholders == {"name": "Braumeister 20L", "offset": "12"}
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable

    # Device off or samples stale: the clock is not known to be right yet
    async_update_rtc_issue(hass, entry, {"rtc_warning": None, "rtc_offset": None})
    async_update_rtc_issue(hass, entry, None)
    assert registry.async_get_issue(DOMAIN, issue_id) is not None

    async_update_rtc_issue(hass, entry, {"rtc_warning": False, "rtc_offset": 1})
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_rtc_issue_removed_with_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Braumeister", data={})
    entry.add_to_hass(hass)
    async_update_rtc_issue(hass, entry, {"rtc_warning": True, "rtc_offset": 30})
    async_remove_rtc_issue(hass, entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, rtc_issue_id(entry)) is None


async def test_rtc_issue_follows_coordinator_and_unload(hass: HomeAssistant) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    package = "custom_components.speidel_braumeister"
    entry = MockConfigEntry(domain=DOMAIN, title="Braumeister", data={
        "username": "brewer@example.invalid", "password": "test-password",
        "machine_uuid": "1234567890ABCDEF.123", "scan_interval": 30,
    })
    entry.add_to_hass(hass)
    api = MagicMock(authenticate=AsyncMock(), close=AsyncMock(), subscription_id=None, probe_timeseries=AsyncMock())
    web = MagicMock(login=AsyncMock(return_value=True), close=AsyncMock(), machines=[])
    data = {"temperature": 20.5, "rtc_warning": True, "rtc_offset": 9}
    with (patch(f"{package}.SpeidelBraumeisterAPI", return_value=api),
          patch(f"{package}.SpeidelWebAuth", return_value=web),
          patch(f"{package}.coordinator.SpeidelBraumeisterDataCoordinator._async_update_data",
                AsyncMock(return_value=data))):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        registry = ir.async_get(hass)
        assert registry.async_get_issue(DOMAIN, rtc_issue_id(entry)) is not None

        entry.runtime_data.async_set_updated_data({**data, "rtc_warning": False, "rtc_offset": 0})
        assert registry.async_get_issue(DOMAIN, rtc_issue_id(entry)) is None

        entry.runtime_data.async_set_updated_data(data)
        assert registry.async_get_issue(DOMAIN, rtc_issue_id(entry)) is not None
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, rtc_issue_id(entry)) is None
