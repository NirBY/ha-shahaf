"""Regression coverage for connection failures and partial school responses."""

from datetime import date, datetime
from unittest.mock import MagicMock, patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shahaf.api import NoData, ShahafClient, ShahafError, TemporaryFailure
from custom_components.shahaf.const import DOMAIN
from custom_components.shahaf.model import TZ, sunday

from .conftest import week_payload
from .test_api import response
from .test_setup import DATA


@pytest.mark.parametrize(
    "failure",
    [aiohttp.ClientConnectionError("offline"), TimeoutError(), response({}, 503)],
)
async def test_timetable_retries_one_temporary_failure(failure):
    session = MagicMock()
    session.get.side_effect = [response({"Token": "valid"}), failure, response({"views": []})]
    client = ShahafClient(session, "fictional", "secret", "123456")
    with patch("custom_components.shahaf.api.asyncio.sleep") as sleep:
        assert await client.timetable(1, 6, date(2026, 11, 22)) == {"views": []}
    sleep.assert_awaited_once()
    assert session.get.call_count == 3


async def test_retry_is_bounded_and_rate_limits_are_respected():
    session = MagicMock()
    session.get.side_effect = [
        response({"Token": "valid"}),
        response({}, 502),
        response({}, 503),
        response({}, 429),
    ]
    client = ShahafClient(session, "fictional", "secret", "123456")
    with patch("custom_components.shahaf.api.asyncio.sleep") as sleep:
        with pytest.raises(TemporaryFailure):
            await client.timetable(1, 6, date(2026, 11, 22))
        with pytest.raises(ShahafError, match="429"):
            await client.timetable(1, 6, date(2026, 11, 22))
    sleep.assert_awaited_once()


@pytest.mark.parametrize(
    ("error", "status"),
    [(NoData(), "unpublished"), (TemporaryFailure(), "unavailable")],
)
async def test_missing_next_week_keeps_current_data_and_recovers(hass, client, error, status):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="123456:1:6")
    entry.add_to_hass(hass)
    normal = client.timetable.side_effect
    normal_week = week_payload(sunday(datetime.now(TZ).date()))
    client.timetable.side_effect = [normal_week, error]
    assert await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data
    assert coordinator.last_update_success
    assert coordinator.data["next_week_status"] == status
    assert coordinator.data["changes"] and len(coordinator.data["days"]) == 1
    client.timetable.side_effect = normal
    await coordinator.async_refresh()
    assert coordinator.data["next_week_status"] == "available"
    assert len(coordinator.data["days"]) == 2
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_missing_changes_tab_is_not_a_withdrawal(hass, client):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="123456:1:6")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    coordinator = entry.runtime_data
    original = client.timetable.side_effect

    def no_changes_tab(*args):
        payload = original(*args)
        payload["views"] = [v for v in payload["views"] if v["t"] != "שינויים"]
        return payload

    client.timetable.side_effect = no_changes_tab
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    changes = [s for s in hass.states.async_all() if s.entity_id.endswith("_changes")]
    assert len(changes) == 2
    assert all(s.state == "unavailable" and "items" not in s.attributes for s in changes)
    assert coordinator.last_update_success
    client.timetable.side_effect = original
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert all(hass.states.get(s.entity_id).state != "unavailable" for s in changes)
    assert await hass.config_entries.async_unload(entry.entry_id)
