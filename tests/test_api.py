from datetime import date
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest

from custom_components.shahaf.api import InvalidAuth, NoData, ShahafClient, ShahafError


def response(data, status=200):
    resp = MagicMock(status=status)
    resp.json = AsyncMock(return_value=data)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=resp)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


async def test_exact_routes_and_token_refresh():
    session = MagicMock()
    session.get.side_effect = [
        response({"Token": "first", "Student": {}}),
        response({"Error": "INVALID_TOKEN", "Status": "failed"}),
        response({"Token": "second", "Student": {}}),
        response({"views": []}),
    ]
    client = ShahafClient(session, "fictional", "secret", "123456")
    await client.timetable(1, 6, date(2026, 11, 22))
    calls = session.get.call_args_list
    assert calls[0].args[0].endswith("user/authstudent/")
    assert calls[0].kwargs["params"] == {"usr": "fictional", "pwd": "secret"}
    assert calls[1].args[0].endswith("view/123456/1/appdata/")
    assert calls[3].kwargs["params"] == {"clsid": 6, "date": "20261122", "token": "second"}
    assert all(call.kwargs["allow_redirects"] is False for call in calls)


@pytest.mark.parametrize("tz", [0, "0", "00123"])
async def test_receiver_registration_and_opt_out(tz):
    session = MagicMock()
    session.get.side_effect = [
        response({"Token": "session", "Tz": tz, "Student": {"Tz": "different"}}),
        response({"Status": "success"}),
        response({"Status": "success"}),
        response({"Status": "success"}),
        response([]),
    ]
    client = ShahafClient(session, "fictional", "secret", "123456")
    app_id = "c85f4199-5ea6-43b4-baf4-58b844d78836"
    await client.create_receiver(app_id)
    await client.set_receiver(2, 17, app_id, "independent-token", True)
    await client.set_receiver(2, 17, app_id, "independent-token", False)
    await client.schools()
    _, create, enable, disable, schools = session.get.call_args_list
    assert create.args[0].endswith("settings/0/0/create/")
    common = {"token": "session", "appid": app_id, "platform": 2, "appt": 1}
    assert create.kwargs["params"] == common
    for call, msg in [(enable, "1"), (disable, "0")]:
        assert call.args[0].endswith("settings/123456/2/appprms/")
        assert call.kwargs["params"] == {
            **common,
            "tz": str(tz),
            "cid": 17,
            "devtkn": "independent-token",
            "msg": msg,
        }
        assert call.kwargs["allow_redirects"] is False
    assert schools.kwargs["params"] == {"token": "session"}


async def test_receiver_settings_follow_reauthentication():
    session = MagicMock()
    session.get.side_effect = [
        response({"Token": "first", "Tz": "1"}),
        response({"Error": "INVALID_TOKEN", "Status": "failed"}),
        response({"Token": "second", "Tz": "2"}),
        response({"Status": "success"}),
    ]
    client = ShahafClient(session, "fictional", "secret", "123456")
    await client.set_receiver(1, 17, "installation", "independent-token", True)
    _, first, _, retry = session.get.call_args_list
    assert first.kwargs["params"]["tz"] == "1"
    assert retry.kwargs["params"] == {**first.kwargs["params"], "token": "second", "tz": "2"}


async def test_receiver_does_not_reuse_stale_identifier():
    session = MagicMock()
    session.get.side_effect = [
        response({"Token": "first", "Tz": "1"}),
        response({"Error": "INVALID_TOKEN", "Status": "failed"}),
        response({"Token": "second", "Student": {"Tz": "nested"}}),
    ]
    client = ShahafClient(session, "fictional", "secret", "123456")
    with pytest.raises(ShahafError, match="receiver identifier"):
        await client.set_receiver(1, 17, "installation", "independent-token", True)
    assert session.get.call_count == 3


@pytest.mark.parametrize("create", [True, False])
@pytest.mark.parametrize("data", [[], {}, {"Status": "pending"}, {"Status": "failed"}])
async def test_receiver_requires_explicit_confirmation(create, data):
    session = MagicMock()
    session.get.side_effect = [response({"Token": "session", "Tz": "0"}), response(data)]
    client = ShahafClient(session, "fictional", "secret", "123456")
    with pytest.raises(ShahafError):
        if create:
            await client.create_receiver("installation")
        else:
            await client.set_receiver(1, 17, "installation", "independent-token", True)
    assert session.get.call_count == 2


async def test_transport_error_does_not_expose_credentials():
    session = MagicMock()
    session.get.side_effect = aiohttp.ClientError("https://host/?pwd=secret&token=private")
    with pytest.raises(ShahafError) as error:
        await ShahafClient(session, "user", "secret", "123456").authenticate()
    assert "secret" not in str(error.value) and "private" not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"Status": "failed", "Error": "INVALID_TOKEN"}, InvalidAuth),
        ({"Status": "failed", "Error": "NO_DATA"}, NoData),
    ],
)
async def test_failures_are_not_empty_data(data, error):
    session = MagicMock()
    session.get.return_value = response(data)
    with pytest.raises(error):
        await ShahafClient(session, "user", "secret", "123456")._request("school/student/")
