"""Exercise the real receiver with offline, locally generated Web Push envelopes."""

import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from secrets import token_bytes
from unittest.mock import AsyncMock, Mock, call

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from firebase_messaging.fcmregister import FcmRegister
from firebase_messaging.proto.mcs_pb2 import DataMessageStanza
from http_ece import ECEException, encrypt

from custom_components.shahaf.push import _load_config


@pytest.fixture
def envelope(tmp_path):
    path = tmp_path / "client.json"
    path.write_text(
        json.dumps(
            {
                "project_id": "fictional",
                "messaging_sender_id": "123",
                "app_id": "1:123:android:example",
                "api_key": "example",
            }
        ),
        encoding="utf-8",
    )
    factory, config = _load_config(path)
    keys = FcmRegister(config).generate_keys()
    client = factory(Mock(), config, {"keys": keys, "gcm": {"app_id": "example"}})
    sender = ec.generate_private_key(ec.SECP256R1())
    public = sender.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    salt = token_bytes(16)
    msg = DataMessageStanza(persistent_id="offline")
    msg.app_data.add(key="crypto-key", value="dh=" + urlsafe_b64encode(public).decode())
    msg.app_data.add(key="encryption", value="salt=" + urlsafe_b64encode(salt).decode())
    msg.app_data.add(key="subtype", value="example")
    msg.raw_data = encrypt(
        b'{"fixture":true}',
        version="aesgcm",
        private_key=sender,
        dh=urlsafe_b64decode(keys["public"]),
        auth_secret=urlsafe_b64decode(keys["secret"]),
        salt=salt,
    )
    return client, msg


@pytest.mark.parametrize("strip_key,strip_salt", [(False, False), (False, True), (True, True)])
def test_padded_and_unpadded_headers(envelope, strip_key, strip_salt):
    client, msg = envelope
    if strip_key:
        msg.app_data[0].value = msg.app_data[0].value.rstrip("=")
    if strip_salt:
        msg.app_data[1].value = msg.app_data[1].value.rstrip("=")
    client._handle_data_message(msg)
    client.callback.assert_called_once_with({"fixture": True}, "offline", None)


async def test_malformed_header_does_not_block_next_message(envelope, caplog):
    client, msg = envelope
    client._send_selective_ack = AsyncMock()
    salt = msg.app_data[1].value.rstrip("=")
    msg.app_data[1].value = "salt=invalid!private"
    await client._handle_message(msg)
    client.callback.assert_not_called()
    assert "invalid!private" not in caplog.text
    msg.persistent_id = "next"
    msg.app_data[1].value = salt + "; rs=4096"
    await client._handle_message(msg)
    client.callback.assert_called_once_with({"fixture": True}, "next", None)
    assert client._send_selective_ack.await_args_list == [call("offline"), call("next")]


def test_corrupt_body_still_fails_authentication(envelope):
    client, msg = envelope
    msg.raw_data = msg.raw_data[:-1] + bytes([msg.raw_data[-1] ^ 1])
    with pytest.raises(ECEException):
        client._handle_data_message(msg)
    client.callback.assert_not_called()
