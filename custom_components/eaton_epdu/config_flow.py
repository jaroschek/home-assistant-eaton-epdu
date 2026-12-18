"""Config flow for Eaton ePDU integration."""

from __future__ import annotations

from typing import Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.typing import ConfigType
from voluptuous.schema_builder import Schema

from .const import (
    ATTR_ACCURATE_POWER,
    ATTR_COMMUNITY,
    ATTR_COMMUNITY_WRITE,
    ATTR_HOST,
    ATTR_NAME,
    ATTR_PORT,
    ATTR_UPDATE_INTERVAL,
    ATTR_VERSION,
    ATTR_VERSION_WRITE,
    DOMAIN,
    SNMP_PORT_DEFAULT,
    UPDATE_INTERVAL_MAX,
    UPDATE_INTERVAL_MIN,
    AuthProtocol,
    PrivProtocol,
    SnmpVersion,
    SnmpVersionWrite,
)
from .settings import (
    READ,
    WRITE,
    CredentialFields,
    connection_data,
    entry_options,
    update_interval,
    v3_errors,
)


class _UpdateIntervalSelector(NumberSelector):
    """Require whole seconds even when the number box accepts typed decimals."""

    def __call__(self, data: Any) -> int:
        """Validate the interval without rounding or truncating the input."""
        seconds = super().__call__(data)
        if not seconds.is_integer():
            raise vol.Invalid("Enter a whole number of seconds")
        return int(seconds)


_UPDATE_INTERVAL_SELECTOR = _UpdateIntervalSelector(
    NumberSelectorConfig(
        min=UPDATE_INTERVAL_MIN,
        max=UPDATE_INTERVAL_MAX,
        step=1,
        mode=NumberSelectorMode.BOX,
        unit_of_measurement=UnitOfTime.SECONDS,
    )
)


def get_host_schema_config(data: ConfigType) -> Schema:
    """Return the host schema for config flow."""
    return vol.Schema(
        {
            vol.Required(ATTR_NAME, default=data.get(ATTR_NAME)): cv.string,
            vol.Required(ATTR_HOST, default=data.get(ATTR_HOST)): cv.string,
            vol.Required(
                ATTR_PORT, default=data.get(ATTR_PORT, SNMP_PORT_DEFAULT)
            ): cv.port,
            vol.Required(
                ATTR_UPDATE_INTERVAL, default=update_interval(data)
            ): _UPDATE_INTERVAL_SELECTOR,
            vol.Required(
                ATTR_ACCURATE_POWER, default=data.get(ATTR_ACCURATE_POWER, False)
            ): bool,
            vol.Required(
                ATTR_VERSION, default=data.get(ATTR_VERSION) or SnmpVersion.V1
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in SnmpVersion],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                ATTR_VERSION_WRITE,
                default=data.get(ATTR_VERSION_WRITE) or SnmpVersionWrite.NO_Version,
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in SnmpVersionWrite],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


def get_host_schema_options(data: ConfigType) -> Schema:
    """Return the host schema for options flow."""
    return vol.Schema(
        {
            vol.Required(ATTR_HOST, default=data.get(ATTR_HOST)): cv.string,
            vol.Required(
                ATTR_PORT, default=data.get(ATTR_PORT, SNMP_PORT_DEFAULT)
            ): cv.port,
            vol.Required(
                ATTR_UPDATE_INTERVAL, default=update_interval(data)
            ): _UPDATE_INTERVAL_SELECTOR,
            vol.Required(
                ATTR_ACCURATE_POWER, default=data.get(ATTR_ACCURATE_POWER, False)
            ): bool,
            vol.Required(
                ATTR_VERSION, default=data.get(ATTR_VERSION) or SnmpVersion.V1
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in SnmpVersion],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                ATTR_VERSION_WRITE,
                default=data.get(ATTR_VERSION_WRITE) or SnmpVersionWrite.NO_Version,
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in SnmpVersionWrite],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


def get_v1_schema(data: ConfigType) -> Schema:
    """Return the v1 schema."""
    return vol.Schema(
        {
            vol.Required(ATTR_COMMUNITY, default=data.get(ATTR_COMMUNITY)): cv.string,
        }
    )


def get_v1_schema_write(data: ConfigType) -> Schema:
    """Return the v1 schema."""
    return vol.Schema(
        {
            vol.Required(
                ATTR_COMMUNITY_WRITE, default=data.get(ATTR_COMMUNITY_WRITE)
            ): cv.string,
        }
    )


def get_v3_schema(data: ConfigType, fields: CredentialFields = READ) -> Schema:
    """Return the v3 schema."""
    return vol.Schema(
        {
            vol.Required(fields.username, default=data.get(fields.username)): cv.string,
            vol.Required(
                fields.auth_protocol,
                default=data.get(fields.auth_protocol) or AuthProtocol.NO_AUTH,
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in AuthProtocol],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                fields.auth_key, default=data.get(fields.auth_key) or ""
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Required(
                fields.priv_protocol,
                default=data.get(fields.priv_protocol) or PrivProtocol.NO_PRIV,
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[e.value for e in PrivProtocol],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                fields.priv_key, default=data.get(fields.priv_key) or ""
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Eaton ePDU."""

    VERSION = 1

    def __init__(self) -> None:
        """Init the ConfigFlow."""
        self.data: ConfigType = {}

    async def async_step_user(self, user_input: ConfigType | None = None) -> FlowResult:
        """Handle the initial step."""
        return await self.async_step_host(host_input=user_input)

    async def async_step_host(self, host_input: ConfigType | None = None) -> FlowResult:
        """Handle the host step."""
        if host_input is not None:
            self.data = dict(host_input)

            if host_input[ATTR_VERSION] == SnmpVersion.V1:
                return await self.async_step_v1()

            if host_input[ATTR_VERSION] == SnmpVersion.V3:
                return await self.async_step_v3()

        return self.async_show_form(
            step_id="host", data_schema=get_host_schema_config(data=self.data)
        )

    async def async_step_v1(self, v1_input: ConfigType | None = None) -> FlowResult:
        """Handle the v1 step."""
        if v1_input is None:
            return self.async_show_form(
                step_id="v1", data_schema=get_v1_schema(self.data)
            )

        self.data.update(v1_input)

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V1:
            return await self.async_step_v1_write()

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V3:
            return await self.async_step_v3_write()

        return self.async_create_entry(
            title=self.data[ATTR_NAME], data=connection_data(self.data)
        )

    async def async_step_v1_write(
        self, v1_input: ConfigType | None = None
    ) -> FlowResult:
        """Handle the v1 write step."""
        if v1_input is None:
            return self.async_show_form(
                step_id="v1_write", data_schema=get_v1_schema_write(self.data)
            )

        self.data.update(v1_input)

        return self.async_create_entry(
            title=self.data[ATTR_NAME], data=connection_data(self.data)
        )

    async def async_step_v3(self, v3_input: ConfigType | None = None) -> FlowResult:
        """Handle the v3 step."""
        errors = v3_errors(v3_input, READ) if v3_input is not None else {}
        if v3_input is None or errors:
            return self.async_show_form(
                step_id="v3",
                data_schema=get_v3_schema({**self.data, **(v3_input or {})}, READ),
                errors=errors,
            )

        self.data.update(v3_input)

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V1:
            return await self.async_step_v1_write()

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V3:
            return await self.async_step_v3_write()

        return self.async_create_entry(
            title=self.data[ATTR_NAME], data=connection_data(self.data)
        )

    async def async_step_v3_write(
        self, v3_input: ConfigType | None = None
    ) -> FlowResult:
        """Handle the v3 write step."""
        errors = v3_errors(v3_input, WRITE) if v3_input is not None else {}
        if v3_input is None or errors:
            return self.async_show_form(
                step_id="v3_write",
                data_schema=get_v3_schema({**self.data, **(v3_input or {})}, WRITE),
                errors=errors,
            )

        self.data.update(v3_input)

        return self.async_create_entry(
            title=self.data[ATTR_NAME], data=connection_data(self.data)
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> OptionsFlow:
        """Options callback for Eaton ePDU."""
        return OptionsFlow(config_entry)


class OptionsFlow(config_entries.OptionsFlow):
    """Handle a options flow for Eaton ePDU."""

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize Eaton ePDU options flow."""
        self.data = connection_data(entry.data)

    async def async_step_init(self, user_input: ConfigType | None = None) -> FlowResult:
        """Manage the options."""
        return await self.async_step_host(host_input=user_input)

    async def async_step_host(self, host_input: ConfigType | None = None) -> FlowResult:
        """Handle the host step."""
        if host_input is not None:
            self.data.update(host_input)

            if host_input[ATTR_VERSION] == SnmpVersion.V1:
                return await self.async_step_v1()

            if host_input[ATTR_VERSION] == SnmpVersion.V3:
                return await self.async_step_v3()

        return self.async_show_form(
            step_id="host", data_schema=get_host_schema_options(data=self.data)
        )

    async def async_step_v1(self, v1_input: ConfigType | None = None) -> FlowResult:
        """Handle the v1 step."""
        if v1_input is None:
            return self.async_show_form(
                step_id="v1", data_schema=get_v1_schema(self.data)
            )

        self.data.update(v1_input)

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V1:
            return await self.async_step_v1_write()

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V3:
            return await self.async_step_v3_write()

        return self._save_settings()

    async def async_step_v1_write(
        self, v1_input: ConfigType | None = None
    ) -> FlowResult:
        """Handle the v1 write step."""
        if v1_input is None:
            return self.async_show_form(
                step_id="v1_write", data_schema=get_v1_schema_write(self.data)
            )

        self.data.update(v1_input)

        return self._save_settings()

    async def async_step_v3(self, v3_input: ConfigType | None = None) -> FlowResult:
        """Handle the v3 step."""
        errors = v3_errors(v3_input, READ) if v3_input is not None else {}
        if v3_input is None or errors:
            return self.async_show_form(
                step_id="v3",
                data_schema=get_v3_schema({**self.data, **(v3_input or {})}, READ),
                errors=errors,
            )

        self.data.update(v3_input)

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V1:
            return await self.async_step_v1_write()

        if self.data.get(ATTR_VERSION_WRITE) == SnmpVersion.V3:
            return await self.async_step_v3_write()

        return self._save_settings()

    async def async_step_v3_write(
        self, v3_input: ConfigType | None = None
    ) -> FlowResult:
        """Handle the v3 write step."""
        errors = v3_errors(v3_input, WRITE) if v3_input is not None else {}
        if v3_input is None or errors:
            return self.async_show_form(
                step_id="v3_write",
                data_schema=get_v3_schema({**self.data, **(v3_input or {})}, WRITE),
                errors=errors,
            )

        self.data.update(v3_input)

        return self._save_settings()

    @callback
    def _save_settings(self) -> FlowResult:
        """Save profiles only in entry data and reload on effective changes."""
        entry = self.config_entry
        data = connection_data(self.data)
        changed = data != connection_data(entry.data)
        self.hass.config_entries.async_update_entry(entry, data=data)
        if changed:
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_create_entry(title="", data=entry_options(entry.options))


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""
