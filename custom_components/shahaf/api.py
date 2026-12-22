"""Small asynchronous client for the endpoints used by Shahaf's Android app.

The API is unofficial. Never log request URLs: Shahaf requires credentials and
session tokens in query parameters. Only this fixed HTTPS origin is used.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import aiohttp

from .const import API_BASE


class ShahafError(Exception):
    """The service could not provide a valid response."""


class InvalidAuth(ShahafError):
    """The service rejected the account or session."""


class NoData(ShahafError):
    """The school has not published the requested data."""


class TemporaryFailure(ShahafError):
    """A transient connection failure or server outage on a read request."""


class ShahafClient:
    """Share Home Assistant's HTTP session and keep login details only in memory."""

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str, school_id: str
    ) -> None:
        self.session = session
        self.username = username
        self.password = password
        self.school_id = school_id
        self._token: str | None = None
        self._tz: str | None = None
        self._auth_lock = asyncio.Lock()

    async def _request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Return JSON without leaking query strings through exceptions."""
        try:
            async with self.session.get(
                API_BASE + path,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise InvalidAuth("Authentication rejected")
                if response.status in (408, 500, 502, 503, 504):
                    raise TemporaryFailure(f"Shahaf returned HTTP {response.status}")
                if response.status != 200:
                    raise ShahafError(f"Shahaf returned HTTP {response.status}")
                data = await response.json()
        except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, TimeoutError):
            raise TemporaryFailure("Shahaf connection interrupted") from None
        except (aiohttp.ClientError, ValueError):
            raise ShahafError("Unable to read Shahaf's response") from None
        if isinstance(data, dict) and data.get("Status") == "failed":
            code = data.get("Error")
            if code in {"INVALID_TOKEN", "NO_TOKEN", "NO_USER_OR_PASSWORD", "INVALID_USER"}:
                raise InvalidAuth("Authentication rejected")
            if code == "NO_DATA":
                raise NoData("The school has not published this data")
            raise ShahafError("Shahaf rejected the request")
        return data

    async def authenticate(self) -> dict[str, Any]:
        """Keep the session token and matching receiver identifier in memory."""
        async with self._auth_lock:
            data = await self._request(
                "user/authstudent/",
                {"usr": self.username, "pwd": self.password},
            )
            if not isinstance(data, dict) or not isinstance(data.get("Token"), str):
                raise InvalidAuth("Login did not return a session")
            if not data["Token"]:
                raise InvalidAuth("Login did not return a session")
            self._token = data["Token"]
            tz = data.get("Tz")
            if type(tz) is int:
                tz = str(tz)  # A shared login may identify itself with zero.
            self._tz = tz if isinstance(tz, str) else None
            return data.get("Student") or {}

    async def _authenticated(
        self, path: str, params: dict[str, Any] | None = None, *, include_tz: bool = False
    ) -> Any:
        async def send() -> Any:
            # Rebuild both fields after reauthentication to keep them paired.
            query = {**(params or {}), "token": self._token}
            if include_tz:
                if not self._tz:
                    raise ShahafError("Login did not return a receiver identifier")
                query["tz"] = self._tz
            return await self._request(path, query)

        if self._token is None:
            await self.authenticate()
        try:
            return await send()
        except InvalidAuth:
            await self.authenticate()
            return await send()

    async def create_receiver(self, app_id: str) -> None:
        """Create a separate notification receiver for this installation."""
        data = await self._authenticated(
            "settings/0/0/create/", {"appid": app_id, "platform": 2, "appt": 1}
        )
        if not isinstance(data, dict) or data.get("Status") != "success":
            raise ShahafError("Shahaf did not confirm receiver creation")

    async def set_receiver(
        self, campus_code: int, class_id: int, app_id: str, device_token: str, enabled: bool
    ) -> None:
        """Enable or disable notifications for the selected internal class ID."""
        data = await self._authenticated(
            f"settings/{self.school_id}/{int(campus_code)}/appprms/",
            {
                "appid": app_id,
                "cid": int(class_id),
                "devtkn": device_token,
                "msg": "1" if enabled else "0",
                "platform": 2,
                "appt": 1,
            },
            include_tz=True,
        )
        if not isinstance(data, dict) or data.get("Status") != "success":
            raise ShahafError("Shahaf did not confirm receiver settings")

    async def schools(self) -> list[dict[str, Any]]:
        """List the campuses associated with the supplied ministry school ID."""
        data = await self._authenticated("school/student/")
        if not isinstance(data, list):
            raise ShahafError("Invalid school list")
        return [
            item
            for item in data
            if isinstance(item, dict) and str(item.get("semel")) == self.school_id
        ]

    async def classes(self, campus_code: int) -> list[dict[str, Any]]:
        """Class Id is an internal ID, not Grade * 100 + Number."""
        data = await self._authenticated(f"student/{self.school_id}/{int(campus_code)}/classes/")
        if not isinstance(data, dict) or not isinstance(data.get("Classes"), list):
            raise ShahafError("Invalid class list")
        return data["Classes"]

    async def timetable(self, campus_code: int, class_id: int, week: date) -> dict[str, Any]:
        """Read the app's dated views without registering a push-notification device."""
        path = f"view/{self.school_id}/{int(campus_code)}/appdata/"
        params = {"clsid": int(class_id), "date": week.strftime("%Y%m%d")}
        try:
            data = await self._authenticated(path, params)
        except TemporaryFailure:
            # One bounded retry for an idempotent read. Never retry bad credentials,
            # a rate limit, a missing week or an unexpected timetable format here.
            await asyncio.sleep(2)
            data = await self._authenticated(path, params)
        if not isinstance(data, dict) or not isinstance(data.get("views"), list):
            raise ShahafError("Invalid timetable response")
        return data
