"""Error paths of the config, reconfigure and options flows (quality scale: config-flow-test-coverage)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speidel_braumeister import config_flow
from custom_components.speidel_braumeister.api import SpeidelApiError, SpeidelAuthError, SpeidelConnectionError

DOMAIN = "speidel_braumeister"
PKG = "custom_components." + DOMAIN
ORIGIN = "https://kit.local:8443"
PIN = "00" * 32
KIT_DATA = {
    "transport": "upgrade_kit", "address": ORIGIN, "certificate_sha256": PIN,
    "machine_uuid": f"kit:{ORIGIN}", "local_only": True, "password": "test",
}


async def test_validate_auth_closes_the_client(hass):
    api = MagicMock(authenticate=AsyncMock(), close=AsyncMock(), user_id="7")
    with patch.object(config_flow, "SpeidelBraumeisterAPI", return_value=api) as make:
        assert await config_flow.validate_auth(hass, "brewer@example.invalid", "pw") == {
            "success": True, "user_id": "7"}
    make.assert_called_once_with("brewer@example.invalid", "pw")
    api.close.assert_awaited_once()
    api.authenticate.side_effect = SpeidelAuthError("rejected")
    with patch.object(config_flow, "SpeidelBraumeisterAPI", return_value=api), pytest.raises(SpeidelAuthError):
        await config_flow.validate_auth(hass, "brewer@example.invalid", "pw")
    assert api.close.await_count == 2


async def kit_login_form(hass, fingerprint):
    flow = hass.config_entries.flow
    step = await flow.async_init(DOMAIN, context={"source": "user"})
    step = await flow.async_configure(step["flow_id"], {"upgrade_kit": True})
    with patch.object(config_flow, "certificate_fingerprint", fingerprint):
        return await flow.async_configure(step["flow_id"], {"address": ORIGIN, "name": "Testkit"})


async def test_kit_address_unreachable_or_invalid(hass):
    step = await kit_login_form(hass, AsyncMock(side_effect=OSError("refused")))
    assert step["step_id"] == "kit_address" and step["errors"] == {"base": "kit_connect"}
    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(return_value=PIN)):
        step = await hass.config_entries.flow.async_configure(
            step["flow_id"], {"address": "ftp://kit.local", "name": "Testkit"})
    assert step["step_id"] == "kit_address" and step["errors"] == {"base": "kit_connect"}


@pytest.mark.parametrize(("error", "key"), [
    (config_flow.KitAuthError("wrong password"), "kit_auth"),
    (config_flow.KitError("no answer"), "kit_connect"),
])
async def test_kit_login_errors(hass, error, key):
    step = await kit_login_form(hass, AsyncMock(return_value=PIN))
    assert step["step_id"] == "kit_login"
    client = AsyncMock()
    client.status.side_effect = error
    with patch.object(config_flow, "KitClient", return_value=client):
        step = await hass.config_entries.flow.async_configure(step["flow_id"], {"password": "test"})
    assert step["step_id"] == "kit_login" and step["errors"] == {"base": key}
    client.close.assert_awaited_once()


async def test_kit_certificate_unreachable_or_unchanged(hass):
    step = await kit_login_form(hass, AsyncMock(return_value=PIN))
    client = AsyncMock()
    client.status.side_effect = config_flow.KitCertificateError("changed")
    flow = hass.config_entries.flow
    # The controller cannot be reached for the new certificate
    with patch.object(config_flow, "KitClient", return_value=client), \
         patch.object(config_flow, "certificate_fingerprint", AsyncMock(side_effect=OSError("gone"))):
        step = await flow.async_configure(step["flow_id"], {"password": "test"})
    assert step["step_id"] == "kit_certificate"
    assert step["errors"] == {"base": "kit_connect"}
    assert step["description_placeholders"]["candidate"] == "—"
    # Submitting without a candidate shows the check again; the certificate is the old one after all
    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(return_value=PIN)):
        step = await flow.async_configure(step["flow_id"], {})
    assert step["step_id"] == "kit_login"


@pytest.mark.parametrize(("error", "key"), [
    (SpeidelApiError("server"), "cannot_connect"),
    (SpeidelConnectionError("network"), "cannot_connect"),
    (RuntimeError("bug"), "unknown"),
])
async def test_reconfigure_login_errors(hass, error, key):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="1234567890abcdef", data={
        "username": "brewer@example.invalid", "password": "pw", "machine_uuid": "1234567890ABCDEF.123"})
    entry.add_to_hass(hass)
    step = await entry.start_reconfigure_flow(hass)
    with patch.object(config_flow, "validate_auth", AsyncMock(side_effect=error)):
        step = await hass.config_entries.flow.async_configure(
            step["flow_id"], {"username": "brewer@example.invalid", "password": "new"})
    assert step["step_id"] == "reconfigure" and step["errors"] == {"base": key}
    assert entry.data["password"] == "pw"


async def test_reconfigure_kit_unreachable(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=f"kit:{ORIGIN}", data=KIT_DATA)
    entry.add_to_hass(hass)
    step = await entry.start_reconfigure_flow(hass)
    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(side_effect=TimeoutError())):
        step = await hass.config_entries.flow.async_configure(step["flow_id"], {"address": "https://192.0.2.7:8443"})
    assert step["step_id"] == "reconfigure_kit" and step["errors"] == {"base": "kit_connect"}
    assert entry.data["address"] == ORIGIN


async def test_kit_options_store_scan_interval(hass):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=f"kit:{ORIGIN}", data=KIT_DATA)
    entry.add_to_hass(hass)
    with patch(f"{PKG}.async_setup_entry", return_value=True):
        step = await hass.config_entries.options.async_init(entry.entry_id)
        assert step["step_id"] == "kit_options"
        step = await hass.config_entries.options.async_configure(step["flow_id"], {"scan_interval": 5})
    assert step["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"scan_interval": 5}
