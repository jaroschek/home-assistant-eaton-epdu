"""Preserve SNMP text and support Home Assistant's device registry."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pysnmp.proto.rfc1902 import ObjectName, OctetString

from custom_components.eaton_epdu import api as api_module
from custom_components.eaton_epdu.api import SnmpApi
from custom_components.eaton_epdu.const import (
    SNMP_OID_INPUTS_FEED_NAME,
    SNMP_OID_OUTLETS_CURRENT,
    SNMP_OID_OUTLETS_DESIGNATOR,
    SNMP_OID_OUTLETS_NAME,
    SNMP_OID_UNITS_DEVICE_NAME,
    SNMP_OID_UNITS_FIRMWARE_VERSION,
    SNMP_OID_UNITS_PART_NUMBER,
    SNMP_OID_UNITS_PRODUCT_NAME,
    SNMP_OID_UNITS_SERIAL_NUMBER,
)
from custom_components.eaton_epdu.coordinator import SnmpCoordinator
from custom_components.eaton_epdu.sensor import (
    SnmpInputCurrentSensorEntity,
    SnmpInputVAPhiSensorEntity,
    SnmpOutputVAPhiSensorEntity,
)
from custom_components.eaton_epdu.switch import SnmpSwitchEntity


async def test_text_oids() -> None:
    """Preserve numeric labels on any unit and still convert measurements."""
    api = SnmpApi(MagicMock())
    api._credentials = api._target = MagicMock()
    serial = SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", "0")
    version = SNMP_OID_UNITS_FIRMWARE_VERSION.replace("unit", "2")
    response = [
        (ObjectName(serial), OctetString("00123")),
        (ObjectName(version), OctetString("2.10")),
    ]
    with patch.object(
        api_module.hlapi, "get_cmd", AsyncMock(return_value=(None, 0, 0, response))
    ):
        assert await api.get([serial, version]) == {serial: "00123", version: "2.10"}

    roots = [
        oid.replace("unit", "2").removesuffix(".index")
        for oid in (
            SNMP_OID_OUTLETS_NAME,
            SNMP_OID_OUTLETS_DESIGNATOR,
            SNMP_OID_INPUTS_FEED_NAME,
            SNMP_OID_OUTLETS_CURRENT,
        )
    ]
    row = [(ObjectName(f"{oid}.1"), OctetString("002")) for oid in roots]
    with patch.object(
        api_module.hlapi, "bulk_cmd", AsyncMock(return_value=(None, 0, 0, row))
    ):
        [result] = await api.get_bulk(roots, 1)
        assert list(result.values()) == ["002", "002", "002", 2]


@pytest.mark.parametrize("name", [0, None])
async def test_numeric_device_fields(
    coordinator: SnmpCoordinator,
    entry: ConfigEntry,
    registries: tuple[dr.DeviceRegistry, er.EntityRegistry],
    caplog: pytest.LogCaptureFixture,
    name: int | None,
) -> None:
    """Register sensors and switches without numeric fields or mapping access."""
    devices, _ = registries
    coordinator.data = {
        SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", "1"): 123,
        SNMP_OID_UNITS_FIRMWARE_VERSION.replace("unit", "1"): 2.1,
        SNMP_OID_UNITS_DEVICE_NAME.replace("unit", "1"): name,
        SNMP_OID_UNITS_PRODUCT_NAME.replace("unit", "1"): 42,
        SNMP_OID_UNITS_PART_NUMBER.replace("unit", "1"): 23,
    }
    for entity in (
        SnmpInputCurrentSensorEntity(coordinator, "1", "1"),
        SnmpInputVAPhiSensorEntity(coordinator, "1", "1"),
        SnmpOutputVAPhiSensorEntity(coordinator, "1", "1", "1"),
        SnmpSwitchEntity(coordinator, "1", "1"),
    ):
        if hasattr(devices, "async_get_or_create_from_info"):
            device = devices.async_get_or_create_from_info(
                config_entry_id=entry.entry_id, device_info=entity.device_info
            )
        else:
            device = devices.async_get_or_create(
                config_entry_id=entry.entry_id, **entity.device_info
            )
        assert device.serial_number == "123"
        assert device.sw_version == "2.1"
        assert device.model == ("42" if name is None else "23 42")
        assert device.name == ("23" if name is None else "0")
        assert "None" not in entity.name
    assert "DeviceInfo[" not in caplog.text
