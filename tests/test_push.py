"""Exercise direct notifications with HA entries and isolated, offline FCM workers."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, call
from uuid import UUID, uuid4

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.shahaf import push
from custom_components.shahaf.const import CONF_DIRECT_PUSH, DOMAIN
from custom_components.shahaf.diagnostics import async_get_config_entry_diagnostics

from .test_setup import DATA


class FakeFcmPushClient:
    """The transport starts two workers before receiving a login response."""

    ready = True

    def __init__(self, callback, config, credentials, *, http_client_session):
        self.message = callback
        self.restored = credentials
        self.credentials = credentials or {"fcm": {"registration": {"token": str(uuid4())}}}
        self.token = self.credentials["fcm"]["registration"]["token"]
        self.tasks = []
        # Deliberately leave workers running for the supervisor to clean up.
        self.stop = AsyncMock()

    async def checkin_or_register(self):
        return self.token

    async def start(self):
        self.tasks = [asyncio.create_task(asyncio.Event().wait()) for _ in range(2)]

    def is_started(self):
        return self.ready

    def assert_closed(self):
        self.stop.assert_awaited_once()
        assert len(self.tasks) == 2 and all(task.done() for task in self.tasks)


@pytest.fixture
def channels(client, monkeypatch):
    client.school_id = DATA["school_id"]
    instances = []

    def factory(*args, **kwargs):
        channel = FakeFcmPushClient(*args, **kwargs)
        instances.append(channel)
        return channel

    monkeypatch.setattr(push, "_load_config", lambda path: (factory, object()))
    monkeypatch.setattr(push, "PUSH_DELAY", 0)
    return instances


async def wait_until(predicate):
    # Entry-owned background tasks are excluded from hass.async_block_till_done().
    async with asyncio.timeout(5):
        while not predicate():
            await asyncio.sleep(0.01)


async def setup_class(hass, class_id=6, *, enabled=True, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**DATA, "class_id": class_id, "class_name": f"Class {class_id}"},
        options={CONF_DIRECT_PUSH: enabled, **options},
        unique_id=f"123456:1:{class_id}",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


async def test_login_reload_and_disable(hass, client, channels, hass_storage, monkeypatch):
    monkeypatch.setattr(FakeFcmPushClient, "ready", False)
    entry = await setup_class(hass)
    await wait_until(lambda: channels and channels[0].tasks)
    first = channels[0]
    assert entry.runtime_data.push_status == "connecting"
    monkeypatch.setattr(FakeFcmPushClient, "ready", True)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    key = entry.runtime_data.receiver.store.key
    saved = hass_storage[key]["data"]
    app_id = saved["app_id"]
    assert UUID(app_id).version == 4
    assert saved == {
        "app_id": app_id,
        "scope": ["123456", 1, 6],
        "credentials": first.credentials,
    }
    assert first.restored is None
    assert await hass.config_entries.async_reload(entry.entry_id)
    first.assert_closed()
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    second = channels[1]
    assert second.restored == first.credentials
    client.create_receiver.assert_awaited_once_with(app_id)
    enable = call(1, 6, app_id, first.token, True)
    assert client.set_receiver.await_args_list == [enable, enable]

    events = async_capture_events(hass, push.EVENT_NOTIFICATION)
    hass.config_entries.async_update_entry(entry, options={CONF_DIRECT_PUSH: False})
    assert await hass.config_entries.async_reload(entry.entry_id)
    second.assert_closed()
    assert entry.runtime_data.push_status == "disabled"
    assert entry.runtime_data.receiver is None and len(channels) == 2
    client.set_receiver.assert_awaited_with(1, 6, app_id, first.token, False)
    assert key not in hass_storage
    second.message({}, "late", None)
    await hass.async_block_till_done()
    assert not events
    await hass.config_entries.async_remove(entry.entry_id)
    assert client.set_receiver.await_count == 3


async def test_class_scoped_notifications_and_removal(hass, client, channels, hass_storage, caplog):
    first = await setup_class(hass)
    await wait_until(lambda: first.runtime_data.push_status == "connected")
    second = await setup_class(hass, 9)
    await wait_until(lambda: second.runtime_data.push_status == "connected")
    a, b = channels
    assert a.token != b.token
    key_a = first.runtime_data.receiver.store.key
    key_b = second.runtime_data.receiver.store.key
    saved_a = hass_storage[key_a]["data"]
    saved_b = hass_storage[key_b]["data"]
    assert saved_a["app_id"] != saved_b["app_id"]
    events = async_capture_events(hass, push.EVENT_NOTIFICATION)
    client.timetable.reset_mock()
    content = {"class_id": 9, "entry_id": second.entry_id, "body": "private-message-body"}
    a.message(content, "private-message-id", None)
    a.message(content, "private-message-id", None)
    await wait_until(lambda: client.timetable.await_count >= 2)
    await hass.async_block_till_done()
    assert [c.args[:2] for c in client.timetable.await_args_list] == [(1, 6), (1, 6)]
    assert second.runtime_data.last_push_at is None
    assert [event.data for event in events] == [
        {
            "entry_id": first.entry_id,
            "class_id": 6,
            "received_at": first.runtime_data.last_push_at,
        }
    ]
    # A burst of distinct messages reaches the other class in one two-week read.
    client.timetable.reset_mock()
    b.message(content, "private-message-id", None)
    b.message(content, "another-id", None)
    await wait_until(lambda: client.timetable.await_count >= 2)
    await hass.async_block_till_done()
    assert [c.args[:2] for c in client.timetable.await_args_list] == [(1, 9), (1, 9)]
    assert [event.data["class_id"] for event in events] == [6, 9, 9]
    assert "private-message" not in str(hass_storage)
    # HA's storage test fixture itself logs every mocked write, including credentials.
    logs = [r.message for r in caplog.records if r.name.startswith("custom_components.shahaf")]
    for entry in (first, second):
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        public = str((entry.data, entry.options, diagnostics, hass.states.async_all(), logs))
        assert "private-message" not in public
        assert a.token not in public and b.token not in public

    await hass.config_entries.async_remove(first.entry_id)
    a.assert_closed()
    client.set_receiver.assert_awaited_with(1, 6, saved_a["app_id"], a.token, False)
    assert key_a not in hass_storage
    assert hass_storage[key_b]["data"] == saved_b
    b.stop.assert_not_awaited()
    await hass.config_entries.async_remove(second.entry_id)
    b.assert_closed()
    client.set_receiver.assert_awaited_with(1, 9, saved_b["app_id"], b.token, False)


async def test_worker_failure_keeps_polling(hass, client, channels):
    entry = await setup_class(hass)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    channel = channels[0]
    channel.tasks[0].cancel()
    await wait_until(lambda: entry.runtime_data.push_status == "retrying")
    channel.assert_closed()
    assert entry.runtime_data.last_update_success
    client.timetable.reset_mock()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()
    assert client.timetable.await_count == 2
    assert entry.runtime_data.data["refresh_source"] == "scheduled"
    assert entry.runtime_data.last_update_success
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_daily_backup_is_independent_of_push_and_manual_reads(hass, client, channels):
    entry = await setup_class(hass, scan_interval=1440)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    coordinator = entry.runtime_data
    assert coordinator.update_interval is None
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["refresh_minutes"] == 1440
    assert diag["refresh_source"] == "startup"
    client.timetable.reset_mock()

    async def advance(when):
        async_fire_time_changed(hass, when)
        await hass.async_block_till_done()

    now = dt_util.now()
    daily = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if daily <= now:
        daily += timedelta(days=1)
    await advance(daily - timedelta(minutes=5))
    client.timetable.assert_not_awaited()
    channels[0].message({}, "receipt", None)
    await wait_until(lambda: client.timetable.await_count == 2)
    await hass.async_block_till_done()
    refresh = next(
        s for s in hass.states.async_all("sensor") if s.entity_id.endswith("last_refresh")
    )
    assert refresh.attributes["refresh_source"] == "push"
    assert refresh.attributes["refresh_push_at"] == coordinator.last_push_at
    assert refresh.attributes["scan_interval"] == 1440
    await advance(daily)
    assert client.timetable.await_count == 4
    assert coordinator.data["refresh_source"] == "daily"
    assert coordinator.data["refresh_push_at"] is None
    assert coordinator.last_push_at == refresh.attributes["refresh_push_at"]

    await advance(daily + timedelta(hours=10))
    assert client.timetable.await_count == 4
    await coordinator.async_request_refresh()
    assert coordinator.data["refresh_source"] == "manual"
    assert coordinator.data["refresh_push_at"] is None
    assert client.timetable.await_count == 6
    await advance(daily + timedelta(days=1))
    assert client.timetable.await_count == 8
    assert coordinator.data["refresh_source"] == "daily"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await advance(daily + timedelta(days=2))
    assert client.timetable.await_count == 8


async def test_interval_after_push_does_not_claim_another_push(hass, client, channels):
    entry = await setup_class(hass)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    client.timetable.reset_mock()
    channels[0].message({}, "receipt", None)
    await wait_until(lambda: client.timetable.await_count == 2)
    assert entry.runtime_data.data["refresh_source"] == "push"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()
    assert client.timetable.await_count == 4
    assert entry.runtime_data.data["refresh_source"] == "scheduled"
    assert entry.runtime_data.data["refresh_push_at"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reassign_class_unsubscribes_previous_scope(hass, client, channels, hass_storage):
    entry = await setup_class(hass)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    key = entry.runtime_data.receiver.store.key
    previous = hass_storage[key]["data"]
    hass.config_entries.async_update_entry(
        entry,
        data={**entry.data, "campus_code": 2, "class_id": 9, "class_name": "Class 9"},
        unique_id="123456:2:9",
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await wait_until(lambda: entry.runtime_data.push_status == "connected")
    first, second = channels
    first.assert_closed()
    assert second.restored is None
    current = hass_storage[key]["data"]
    assert current["scope"] == ["123456", 2, 9]
    assert current["app_id"] != previous["app_id"]
    assert client.set_receiver.await_args_list == [
        call(1, 6, previous["app_id"], first.token, True),
        call(1, 6, previous["app_id"], first.token, False),
        call(2, 9, current["app_id"], second.token, True),
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)
    second.assert_closed()


async def test_offline_registration_does_not_block_setup(
    hass, client, channels, monkeypatch, caplog
):
    monkeypatch.setattr(
        FakeFcmPushClient,
        "checkin_or_register",
        AsyncMock(side_effect=ConnectionError("private-token-value")),
    )
    entry = await setup_class(hass)
    await wait_until(lambda: entry.runtime_data.push_status == "retrying")
    assert "private-token-value" not in caplog.text
    assert entry.runtime_data.last_update_success
    assert client.timetable.await_count == 2
    assert not channels[0].tasks
    client.create_receiver.assert_not_awaited()
    client.set_receiver.assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_polling_only_does_not_register(hass, client, channels):
    entry = await setup_class(hass, enabled=False)
    assert entry.runtime_data.receiver is None and not channels
    assert entry.runtime_data.push_status == "disabled"
    await hass.config_entries.async_remove(entry.entry_id)
    client.create_receiver.assert_not_awaited()
    client.set_receiver.assert_not_awaited()
