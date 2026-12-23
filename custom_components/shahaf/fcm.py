"""Handle Web Push header variants for Shahaf's firebase-messaging 0.4.5 client."""

from base64 import b64decode

from firebase_messaging import FcmPushClient

_PARAMETERS = {"crypto-key": "dh", "encryption": "salt"}


class _InvalidHeader(ValueError):
    """A Web Push header is missing or malformed."""


class ShahafFcmPushClient(FcmPushClient):
    """Keep the upstream authentication, decryption and callback path intact."""

    def _app_data_by_key(self, p, key, do_not_raise=False):
        if key not in _PARAMETERS:
            return super()._app_data_by_key(p, key, do_not_raise)

        # The library slices off "dh=" and "salt=" and expects padded Base64.
        # Web Push can omit padding and include other parameters such as rs.
        header = super()._app_data_by_key(p, key, do_not_raise=True)
        parameter = _PARAMETERS[key]
        for part in header.split(";"):
            name, _, value = part.strip().partition("=")
            if name != parameter:
                continue
            value += "=" * (-len(value) % 4)
            try:
                decoded = b64decode(value, altchars=b"-_", validate=True)
            except ValueError:
                raise _InvalidHeader from None
            if not decoded or (parameter == "salt" and len(decoded) != 16):
                raise _InvalidHeader
            return f"{parameter}={value}"
        raise _InvalidHeader

    def _handle_data_message(self, msg):
        try:
            super()._handle_data_message(msg)
        except _InvalidHeader:
            # Let FCM acknowledge this unusable packet instead of reconnecting
            # and receiving it again ahead of all following notifications.
            self._log_warn_with_limit("Ignored a malformed Shahaf Web Push header")
