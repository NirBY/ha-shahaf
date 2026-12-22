"""Refresh current school data even when the following week is not available."""

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import InvalidAuth, NoData, ShahafClient, ShahafError, TemporaryFailure
from .const import (
    CONF_CAMPUS_CODE,
    CONF_CLASS_ID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .model import TZ, combine_weeks, parse_week, sunday

_LOGGER = logging.getLogger(__name__)


class ShahafCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: ShahafClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.client = client
        self.entry = entry
        self.calendar_translations: dict[str, dict[str, str]] = {}
        self.last_failure: str | None = None
        self.receiver = None
        self.push_status = "disabled"
        self.last_push_at: str | None = None

    async def _week(self, week):
        payload = await self.client.timetable(
            self.entry.data[CONF_CAMPUS_CODE], self.entry.data[CONF_CLASS_ID], week
        )
        data = parse_week(payload, week)
        # An omitted tab isn't evidence that the school withdrew every change.
        data["changes_available"] = any(
            view.get("t") == "שינויים" and isinstance(view.get("d"), list)
            for view in payload["views"]
        )
        return data

    async def _async_update_data(self) -> dict:
        today = datetime.now(TZ).date()
        week = sunday(today)
        try:
            first = await self._week(week)
        except InvalidAuth:
            self.last_failure = "authentication"
            raise ConfigEntryAuthFailed("Shahaf login expired or was rejected") from None
        except TemporaryFailure:
            self.last_failure = "connection"
            raise UpdateFailed("Shahaf connection failed after retry") from None
        except NoData:
            self.last_failure = "unpublished"
            raise UpdateFailed("Current Shahaf timetable is not published") from None
        except (ShahafError, KeyError, TypeError, ValueError, AttributeError):
            self.last_failure = "response"
            raise UpdateFailed("Unable to read the current Shahaf timetable") from None

        try:
            second = await self._week(week + timedelta(days=7))
        except InvalidAuth:
            self.last_failure = "authentication"
            raise ConfigEntryAuthFailed("Shahaf login expired or was rejected") from None
        except NoData:
            next_status = "unpublished"
        except (ShahafError, KeyError, TypeError, ValueError, AttributeError):
            next_status = "unavailable"
        else:
            first = combine_weeks(first, second)
            next_status = "available"
        self.last_failure = None
        return {
            **first,
            "next_week_status": next_status,
            "fetched_at": datetime.now(TZ).isoformat(),
        }
