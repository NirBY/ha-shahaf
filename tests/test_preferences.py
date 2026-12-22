"""Home Assistant preference, class reassignment and entry lifecycle tests."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shahaf.api import InvalidAuth, ShahafError
from custom_components.shahaf.const import DOMAIN, FIREBASE_CONFIG_FILE

from .test_setup import DATA

LOGIN = {key: DATA[key] for key in ("username", "password", "school_id")}


def suggestions(result):
    return {
        str(field): field.description["suggested_value"]
        for field in result["data_schema"].schema
        if field.description and "suggested_value" in field.description
    }


def registry(hass, entry):
    return {
        e.entity_id: (e.device_id, e.unique_id)
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


async def add_class(hass, preferred=True):
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER}, data=LOGIN)
    result = await flow.async_configure(result["flow_id"], {"campus_code": "1"})
    result = await flow.async_configure(
        result["flow_id"], {"class_id": "6", "preferred": preferred, "name": "Demo"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


async def edit(hass, entry):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )


def push_default(result):
    return next(
        (field.default() for field in result["data_schema"].schema if field == "direct_push"),
        None,
    )


@pytest.mark.parametrize("enable_at_setup", [True, False])
async def test_direct_push_opt_in_and_removal(hass, client, tmp_path, enable_at_setup):
    """Both flows offer opt-in with a config file and allow opting out without it."""
    hass.config.config_dir = str(tmp_path)
    config = tmp_path / FIREBASE_CONFIG_FILE
    flow = hass.config_entries.flow
    options = hass.config_entries.options
    # Test the flows without starting a notification receiver.
    with (
        patch("custom_components.shahaf.async_setup_entry", return_value=True),
        patch("custom_components.shahaf.async_unload_entry", return_value=True),
    ):
        if enable_at_setup:
            await hass.async_add_executor_job(config.touch)
        result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER}, data=LOGIN)
        result = await flow.async_configure(result["flow_id"], {"campus_code": "1"})
        assert push_default(result) is (False if enable_at_setup else None)
        selected = {"class_id": "6", "preferred": False}
        if enable_at_setup:
            selected["direct_push"] = True
        result = await flow.async_configure(result["flow_id"], selected)
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.options["direct_push"] is enable_at_setup
        if not enable_at_setup:
            result = await options.async_init(entry.entry_id)
            assert push_default(result) is None
            options.async_abort(result["flow_id"])
            await hass.async_add_executor_job(config.touch)
        result = await options.async_init(entry.entry_id)
        assert push_default(result) is enable_at_setup
        await options.async_configure(result["flow_id"], {"direct_push": True, "scan_interval": 42})
        await hass.async_block_till_done()
        assert entry.options["direct_push"] is True

        await hass.async_add_executor_job(config.unlink)
        result = await edit(hass, entry)
        result = await flow.async_configure(result["flow_id"], {"school_id": DATA["school_id"]})
        result = await flow.async_configure(result["flow_id"], {"campus_code": "1"})
        assert push_default(result) is True
        await flow.async_configure(result["flow_id"], {"class_id": "6", "name": "Renamed"})
        await hass.async_block_till_done()
        assert entry.options == {"preferred": False, "scan_interval": 42, "direct_push": True}
        result = await options.async_init(entry.entry_id)
        assert push_default(result) is True
        await options.async_configure(result["flow_id"], {"direct_push": False})
        await hass.async_block_till_done()
        assert entry.options == {"preferred": False, "scan_interval": 42, "direct_push": False}
        result = await options.async_init(entry.entry_id)
        assert push_default(result) is None
        options.async_abort(result["flow_id"])
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("preferred", [True, False])
async def test_mark_initial_change_unmark_and_remove(hass, client, preferred):
    entry = await add_class(hass, preferred)
    original = registry(hass, entry)
    assert original and entry.options["preferred"] is preferred
    for entity_id in original:
        assert hass.states.get(entity_id).attributes["preferred"] is preferred
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert suggestions(result) == ({"school_id": DATA["school_id"]} if preferred else {})
    result = await flow.async_configure(result["flow_id"], LOGIN)
    assert suggestions(result) == ({"campus_code": "1"} if preferred else {})
    flow.async_abort(result["flow_id"])

    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    result = await options.async_configure(
        result["flow_id"], {"preferred": not preferred, "scan_interval": 31}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert registry(hass, entry) == original
    assert entry.runtime_data.update_interval.total_seconds() == 31 * 60
    for entity_id in original:
        assert hass.states.get(entity_id).attributes["preferred"] is not preferred
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not registry(hass, entry)
    assert not any(hass.states.get(entity_id) for entity_id in original)
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert suggestions(result) == {}
    flow.async_abort(result["flow_id"])


@pytest.mark.parametrize("legacy", [True, False])
async def test_edit_and_readd_previous_class_keep_ids_distinct(hass, client, legacy):
    if legacy:
        entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="123456:1:6", title="Demo")
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    else:
        entry = await add_class(hass)
    before = registry(hass, entry)
    assert before
    client.classes.return_value = [{"Id": 9, "Name": "8 - 1"}]
    client.schools.return_value = [{"name": "Another school", "code": 2, "semel": 234567}]
    flow = hass.config_entries.flow
    result = await edit(hass, entry)
    assert result["step_id"] == "reconfigure"
    assert suggestions(result) == {"school_id": "123456"}
    result = await flow.async_configure(result["flow_id"], {"school_id": "234567"})
    assert result["step_id"] == "campus" and not suggestions(result)
    result = await flow.async_configure(result["flow_id"], {"campus_code": "2"})
    assert suggestions(result) == {"name": "Demo"}
    result = await flow.async_configure(
        result["flow_id"], {"class_id": "9", "preferred": False, "name": "Demo 8"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.unique_id == "234567:2:9"
    assert entry.title == "Demo 8" and entry.data["password"] == DATA["password"]
    assert entry.options["preferred"] is False
    assert registry(hass, entry) == before
    assert all(hass.states.get(e).attributes["class_id"] == 9 for e in before)

    client.classes.return_value = [{"Id": 6, "Name": "7 - 6"}]
    client.schools.return_value = [{"name": "First school", "code": 1, "semel": 123456}]
    old = await add_class(hass)
    old_registry = registry(hass, old)
    assert len(old_registry) == len(before)
    assert set(old_registry).isdisjoint(before)
    assert {r[0] for r in old_registry.values()}.isdisjoint(r[0] for r in before.values())
    await hass.config_entries.async_remove(old.entry_id)
    await hass.async_block_till_done()
    assert registry(hass, entry) == before
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_edit_rejects_duplicate_class_and_failed_login_without_mutation(hass, client):
    entry = await add_class(hass)
    second = MockConfigEntry(
        domain=DOMAIN, data={**DATA, "class_id": 9, "class_name": "8 - 1"}, unique_id="123456:1:9"
    )
    second.add_to_hass(hass)
    previous = dict(entry.data)
    before = registry(hass, entry)
    client.classes.return_value.append({"Id": 9, "Name": "8 - 1"})
    flow = hass.config_entries.flow
    result = await edit(hass, entry)
    result = await flow.async_configure(
        result["flow_id"], {"school_id": "123456", "username": "other"}
    )
    assert result["errors"]["base"] == "credentials_required"
    client.authenticate.side_effect = InvalidAuth()
    result = await flow.async_configure(
        result["flow_id"], {"school_id": "123456", "username": "other", "password": "wrong"}
    )
    assert result["errors"]["base"] == "invalid_auth"
    assert suggestions(result) == {"school_id": "123456"}
    client.authenticate.side_effect = None
    result = await flow.async_configure(result["flow_id"], {"school_id": "123456"})
    assert suggestions(result) == {"campus_code": "1"}
    result = await flow.async_configure(result["flow_id"], {"campus_code": "1"})
    assert suggestions(result)["class_id"] == "6"
    client.timetable.side_effect = ShahafError("offline")
    result = await flow.async_configure(result["flow_id"], {"class_id": "6"})
    assert result["errors"]["base"] == "cannot_connect"
    result = await flow.async_configure(result["flow_id"], {"class_id": "9"})
    assert result["reason"] == "already_configured"
    assert entry.data == previous and entry.unique_id == "123456:1:6"
    assert second.unique_id == "123456:1:9" and second.data["class_id"] == 9
    assert registry(hass, entry) == before
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reconfigure_same_class_keeps_label_and_reauth_rejects_other_class(hass, client):
    entry = await add_class(hass, preferred=False)
    flow = hass.config_entries.flow
    result = await edit(hass, entry)
    result = await flow.async_configure(result["flow_id"], {"school_id": DATA["school_id"]})
    result = await flow.async_configure(result["flow_id"], {"campus_code": "1"})
    result = await flow.async_configure(result["flow_id"], {"class_id": "6"})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.title == "Demo" and entry.options["preferred"] is False
    client.classes.return_value = [{"Id": 9, "Name": "8 - 1"}]
    result = await flow.async_init(
        DOMAIN, context={"source": "reauth", "entry_id": entry.entry_id}, data=entry.data
    )
    result = await flow.async_configure(
        result["flow_id"], {"username": "other", "password": "other-password"}
    )
    assert result["errors"]["base"] == "no_data"
    assert entry.data["username"] == DATA["username"] and entry.data["password"] == DATA["password"]
    flow.async_abort(result["flow_id"])
    assert await hass.config_entries.async_unload(entry.entry_id)
