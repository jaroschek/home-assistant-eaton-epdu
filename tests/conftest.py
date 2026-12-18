"""Local Home Assistant fixtures for the Eaton regression tests."""

from collections.abc import AsyncGenerator
from pathlib import Path
from types import MappingProxyType
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.eaton_epdu.const import (
    SNMP_OID_UNITS_DEVICE_NAME,
    SNMP_OID_UNITS_SERIAL_NUMBER,
)
from custom_components.eaton_epdu.coordinator import SnmpCoordinator


@pytest.fixture
async def hass(tmp_path: Path) -> AsyncGenerator[HomeAssistant]:
    """Provide Home Assistant without starting integrations or writing config."""
    instance = HomeAssistant(str(tmp_path))
    instance.config_entries = ConfigEntries(instance, {})
    await instance.config_entries.async_initialize()
    with patch.object(instance.config_entries, "_async_schedule_save"):
        yield instance
        await instance.async_stop(force=True)


@pytest.fixture
def entry(hass: HomeAssistant) -> ConfigEntry:
    """Provide a registered SNMPv1 entry."""
    config_entry = ConfigEntry(
        domain="eaton_epdu",
        title="Eaton",
        data={"host": "192.0.2.1", "version": "1", "community": "public"},
        options={},
        source="user",
        state=ConfigEntryState.SETUP_IN_PROGRESS,
        version=1,
        minor_version=1,
        unique_id="test-device",
        discovery_keys=MappingProxyType({}),
        subentries_data=None,
    )
    hass.config_entries._entries[config_entry.entry_id] = config_entry
    return config_entry


@pytest.fixture
def coordinator(hass: HomeAssistant, entry: ConfigEntry) -> SnmpCoordinator:
    """Provide entity data independently of the coordinator implementation."""
    instance = MagicMock(spec=SnmpCoordinator)
    instance.hass = hass
    instance.config_entry = entry
    instance.last_update_success = True
    instance.unit_identifiers = {"1": "serial"}
    instance.data = {
        SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", "1"): "serial",
        SNMP_OID_UNITS_DEVICE_NAME.replace("unit", "1"): "PDU",
    }
    return instance


@pytest.fixture
async def registries(
    hass: HomeAssistant,
) -> tuple[dr.DeviceRegistry, er.EntityRegistry]:
    """Provide empty device and entity registries in an isolated instance."""
    dr.async_setup(hass)
    await dr.async_load(hass, load_empty=True)
    await er.async_load(hass, load_empty=True)
    return dr.async_get(hass), er.async_get(hass)
