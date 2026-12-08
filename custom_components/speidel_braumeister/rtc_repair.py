"""Repair issue for a Braumeister clock that is off (quality scale Gold: repair-issues)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN


def rtc_issue_id(entry: ConfigEntry) -> str:
    """One issue per Braumeister entry."""
    return f"rtc_offset_{entry.entry_id}"


@callback
def async_update_rtc_issue(hass: HomeAssistant, entry: ConfigEntry, data: dict[str, Any] | None) -> None:
    """Raise the issue on a sustained RTC warning and clear it once the clock is right.

    An unknown state (device off, stale or missing samples) keeps the current issue:
    the clock is only known to be right after a fresh, normal sample.
    """
    warning = (data or {}).get("rtc_warning")
    if warning is True:
        ir.async_create_issue(
            hass, DOMAIN, rtc_issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="rtc_offset",
            translation_placeholders={"name": entry.title, "offset": str(abs(data.get("rtc_offset") or 0))},
            learn_more_url="https://github.com/omphteliba/ha-speidel-braumeister#sensors",
        )
    elif warning is False:
        ir.async_delete_issue(hass, DOMAIN, rtc_issue_id(entry))


@callback
def async_remove_rtc_issue(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the issue when the entry is unloaded or removed."""
    ir.async_delete_issue(hass, DOMAIN, rtc_issue_id(entry))
