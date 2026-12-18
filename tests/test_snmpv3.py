"""Validate independent SNMPv3 profiles before setup or saving either flow."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryError

from custom_components.eaton_epdu import api as api_module
from custom_components.eaton_epdu.api import AUTH_MAP, PRIV_MAP, SnmpApi
from custom_components.eaton_epdu.config_flow import ConfigFlow, OptionsFlow

V3 = {
    "username": "user",
    "auth_protocol": "sha",
    "auth_key": "test passphrase",
    "priv_protocol": "aes",
    "priv_key": "test privacy",
}


def profile(data: dict, write: bool) -> dict:
    """Return the input field names for the selected form."""
    return {f"{key}_write" if write else key: value for key, value in data.items()}


@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize(
    ("changes", "field", "error"),
    [
        ({"username": " "}, "username", "username_required"),
        ({"auth_key": ""}, "auth_key", "auth_key_required"),
        ({"priv_key": " "}, "priv_key", "priv_key_required"),
        ({"auth_protocol": "no auth"}, "auth_protocol", "privacy_requires_auth"),
    ],
)
@pytest.mark.parametrize("options", [False, True])
async def test_invalid_v3_form(
    hass: HomeAssistant,
    entry: ConfigEntry,
    write: bool,
    changes: dict,
    field: str,
    error: str,
    options: bool,
) -> None:
    """Let users correct invalid keys without saving either partial profile."""
    original = dict(entry.data)
    flow = OptionsFlow(entry) if options else ConfigFlow()
    flow.hass = hass
    if options:
        flow.handler = entry.entry_id
    host = {
        "name": "PDU",
        "host": "192.0.2.1",
        "version": "3",
        "version_write": "3" if write else "None",
    }
    result = await flow.async_step_host(host)
    if write:
        result = await flow.async_step_v3(result["data_schema"](V3))
    step = "v3_write" if write else "v3"
    assert result["step_id"] == step
    submit = getattr(flow, "async_step_" + step)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        result = await submit(result["data_schema"](profile(V3 | changes, write)))
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == step
        assert result["errors"] == profile({field: error}, write)
        assert entry.data == original and not entry.options
        reload.assert_not_called()
        result = await submit(result["data_schema"](profile(V3, write)))
        assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize(
    ("changes", "level"),
    [
        ({}, "authPriv"),
        ({"auth_protocol": "no auth", "priv_protocol": "no priv"}, "noAuthNoPriv"),
        ({"auth_protocol": "md5", "priv_protocol": "no priv"}, "authNoPriv"),
        ({"username": ""}, None),
        ({"username": " "}, None),
        ({"auth_protocol": "unknown"}, None),
        ({"auth_key": ""}, None),
        ({"priv_key": ""}, None),
        ({"auth_key": "", "priv_key": ""}, None),
        ({"priv_protocol": "unknown"}, None),
        ({"auth_protocol": "no auth"}, None),
    ],
)
async def test_saved_v3_profile(
    hass: HomeAssistant,
    entry: ConfigEntry,
    write: bool,
    changes: dict,
    level: str | None,
) -> None:
    """Missing or stale keys must not change the active security level."""
    api = SnmpApi(MagicMock())
    data = {**entry.data, **profile({"version": "3", **V3, **changes}, write)}
    hass.config_entries.async_update_entry(entry, data=data)
    with patch.object(
        api_module.hlapi.UdpTransportTarget, "create", AsyncMock()
    ) as create:
        if level is None:
            with pytest.raises(
                ConfigEntryError, match="SNMPv3 write" if write else "SNMPv3 read"
            ):
                await api.setup(entry)
            create.assert_not_awaited()
            return
        await api.setup(entry)
    credentials = api._credentials_write if write else api._credentials
    assert credentials.security_level == level
    if write:
        assert api._credentials.communityName == "public"


@pytest.mark.parametrize("write", [False, True])
async def test_v3_optional_keys(hass: HomeAssistant, write: bool) -> None:
    """No-auth users can omit both keys on read and write forms."""
    flow = ConfigFlow()
    flow.hass = hass
    result = await flow.async_step_host(
        {
            "name": "PDU",
            "host": "192.0.2.1",
            "version": "3",
            "version_write": "3" if write else "None",
        }
    )
    result = await flow.async_step_v3(result["data_schema"]({"username": "user"}))
    if write:
        result = await flow.async_step_v3_write(
            result["data_schema"]({"username_write": "writer"})
        )
    assert result["type"] == FlowResultType.CREATE_ENTRY


def test_epdu_protocol_choices() -> None:
    """Keep the full ePDU protocol selection independent of the UPS card."""
    assert set(AUTH_MAP) == {
        "no auth",
        "md5",
        "sha",
        "sha224",
        "sha256",
        "sha384",
        "sha512",
    }
    assert set(PRIV_MAP) == {
        "no priv",
        "des",
        "des3",
        "aes",
        "aes192",
        "aes256",
        "aesBlumenthal192",
        "aesBlumenthal256",
    }
