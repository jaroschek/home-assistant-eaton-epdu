"""Exercise ePDU chain discovery and upgrades using real Home Assistant registries."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components import eaton_epdu as integration
from custom_components.eaton_epdu.const import (
    DOMAIN,
    SNMP_OID_UNITS,
    SNMP_OID_UNITS_DEVICE_NAME,
    SNMP_OID_UNITS_SERIAL_NUMBER,
)
from custom_components.eaton_epdu.sensor import (
    SnmpInputCurrentSensorEntity,
    SnmpOutputVAPhiSensorEntity,
)
from custom_components.eaton_epdu.switch import SnmpSwitchEntity

Registries = tuple[dr.DeviceRegistry, er.EntityRegistry]


def register_device(
    registry: dr.DeviceRegistry, entry: ConfigEntry, info: dr.DeviceInfo
) -> dr.DeviceEntry:
    """Register metadata with the old and new Home Assistant APIs."""
    if hasattr(registry, "async_get_or_create_from_info"):
        return registry.async_get_or_create_from_info(
            config_entry_id=entry.entry_id, device_info=info
        )
    return registry.async_get_or_create(config_entry_id=entry.entry_id, **info)


async def setup_chain(
    hass: HomeAssistant, entry: ConfigEntry, serials: dict, label: str = "PDU"
) -> None:
    """Set up a chain with identical display names and no network traffic."""
    replies = [{SNMP_OID_UNITS: ",".join(serials)}]
    for unit, serial in serials.items():
        replies.append(
            {
                SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", unit): serial,
                SNMP_OID_UNITS_DEVICE_NAME.replace("unit", unit): label,
            }
        )
    with (
        patch.object(integration, "async_get_snmp_engine", AsyncMock()),
        patch.object(integration.SnmpApi, "setup", AsyncMock()),
        patch.object(integration.SnmpApi, "get", AsyncMock(side_effect=replies)),
        patch.object(hass.config_entries, "async_forward_entry_setups", AsyncMock()),
    ):
        assert await integration.async_setup_entry(hass, entry)


@pytest.mark.parametrize("serial", [None, "", " ", "duplicate"])
async def test_chain_identifiers(
    hass: HomeAssistant, entry: ConfigEntry, registries: Registries, serial: str | None
) -> None:
    """Keep distinct devices when units share a display name or a serial."""
    devices, _ = registries
    await setup_chain(hass, entry, {"0": serial, "1": serial, "2": "00123", "3": 0})
    expected = {
        "0": f"{entry.entry_id}_0",
        "1": f"{entry.entry_id}_1",
        "2": "00123",
        "3": "0",
    }
    for unit, identifier in expected.items():
        entity = SnmpSwitchEntity(entry.runtime_data, unit, "1")
        entry.runtime_data.data[SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", unit)] = (
            "changed"
        )
        assert entity.identifier == identifier
        register_device(devices, entry, entity.device_info)
    assert len(dr.async_entries_for_config_entry(devices, entry.entry_id)) == 4


@pytest.mark.parametrize("previous", ["", "old_name", "192.0.2.1_0", "123", "unit_A"])
async def test_upgrade_chain(
    hass: HomeAssistant, entry: ConfigEntry, registries: Registries, previous: str
) -> None:
    """Keep device links, customizations and entity IDs over two reloads."""
    devices, entities = registries
    old_entries = {}
    for unit, key in [("0", previous), ("1", "unit_B")]:
        device = register_device(
            devices, entry, dr.DeviceInfo(identifiers={(DOMAIN, key)}, name="PDU")
        )
        for domain, suffix in [
            ("sensor", f"3.3.1.4.{unit}.1.1"),
            ("sensor", f"6.1.1.6.{unit}.1_watts2"),
            ("switch", f"6.6.1.2.{unit}.1"),
        ]:
            old = entities.async_get_or_create(
                domain,
                DOMAIN,
                f"{DOMAIN}_{key}_1.3.6.1.4.1.534.6.6.7.{suffix}",
                config_entry=entry,
                device_id=device.id,
                suggested_object_id="my_pdu",
            )
            old_entries[unit, suffix] = entities.async_update_entity(
                old.entity_id, name="Custom"
            )

    for label in ["PDU", "Renamed"]:
        await setup_chain(
            hass, entry, {"1": None, "0": "00123" if previous == "123" else ""}, label
        )
        for unit in ["0", "1"]:
            coordinator = entry.runtime_data
            for suffix, entity in [
                (
                    f"3.3.1.4.{unit}.1.1",
                    SnmpInputCurrentSensorEntity(coordinator, unit, "1"),
                ),
                (
                    f"6.1.1.6.{unit}.1_watts2",
                    SnmpOutputVAPhiSensorEntity(coordinator, unit, "1", "1"),
                ),
                (f"6.6.1.2.{unit}.1", SnmpSwitchEntity(coordinator, unit, "1")),
            ]:
                old = old_entries[unit, suffix]
                current = register_device(devices, entry, entity.device_info)
                assert current.id == old.device_id
                assert (
                    entities.async_get_entity_id(old.domain, DOMAIN, entity.unique_id)
                    == old.entity_id
                )
                assert entities.async_get(old.entity_id).name == "Custom"
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "host": "192.0.2.2"}
        )
    assert len(er.async_entries_for_config_entry(entities, entry.entry_id)) == 6
    assert len(dr.async_entries_for_config_entry(devices, entry.entry_id)) == 2


async def test_split_legacy_device(
    hass: HomeAssistant, entry: ConfigEntry, registries: Registries
) -> None:
    """Split an old name collision without replacing registered switches."""
    devices, entities = registries
    device = register_device(
        devices, entry, dr.DeviceInfo(identifiers={(DOMAIN, "PDU")}, name="PDU")
    )
    old = {}
    for unit in ("0", "1"):
        old[unit] = entities.async_get_or_create(
            "switch",
            DOMAIN,
            f"{DOMAIN}_PDU_1.3.6.1.4.1.534.6.6.7.6.6.1.2.{unit}.1",
            config_entry=entry,
            device_id=device.id,
            suggested_object_id="existing_switch",
        )

    for _ in range(2):
        await setup_chain(hass, entry, {"1": None, "0": None})
        for unit in ("0", "1"):
            entity = SnmpSwitchEntity(entry.runtime_data, unit, "1")
            current = register_device(devices, entry, entity.device_info)
            result = entities.async_get_or_create(
                "switch",
                DOMAIN,
                entity.unique_id,
                config_entry=entry,
                device_id=current.id,
            )
            assert result.id == old[unit].id
            assert result.device_id == current.id
            assert (current.id == device.id) == (unit == "0")
    assert len(dr.async_entries_for_config_entry(devices, entry.entry_id)) == 2
