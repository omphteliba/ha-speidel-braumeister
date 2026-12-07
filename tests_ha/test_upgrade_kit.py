from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.speidel_braumeister import config_flow, kit_coordinator

DOMAIN = "speidel_braumeister"
PKG = "custom_components." + DOMAIN


async def test_local_kit_flow_entity_and_service_guards(hass):
    client = AsyncMock()
    client.status.return_value = {"width": 800, "height": 480, "control": True}
    frame = Image.new("L", (800, 480))
    with Image.open(Path(__file__).parents[1] / "tests/fixtures/kit_temperature_21_4.png") as cell:
        frame.paste(cell, (563, 9))
    buffer = BytesIO()
    frame.save(buffer, format="PNG")
    client.frame.return_value = (buffer.getvalue(), "frame-1")
    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(return_value="00"*32)), \
         patch.object(config_flow, "KitClient", return_value=client), \
         patch.object(kit_coordinator, "KitClient", return_value=client):
        flow = hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source":"user"})
        step = await flow.async_configure(step["flow_id"], {"upgrade_kit":True})
        assert step["step_id"] == "kit_address"
        step = await flow.async_configure(step["flow_id"], {"address":"https://kit.local:8443", "name":"Testkit"})
        assert step["step_id"] == "kit_login"
        client.status.side_effect = config_flow.KitBusyError("Another session is active")
        busy = await flow.async_configure(step["flow_id"], {"password":"test"})
        assert busy["step_id"] == "kit_login" and busy["errors"] == {"base":"kit_busy"}
        client.status.side_effect = None
        step = await flow.async_configure(step["flow_id"], {"password":"test"})
        await hass.async_block_till_done()
        entry = step["result"]
        device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "kit:https://kit.local:8443")})
        assert device is not None
        assert device.name == "Testkit"
        assert device.model == "Braumeister with touchscreen controller V2 (also sold as an upgrade set)"
        rows = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        assert {row.domain for row in rows} == {"sensor", "image"}
        temperature = next(row for row in rows if row.domain == "sensor")
        assert hass.states.get(temperature.entity_id).state == "21.4"
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(DOMAIN, "start_recipe_upload",
                {"config_entry_id":entry.entry_id, "recipes":[]}, blocking=True, return_response=True)
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_abandoned_password_form_does_not_reserve_or_duplicate_kit(hass):
    client = AsyncMock()
    client.frame.return_value = (b"example", "frame-1")
    flow = hass.config_entries.flow
    address = {"address": "https://kit.local:8443", "name": "Testkit"}

    async def open_password_form():
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        flow_id = step["flow_id"]
        await flow.async_configure(flow_id, {"upgrade_kit": True})
        return await flow.async_configure(flow_id, address)

    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(return_value="00" * 32)), \
         patch.object(config_flow, "KitClient", return_value=client), \
         patch.object(kit_coordinator, "KitClient", return_value=client), \
         patch.object(kit_coordinator, "read_temperature", return_value=21.5):
        abandoned = await open_password_form()
        resumed = await open_password_form()
        assert abandoned["step_id"] == resumed["step_id"] == "kit_login"
        created = await flow.async_configure(resumed["flow_id"], {"password": "test"})
        await hass.async_block_till_done()
        assert created["type"] == "create_entry"
        late = await flow.async_configure(abandoned["flow_id"], {"password": "test"})
        assert late["type"] == "abort" and late["reason"] == "already_configured"
        assert (await open_password_form())["reason"] == "already_configured"
        assert len(hass.config_entries.async_entries(DOMAIN)) == 1
        assert await hass.config_entries.async_unload(created["result"].entry_id)


async def test_certificate_rotation_repairs_existing_entry_without_replaying_password(hass):
    origin = "https://kit.local:8443"
    original, first, final = (s * 32 for s in ("11", "22", "33"))
    entry = MockConfigEntry(domain=DOMAIN, unique_id=f"kit:{origin}", data={
        "transport": "upgrade_kit", "address": origin, "machine_uuid": f"kit:{origin}",
        "certificate_sha256": original, "password": "old", "local_only": True,
    })
    entry.add_to_hass(hass)
    polling = AsyncMock()
    polling.status.side_effect = config_flow.KitCertificateError("changed")
    polling.frame.return_value = (b"example", "frame-1")
    sign_in = AsyncMock()
    with patch.object(kit_coordinator, "KitClient", return_value=polling), \
         patch.object(kit_coordinator, "read_temperature", return_value=21.5), \
         patch.object(config_flow, "certificate_fingerprint", AsyncMock(side_effect=[first, final])), \
         patch.object(config_flow, "KitClient", return_value=sign_in) as new_client:
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        flow, = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        assert flow["context"]["source"] == SOURCE_REAUTH
        assert flow["step_id"] == "kit_certificate"
        advance = hass.config_entries.flow.async_configure
        fid = flow["flow_id"]
        form = await advance(fid, {})
        assert form["step_id"] == "kit_login"
        assert form["description_placeholders"]["fingerprint"] == first
        new_client.assert_not_called()
        sign_in.status.side_effect = config_flow.KitCertificateError("changed again")
        form = await advance(fid, {"password": "entered"})
        assert form["step_id"] == "kit_certificate"
        assert form["description_placeholders"]["candidate"] == final
        assert entry.data["certificate_sha256"] == original
        new_client.assert_called_once_with(origin, first, "entered")
        await advance(fid, {})
        assert new_client.call_count == 1
        sign_in.status.side_effect = polling.status.side_effect = None
        result = await advance(fid, {"password": "reentered"})
        assert result["reason"] == "reauth_successful"
        await hass.async_block_till_done()
        assert hass.config_entries.async_entries(DOMAIN) == [entry]
        assert entry.data["certificate_sha256"] == final
        new_client.assert_called_with(origin, final, "reentered")
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reconfigure_moves_controller_to_new_address_and_keeps_ids(hass):
    old = "https://kit.local:8443"
    entry = MockConfigEntry(domain=DOMAIN, unique_id=f"kit:{old}", data={
        "transport": "upgrade_kit", "address": old, "certificate_sha256": "00" * 32,
        "machine_uuid": f"kit:{old}", "local_only": True, "password": "test",
    })
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id="kit:https://taken.local:8443", data={
        "transport": "upgrade_kit", "address": "https://taken.local:8443", "certificate_sha256": "22" * 32,
        "machine_uuid": "kit:https://taken.local:8443", "local_only": True, "password": "test",
    })
    other.add_to_hass(hass)
    client = AsyncMock()
    with patch.object(config_flow, "certificate_fingerprint", AsyncMock(return_value="11" * 32)), \
         patch.object(config_flow, "KitClient", return_value=client) as make_client, \
         patch(f"{PKG}.async_setup_entry", return_value=True):
        step = await entry.start_reconfigure_flow(hass)
        assert step["step_id"] == "reconfigure_kit"
        taken = await hass.config_entries.flow.async_configure(step["flow_id"], {"address": "https://taken.local:8443"})
        assert taken["type"] == "abort" and taken["reason"] == "already_configured"
        step = await entry.start_reconfigure_flow(hass)
        step = await hass.config_entries.flow.async_configure(step["flow_id"], {"address": "https://192.0.2.7:8443"})
        assert step["step_id"] == "kit_login"
        done = await hass.config_entries.flow.async_configure(step["flow_id"], {"password": "new"})
    assert done["type"] == "abort" and done["reason"] == "reconfigure_successful"
    make_client.assert_called_with("https://192.0.2.7:8443", "11" * 32, "new")
    assert entry.data["address"] == "https://192.0.2.7:8443"
    assert entry.data["certificate_sha256"] == "11" * 32
    assert entry.data["password"] == "new"
    assert entry.data["machine_uuid"] == f"kit:{old}" and entry.unique_id == f"kit:{old}"
