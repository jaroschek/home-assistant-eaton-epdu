"""Regression tests for independent read/write options and reloads."""

from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.eaton_epdu.config_flow import (
    ConfigFlow,
    OptionsFlow,
    get_host_schema_config,
    get_host_schema_options,
)

HOST = {"host": "192.0.2.1", "port": 161, "version": "1", "version_write": "None"}
READ = {"community": "public"}
V3 = {
    "username": "reader",
    "auth_protocol": "sha",
    "auth_key": "test passphrase",
    "priv_protocol": "aes",
    "priv_key": "test privacy",
}
WRITE = {f"{key}_write": value for key, value in V3.items()} | {
    "username_write": "writer"
}


@pytest.mark.parametrize(
    ("settings", "expected"),
    [({}, 60), ({"update_interval": 5}, 5), ({"update_interval": 15}, 15)],
)
async def test_config_interval(
    hass: HomeAssistant, settings: dict, expected: int
) -> None:
    """Save whole seconds from the setup form, including its default."""
    flow = ConfigFlow()
    flow.hass = hass
    result = await flow.async_step_user()
    host = {"name": "Rack", "host": "192.0.2.1", "version": "1", **settings}
    result = await flow.async_step_host(result["data_schema"](host))
    result = await flow.async_step_v1(result["data_schema"]({"community": "public"}))
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert isinstance(result["data"]["update_interval"], int)
    assert result["data"]["update_interval"] == expected


@pytest.mark.parametrize("seconds", [-1, 0, 4, 5.5, 1e20, "invalid"])
def test_invalid_interval(seconds: float | str) -> None:
    """Both forms reject invalid intervals without rounding them."""
    host = {"host": "192.0.2.1", "version": "1", "update_interval": seconds}
    with pytest.raises(vol.Invalid) as setup_error:
        get_host_schema_config({})({"name": "Rack", **host})
    with pytest.raises(vol.Invalid) as options_error:
        get_host_schema_options({})(host)
    assert setup_error.value.path == options_error.value.path == ["update_interval"]


async def save_options(
    hass: HomeAssistant,
    entry: ConfigEntry,
    host: dict,
    read: dict,
    write: dict | None = None,
) -> None:
    """Apply schema defaults and finish the real options flow."""
    flow = OptionsFlow(entry)
    flow.hass = hass
    flow.handler = entry.entry_id
    result = await flow.async_step_init()
    result = await flow.async_step_host(result["data_schema"](host))
    for credentials in (read, write):
        if credentials is not None:
            submit = getattr(flow, "async_step_" + result["step_id"])
            result = await submit(result["data_schema"](credentials))
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.config_entries.options.async_finish_flow(flow, result)


@pytest.mark.parametrize(
    ("changes", "read", "write"),
    [
        ({"host": "192.0.2.2", "port": 1161}, READ, None),
        ({}, {"community": "changed"}, None),
        ({"update_interval": 15}, READ, None),
        ({"accurate_power": True}, READ, None),
        ({"version": "3"}, V3, None),
        ({"version_write": "3"}, READ, WRITE),
        ({"version": "3", "version_write": "1"}, V3, {"community_write": "private"}),
        ({"version": "3", "version_write": "3"}, V3, WRITE),
    ],
)
async def test_changed_settings_reload_once(
    hass: HomeAssistant,
    entry: ConfigEntry,
    changes: dict,
    read: dict,
    write: dict | None,
) -> None:
    """Real changes reload once, including switches and polling options."""
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        for _ in range(2):
            await save_options(hass, entry, HOST | changes, read, write)
            reload.assert_called_once_with(entry.entry_id)
            assert entry.data.items() >= (changes | read | (write or {})).items()
            assert not entry.options


@pytest.mark.parametrize("legacy", [False, True])
async def test_no_reload_for_defaults_or_cleanup(
    hass: HomeAssistant, entry: ConfigEntry, legacy: bool
) -> None:
    """The first unchanged save and removing mirrored options must not reload."""
    if legacy:
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, "version_write": "None", "community_write": "old"},
            options={**entry.data, "priv_key_write": "old", "other": 1},
        )
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await save_options(hass, entry, HOST, READ)
        reload.assert_not_called()
    assert entry.options == ({"other": 1} if legacy else {})
    assert "version_write" not in entry.data
    assert "community_write" not in entry.data


async def test_switch_versions_and_disable_profiles(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Drop stale credentials on each side without changing the other side."""
    both = HOST | {
        "version": "3",
        "version_write": "3",
        "update_interval": 10,
        "accurate_power": True,
    }
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await save_options(hass, entry, both, V3, WRITE)
        assert "community" not in entry.data
        await save_options(
            hass, entry, both, V3, WRITE | {"priv_protocol_write": "no priv"}
        )
        assert "priv_key_write" not in entry.data
        assert entry.data["priv_key"] == V3["priv_key"]
        await save_options(
            hass,
            entry,
            both,
            V3 | {"auth_protocol": "no auth", "priv_protocol": "no priv"},
            WRITE,
        )
        assert "auth_key" not in entry.data and "priv_key" not in entry.data
        assert entry.data.items() >= WRITE.items()
        await save_options(
            hass,
            entry,
            both | {"version": "1", "version_write": "1"},
            READ,
            {"community_write": "private"},
        )
        assert set(entry.data).isdisjoint(V3.keys() | WRITE.keys())
        await save_options(
            hass, entry, both | {"version": "1", "version_write": "None"}, READ
        )
        assert not any(key.endswith("_write") for key in entry.data)
        assert entry.data["update_interval"] == 10 and entry.data["accurate_power"]
        assert reload.call_count == 5
        assert not entry.options


async def test_config_omits_unused_credentials(hass: HomeAssistant) -> None:
    """Creation follows the same normalization as options and startup."""
    flow = ConfigFlow()
    flow.hass = hass
    await flow.async_step_user(HOST | {"version": "3", "name": "Rack"})
    result = await flow.async_step_v3(V3 | {"priv_protocol": "no priv"})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert "priv_key" not in result["data"]
    assert "version_write" not in result["data"]
    assert result["data"]["auth_key"] == V3["auth_key"]
