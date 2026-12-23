"""UI setup, class preferences, reconfiguration and credential recovery."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import InvalidAuth, NoData, ShahafClient, ShahafError
from .const import (
    CONF_CAMPUS_CODE,
    CONF_CLASS_ID,
    CONF_CLASS_NAME,
    CONF_DIRECT_PUSH,
    CONF_PREFERRED,
    CONF_REGISTRY_ID,
    CONF_SCAN_INTERVAL,
    CONF_SCHOOL_ID,
    CONF_SCHOOL_NAME,
    DAILY_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FIREBASE_CONFIG_FILE,
)
from .model import TZ, parse_week, sunday

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
SCHOOL_ID = vol.All(str, vol.Match(r"^\d{6}$"))


async def _direct_push_field(hass, options):
    """Allow disabling an existing subscription even if its config was removed."""
    enabled = options.get(CONF_DIRECT_PUSH, False)
    if enabled or await hass.async_add_executor_job(
        Path(hass.config.path(FIREBASE_CONFIG_FILE)).is_file
    ):
        return {vol.Required(CONF_DIRECT_PUSH, default=enabled): bool}
    return {}


def _select(choices):
    return SelectSelector(
        SelectSelectorConfig(
            options=[{"value": str(key), "label": name} for key, name in choices],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


class ShahafConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._data = {}
        self._client = None
        self._schools = []
        self._classes = []

    def _make_client(self, data):
        return ShahafClient(
            async_get_clientsession(self.hass),
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            data[CONF_SCHOOL_ID],
        )

    @property
    def _editing(self):
        if self.source == config_entries.SOURCE_RECONFIGURE:
            return self._get_reconfigure_entry()
        return None

    def _suggest(self, key, **scope):
        """Suggest only an unambiguous preference within the selected school."""
        editing = self._editing
        entries = [editing] if editing else self._async_current_entries()
        values = {
            str(entry.data[key])
            for entry in entries
            if (editing or entry.options.get(CONF_PREFERRED, True))
            and all(entry.data.get(k) == v for k, v in scope.items())
        }
        return {key: values.pop()} if len(values) == 1 else {}

    async def async_step_reconfigure(self, user_input=None):
        """Reuse the saved login unless the user supplies new credentials."""
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        entry = self._editing
        errors = {}
        if user_input is not None:
            username = user_input.get(CONF_USERNAME, "").strip()
            password = user_input.get(CONF_PASSWORD, "")
            if entry and not username and not password:
                username = entry.data[CONF_USERNAME]
                password = entry.data[CONF_PASSWORD]
            if not username or not password:
                errors["base"] = "credentials_required"
        if user_input is not None and not errors:
            data = {
                CONF_USERNAME: username,
                CONF_PASSWORD: password,
                CONF_SCHOOL_ID: str(user_input[CONF_SCHOOL_ID]).strip(),
            }
            self._client = self._make_client(data)
            try:
                await self._client.authenticate()
                self._schools = await self._client.schools()
                if not self._schools:
                    errors["base"] = "school_not_found"
                else:
                    self._data = data
                    return await self.async_step_campus()
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except (ShahafError, ValueError, TypeError, KeyError):
                errors["base"] = "cannot_connect"
        credential = vol.Optional if entry else vol.Required
        schema = vol.Schema(
            {
                vol.Required(CONF_SCHOOL_ID): SCHOOL_ID,
                credential(CONF_USERNAME): str,
                credential(CONF_PASSWORD): PASSWORD,
            }
        )
        return self.async_show_form(
            step_id="reconfigure" if entry else "user",
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {CONF_SCHOOL_ID: user_input[CONF_SCHOOL_ID]}
                if user_input is not None
                else self._suggest(CONF_SCHOOL_ID),
            ),
        )

    async def async_step_campus(self, user_input=None):
        errors = {}
        if user_input is not None:
            school = next(
                (s for s in self._schools if str(s["code"]) == str(user_input[CONF_CAMPUS_CODE])),
                None,
            )
            if school is None:
                errors["base"] = "school_not_found"
            else:
                try:
                    self._classes = await self._client.classes(int(school["code"]))
                    if not self._classes:
                        errors["base"] = "no_data"
                    else:
                        self._data.update(
                            {
                                CONF_CAMPUS_CODE: int(school["code"]),
                                CONF_SCHOOL_NAME: school["name"],
                            }
                        )
                        return await self.async_step_class()
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except NoData:
                    errors["base"] = "no_data"
                except (ShahafError, ValueError, TypeError, KeyError):
                    errors["base"] = "cannot_connect"
        suggested = self._suggest(CONF_CAMPUS_CODE, school_id=self._data[CONF_SCHOOL_ID])
        if suggested.get(CONF_CAMPUS_CODE) not in {str(s["code"]) for s in self._schools}:
            suggested = {}
        schema = vol.Schema(
            {vol.Required(CONF_CAMPUS_CODE): _select((s["code"], s["name"]) for s in self._schools)}
        )
        return self.async_show_form(
            step_id="campus",
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
        )

    async def async_step_class(self, user_input=None):
        entry = self._editing
        options = dict(entry.options) if entry else {}
        preferred = options.get(CONF_PREFERRED, True)
        label = entry.title if entry and entry.title != entry.data[CONF_CLASS_NAME] else ""
        errors = {}
        if user_input is not None:
            school_class = next(
                (c for c in self._classes if str(c["Id"]) == str(user_input[CONF_CLASS_ID])), None
            )
            if school_class is None:
                errors["base"] = "no_data"
            else:
                existing = await self.async_set_unique_id(
                    f"{self._data[CONF_SCHOOL_ID]}:{self._data[CONF_CAMPUS_CODE]}:{school_class['Id']}"
                )
                if existing is not entry:
                    self._abort_if_unique_id_configured()
                try:
                    week = sunday(datetime.now(TZ).date())
                    parse_week(
                        await self._client.timetable(
                            self._data[CONF_CAMPUS_CODE], int(school_class["Id"]), week
                        ),
                        week,
                    )
                    self._data.update(
                        {
                            CONF_CLASS_ID: int(school_class["Id"]),
                            CONF_CLASS_NAME: school_class["Name"],
                        }
                    )
                    title = user_input.get(CONF_NAME, label).strip() or school_class["Name"]
                    options[CONF_PREFERRED] = user_input.get(CONF_PREFERRED, preferred)
                    options[CONF_DIRECT_PUSH] = user_input.get(
                        CONF_DIRECT_PUSH, options.get(CONF_DIRECT_PUSH, False)
                    )
                    if entry:
                        # Keep device/entity IDs stable even if the old class is re-added.
                        self._data[CONF_REGISTRY_ID] = entry.data.get(
                            CONF_REGISTRY_ID, entry.unique_id
                        )
                        return self.async_update_reload_and_abort(
                            entry,
                            unique_id=self.unique_id,
                            title=title,
                            data_updates=self._data,
                            options=options,
                            reload_even_if_entry_is_unchanged=False,
                        )
                    self._data[CONF_REGISTRY_ID] = uuid4().hex
                    return self.async_create_entry(title=title, data=self._data, options=options)
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except NoData:
                    errors["base"] = "no_data"
                except (ShahafError, ValueError, TypeError, KeyError):
                    errors["base"] = "cannot_connect"
        suggested = {}
        if entry:
            suggested = self._suggest(
                CONF_CLASS_ID,
                school_id=self._data[CONF_SCHOOL_ID],
                campus_code=self._data[CONF_CAMPUS_CODE],
            )
            if suggested.get(CONF_CLASS_ID) not in {str(c["Id"]) for c in self._classes}:
                suggested = {}
            if label:
                suggested[CONF_NAME] = label
        schema = vol.Schema(
            {
                vol.Required(CONF_CLASS_ID): _select((c["Id"], c["Name"]) for c in self._classes),
                vol.Optional(CONF_NAME): str,
                vol.Required(CONF_PREFERRED, default=preferred): bool,
                **await _direct_push_field(self.hass, options),
            }
        )
        return self.async_show_form(
            step_id="class",
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or suggested),
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            client = self._make_client(data)
            try:
                await client.authenticate()
                schools = await client.schools()
                if not any(int(s["code"]) == entry.data[CONF_CAMPUS_CODE] for s in schools):
                    errors["base"] = "school_not_found"
                elif not any(
                    int(c["Id"]) == entry.data[CONF_CLASS_ID]
                    for c in await client.classes(entry.data[CONF_CAMPUS_CODE])
                ):
                    errors["base"] = "no_data"
                else:
                    week = sunday(datetime.now(TZ).date())
                    parse_week(
                        await client.timetable(data[CONF_CAMPUS_CODE], data[CONF_CLASS_ID], week),
                        week,
                    )
                    return self.async_update_reload_and_abort(entry, data_updates=user_input)
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except (ShahafError, ValueError, TypeError, KeyError):
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="reauth_confirm",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): PASSWORD,
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ShahafOptionsFlow()


class ShahafOptionsFlow(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="", data={**self.config_entry.options, **user_input}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PREFERRED,
                        default=self.config_entry.options.get(CONF_PREFERRED, True),
                    ): bool,
                    vol.Required(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=5, max=DAILY_SCAN_INTERVAL)),
                    **await _direct_push_field(self.hass, self.config_entry.options),
                }
            ),
        )
