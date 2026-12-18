"""Tests for recoverable setup failures."""

from unittest.mock import AsyncMock, MagicMock, patch

from pysnmp.error import PySnmpError
import pytest

from custom_components import eaton_epdu as integration
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady


async def test_unresolved_host_retries(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Home Assistant must retry an entry whose hostname cannot be resolved."""
    with (
        patch.object(
            integration, "async_get_snmp_engine", AsyncMock(return_value=MagicMock())
        ),
        patch.object(
            integration.SnmpApi,
            "setup",
            AsyncMock(side_effect=PySnmpError("Unknown host")),
        ),
        pytest.raises(ConfigEntryNotReady, match="Unable to resolve SNMP host"),
    ):
        await integration.async_setup_entry(hass, entry)


async def test_cleanup_on_startup(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove obsolete and mirrored secrets before the first network request."""
    data = {
        **entry.data,
        "auth_key": "inactive",
        "version_write": "3",
        "username_write": "writer",
        "community_write": "unused",
        "priv_key_write": "old key",
    }
    hass.config_entries.async_update_entry(
        entry, data=data, options={**data, "other": 1}
    )
    with (
        patch.object(integration, "async_get_snmp_engine", AsyncMock()),
        patch.object(
            integration.SnmpApi, "setup", AsyncMock(side_effect=ConfigEntryNotReady)
        ),
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
        pytest.raises(ConfigEntryNotReady),
    ):
        await integration.async_setup_entry(hass, entry)
    reload.assert_not_called()
    assert entry.options == {"other": 1}
    assert entry.data["username_write"] == "writer"
    assert entry.data["community"] == "public"
    assert not {"auth_key", "community_write", "priv_key_write"} & entry.data.keys()
