"""SNMP engine isolation and transport lifetime for multi-integration setups."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.snmp.util import async_get_snmp_engine
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from custom_components import eaton_epdu as integration


@pytest.mark.parametrize(
    "profile",
    [
        {"version": "3", "username": "shared"},
        {"version_write": "3", "username_write": "shared"},
    ],
)
async def test_entry_engine_isolation(
    hass: HomeAssistant, entry: ConfigEntry, profile: dict
) -> None:
    """A v3 read or write user must never replace a user on the HA engine."""
    shared = await async_get_snmp_engine(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, **profile})
    engine = await integration._async_entry_engine(hass, entry)
    assert engine is not shared
    assert engine.cache["mibViewController"].mibBuilder is engine.get_mib_builder()
    with (
        patch.object(engine, "close_dispatcher") as close,
        patch.object(shared, "close_dispatcher") as close_shared,
    ):
        await entry._async_process_on_unload(hass)
        close.assert_called_once_with()
        close_shared.assert_not_called()
        assert await async_get_snmp_engine(hass) is shared


async def test_v1_uses_shared_engine(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """An entry that only uses community credentials needs no private engine."""
    shared = await async_get_snmp_engine(hass)
    assert await integration._async_entry_engine(hass, entry) is shared


@pytest.mark.parametrize("unload", [True, False])
async def test_transport_cleanup(
    hass: HomeAssistant, entry: ConfigEntry, unload: bool
) -> None:
    """Clean up on shutdown or earlier setup failure without a second close."""
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "version_write": "3", "username_write": "writer"}
    )
    engine = MagicMock()
    with (
        patch.object(integration, "_create_snmp_engine", return_value=engine),
        patch.object(
            integration.SnmpApi, "setup", AsyncMock(side_effect=ConfigEntryNotReady)
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await integration.async_setup_entry(hass, entry)

    if unload:
        await entry._async_process_on_unload(hass)
        engine.close_dispatcher.assert_called_once_with()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    engine.close_dispatcher.assert_called_once_with()
