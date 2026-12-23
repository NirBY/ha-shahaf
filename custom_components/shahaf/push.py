"""Optional independent Firebase receivers. Notifications only trigger a read."""

import asyncio
import json
import logging
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .const import (
    CONF_CAMPUS_CODE,
    CONF_CLASS_ID,
    CONF_DIRECT_PUSH,
    CONF_SCHOOL_ID,
    DOMAIN,
    FIREBASE_CONFIG_FILE,
)
from .model import TZ

_LOGGER = logging.getLogger(__name__)
EVENT_NOTIFICATION = "shahaf_notification"
PUSH_DELAY = 2


def _load_config(path):
    """Load only client configuration. Never accept a server key or custom endpoint."""
    from firebase_messaging import FcmRegisterConfig

    from .fcm import ShahafFcmPushClient

    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    required = {"project_id", "app_id", "messaging_sender_id", "api_key"}
    if (
        not isinstance(cfg, dict)
        or cfg.keys() != required
        or not all(isinstance(value, str) and value.strip() for value in cfg.values())
        or not re.fullmatch(r"[a-z0-9-]+", cfg["project_id"])
        or not cfg["messaging_sender_id"].isdigit()
        or not cfg["app_id"].startswith(f"1:{cfg['messaging_sender_id']}:")
    ):
        raise ValueError("Invalid Firebase client configuration")
    return ShahafFcmPushClient, FcmRegisterConfig(**cfg)


def _store(hass, entry_id):
    return Store(hass, 1, f"{DOMAIN}.push.{entry_id}", private=True, atomic_writes=True)


def _scope(data):
    return [data[CONF_SCHOOL_ID], data[CONF_CAMPUS_CODE], data[CONF_CLASS_ID]]


async def async_unsubscribe(hass, entry_id, client):
    """Turn off only this receiver. Never change a phone's notification preferences."""
    store = _store(hass, entry_id)
    saved = await store.async_load()
    if not saved:
        return
    try:
        school, campus, class_id = saved["scope"]
        if school == client.school_id:
            token = saved["credentials"]["fcm"]["registration"]["token"]
            async with asyncio.timeout(12):
                await client.set_receiver(campus, class_id, saved["app_id"], token, False)
    except Exception:
        _LOGGER.warning("Could not confirm removal of the remote Shahaf receiver")
    finally:
        await store.async_remove()


class DirectReceiver:
    """Keep a separate installation for each class and never store the message body."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self.entry = coordinator.entry
        self.scope = _scope(self.entry.data)
        self.store = _store(self.hass, self.entry.entry_id)
        self._task = None
        self._refresh = None
        self._seen = deque(maxlen=50)
        self._active = False
        self._pending = False

    @callback
    def start(self):
        self._active = True
        self._task = self.entry.async_create_background_task(
            self.hass, self._run(), f"{DOMAIN} notification listener"
        )

    async def async_stop(self):
        self._active = False
        tasks = [task for task in (self._task, self._refresh) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if not self.entry.options.get(CONF_DIRECT_PUSH) or _scope(self.entry.data) != self.scope:
            await async_unsubscribe(self.hass, self.entry.entry_id, self.coordinator.client)

    @callback
    def _status(self, value):
        if self._active and self.coordinator.push_status != value:
            self.coordinator.push_status = value
            self.coordinator.async_update_listeners()

    @callback
    def _on_message(self, _content, message_id, _context):
        # Never use message contents to choose a class, action or URL.
        if not self._active or (message_id and message_id in self._seen):
            return
        if message_id:
            self._seen.append(message_id)
        stamp = datetime.now(TZ).isoformat()
        self.coordinator.last_push_at = stamp
        self.hass.bus.async_fire(
            EVENT_NOTIFICATION,
            {"entry_id": self.entry.entry_id, "class_id": self.scope[2], "received_at": stamp},
        )
        self._pending = True
        if self._refresh is None or self._refresh.done():
            self._refresh = self.entry.async_create_background_task(
                self.hass, self._pull(), f"{DOMAIN} notification refresh"
            )

    async def _pull(self):
        # Coalesce a burst while the school publishes the corresponding new data.
        while self._active and self._pending:
            await asyncio.sleep(PUSH_DELAY)
            self._pending = False
            if self._active:
                await self.coordinator.async_refresh_from_push()

    async def _run(self):
        delay = 60
        while self._active:
            self._status("connecting")
            try:
                await self._listen()
            except Exception as err:
                # Third-party exceptions can contain tokens, URLs or message data.
                _LOGGER.warning(
                    "Direct Shahaf notifications interrupted (%s). Polling continues",
                    type(err).__name__,
                )
            if self.coordinator.push_status == "connected":
                delay = 60
            self._status("retrying")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 900)

    async def _listen(self):
        factory, config = await self.hass.async_add_executor_job(
            _load_config, self.hass.config.path(FIREBASE_CONFIG_FILE)
        )
        saved = await self.store.async_load() or {}
        if saved.get("scope") != self.scope:
            saved = {}
        receiver = factory(
            self._on_message,
            config,
            saved.get("credentials"),
            http_client_session=async_get_clientsession(self.hass),
        )
        async with asyncio.timeout(90):
            token = await receiver.checkin_or_register()
            app_id = saved.get("app_id")
            if not app_id:
                app_id = str(uuid4())
                await self.coordinator.client.create_receiver(app_id)
            await self.store.async_save(
                {"app_id": app_id, "scope": self.scope, "credentials": receiver.credentials}
            )
            await self.coordinator.client.set_receiver(*self.scope[1:], app_id, token, True)

        await receiver.start()
        try:
            # start() only schedules the socket and monitor. Wait for the login response.
            async with asyncio.timeout(60):
                while not receiver.is_started():
                    if not receiver.tasks or any(task.done() for task in receiver.tasks):
                        raise ConnectionError("Notification worker exited during login")
                    await asyncio.sleep(1)
            self._status("connected")
            reconnecting = 0
            while True:
                done, _ = await asyncio.wait(
                    receiver.tasks, timeout=30, return_when=asyncio.FIRST_COMPLETED
                )
                if done:
                    raise ConnectionError("Notification worker stopped")
                reconnecting = 0 if receiver.is_started() else reconnecting + 1
                if reconnecting >= 3:
                    raise TimeoutError("Notification connection did not recover")
                self._status("connecting" if reconnecting else "connected")
        finally:
            await receiver.stop()
            for task in receiver.tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*receiver.tasks, return_exceptions=True)
