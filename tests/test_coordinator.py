"""Tests for publishing complete SNMP refreshes."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from pysnmp.error import PySnmpError

from custom_components.eaton_epdu.api import SnmpApi
from custom_components.eaton_epdu.const import (
    SNMP_OID_INPUTS_FEED_NAME,
    SNMP_OID_INPUTS_VOLTAGE,
    SNMP_OID_OUTLETS_DESIGNATOR,
    SNMP_OID_OUTLETS_NAME,
    SNMP_OID_OUTLETS_STATUS,
    SNMP_OID_OUTLETS_WATTS,
    SNMP_OID_UNITS,
    SNMP_OID_UNITS_DEVICE_NAME,
    SNMP_OID_UNITS_FIRMWARE_VERSION,
    SNMP_OID_UNITS_INPUT_COUNT,
    SNMP_OID_UNITS_OUTLET_COUNT,
    SNMP_OID_UNITS_PART_NUMBER,
    SNMP_OID_UNITS_PRODUCT_NAME,
    SNMP_OID_UNITS_SERIAL_NUMBER,
)
from custom_components.eaton_epdu.coordinator import SnmpCoordinator

BASE_REPLIES = [
    {SNMP_OID_UNITS: 1},
    {
        SNMP_OID_UNITS_INPUT_COUNT.replace("unit", "1"): 1,
        SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", "1"): 1,
    },
]


@pytest.fixture
def snmp_api() -> MagicMock:
    """Provide a mocked SNMP API."""
    return MagicMock(spec=SnmpApi)


@pytest.fixture
def coordinator(
    hass: HomeAssistant, entry: ConfigEntry, snmp_api: MagicMock
) -> SnmpCoordinator:
    """Provide a coordinator with its config entry explicitly set."""
    return SnmpCoordinator(hass, entry, snmp_api)


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({}, 60),
        ({"update_interval": 0}, 60),
        ({"update_interval": 3}, 5),
        ({"update_interval": 10**20}, 60),
        ({"update_interval": 15}, 15),
    ],
)
async def test_polling_interval(
    hass: HomeAssistant,
    entry: ConfigEntry,
    snmp_api: MagicMock,
    settings: dict,
    expected: int,
) -> None:
    """Use the entry's interval without disabling polling on old entries."""
    hass.config_entries.async_update_entry(entry, data={**entry.data, **settings})
    coordinator = SnmpCoordinator(hass, entry, snmp_api)
    assert coordinator.update_interval == timedelta(seconds=expected)


async def test_refresh_drops_missing_readings(
    coordinator: SnmpCoordinator, snmp_api: MagicMock
) -> None:
    """Values missing from a successful refresh must not retain stale readings."""
    snmp_api.get.side_effect = [dict(reply) for _ in range(2) for reply in BASE_REPLIES]
    snmp_api.get_bulk.side_effect = [[{"input": 230}], [{"output": 240}], [], []]
    await coordinator.async_refresh()
    previous = coordinator.data
    assert previous["input"] == 230
    assert previous["output"] == 240

    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert "input" not in coordinator.data
    assert "output" not in coordinator.data
    assert previous["input"] == 230


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(RuntimeError("Timeout"), id="snmp-error"),
        pytest.param(PySnmpError("Transport failed"), id="transport-error"),
    ],
)
async def test_failed_refresh_preserves_previous_data(
    coordinator: SnmpCoordinator, snmp_api: MagicMock, error: Exception
) -> None:
    """A failed table read must not publish part of a refresh."""
    snmp_api.get.side_effect = [
        *[dict(reply) for reply in BASE_REPLIES],
        *[dict(reply) | {"new": 99} for reply in BASE_REPLIES],
    ]
    snmp_api.get_bulk.side_effect = [[{"input": 230}], [{"output": 240}], error]
    await coordinator.async_refresh()
    previous = dict(coordinator.data)
    await coordinator.async_refresh()

    assert not coordinator.last_update_success
    assert coordinator.data == previous
    assert "new" not in coordinator.data


async def test_config_entry_set(
    coordinator: SnmpCoordinator, entry: ConfigEntry
) -> None:
    """Entity metadata must have access to the config entry outside setup."""
    assert coordinator.config_entry is entry


def _oid(template: str, unit: str = "1", index: str = "1") -> str:
    """Return one indexed input, outlet or device OID."""
    return template.replace("unit", unit).replace("index", index)


@pytest.fixture
def readings(snmp_api: MagicMock) -> dict:
    """Return only the values requested by the integration on each poll."""
    data = {
        SNMP_OID_UNITS: 1,
        _oid(SNMP_OID_UNITS_INPUT_COUNT): 1,
        _oid(SNMP_OID_UNITS_OUTLET_COUNT): 1,
        _oid(SNMP_OID_UNITS_PRODUCT_NAME): "ePDU",
        _oid(SNMP_OID_UNITS_PART_NUMBER): "EMAB22",
        _oid(SNMP_OID_UNITS_SERIAL_NUMBER): "00123",
        _oid(SNMP_OID_UNITS_FIRMWARE_VERSION): "06.00.0003",
        _oid(SNMP_OID_UNITS_DEVICE_NAME): "Rack",
        _oid(SNMP_OID_INPUTS_FEED_NAME): "Main",
        _oid(SNMP_OID_INPUTS_VOLTAGE): 230000,
        _oid(SNMP_OID_OUTLETS_NAME): "Server",
        _oid(SNMP_OID_OUTLETS_DESIGNATOR): "001",
        _oid(SNMP_OID_OUTLETS_STATUS): 1,
        _oid(SNMP_OID_OUTLETS_WATTS): 150,
    }

    def get(oids):
        return {oid: data[oid] for oid in oids if oid in data}

    def get_bulk(roots, count):
        return [get(f"{root}{i}" for root in roots) for i in range(1, count + 1)]

    snmp_api.get.side_effect = get
    snmp_api.get_bulk.side_effect = get_bulk
    return data


async def test_cached_labels_and_live_measurements(
    coordinator: SnmpCoordinator, snmp_api: MagicMock, readings: dict
) -> None:
    """Only identification and label columns may be omitted on a warm poll."""
    await coordinator.async_refresh()
    assert coordinator.data == readings
    previous = coordinator.data
    del readings[_oid(SNMP_OID_INPUTS_VOLTAGE)]
    readings[_oid(SNMP_OID_OUTLETS_STATUS)] = 0
    readings[_oid(SNMP_OID_OUTLETS_WATTS)] = 0
    await coordinator.async_refresh()
    assert coordinator.data == readings
    assert previous[_oid(SNMP_OID_OUTLETS_WATTS)] == 150
    assert snmp_api.get.await_count == 3
    assert snmp_api.get.await_args.args[0] == [
        SNMP_OID_UNITS,
        _oid(SNMP_OID_UNITS_INPUT_COUNT),
        _oid(SNMP_OID_UNITS_OUTLET_COUNT),
    ]
    assert [len(call.args[0]) for call in snmp_api.get_bulk.await_args_list] == [
        6,
        7,
        5,
        5,
    ]
    del readings[_oid(SNMP_OID_OUTLETS_STATUS)]
    await coordinator.async_refresh()
    assert _oid(SNMP_OID_OUTLETS_STATUS) not in coordinator.data


async def test_metadata_expiry(coordinator: SnmpCoordinator, readings: dict) -> None:
    """Poll frequency must not postpone expiry or keep deleted labels forever."""
    with patch("custom_components.eaton_epdu.coordinator.monotonic") as clock:
        clock.return_value = 10
        await coordinator.async_refresh()
        readings[_oid(SNMP_OID_UNITS_DEVICE_NAME)] = "Renamed"
        del readings[_oid(SNMP_OID_OUTLETS_DESIGNATOR)]
        clock.return_value = 609
        await coordinator.async_refresh()
        assert coordinator.data[_oid(SNMP_OID_UNITS_DEVICE_NAME)] == "Rack"
        assert coordinator.data[_oid(SNMP_OID_OUTLETS_DESIGNATOR)] == "001"
        clock.return_value = 610
        await coordinator.async_refresh()
        assert coordinator.data == readings


async def test_chain_and_count_changes(
    coordinator: SnmpCoordinator, readings: dict
) -> None:
    """Rebuild the snapshot when units join, leave or change outlet counts."""
    await coordinator.async_refresh()
    readings[SNMP_OID_UNITS] = "1,2"
    readings[_oid(SNMP_OID_UNITS_INPUT_COUNT, "2")] = 0
    readings[_oid(SNMP_OID_UNITS_OUTLET_COUNT, "2")] = 1
    readings[_oid(SNMP_OID_OUTLETS_NAME, "2")] = "Switch"
    readings[_oid(SNMP_OID_OUTLETS_STATUS, "2")] = 0
    await coordinator.async_refresh()
    assert coordinator.data == readings
    readings[_oid(SNMP_OID_UNITS_OUTLET_COUNT, "2")] = 2
    readings[_oid(SNMP_OID_OUTLETS_NAME, "2", "2")] = "Server 2"
    await coordinator.async_refresh()
    assert coordinator.data == readings
    readings[SNMP_OID_UNITS] = 2
    await coordinator.async_refresh()
    assert _oid(SNMP_OID_UNITS_OUTLET_COUNT) not in coordinator.data
    assert _oid(SNMP_OID_OUTLETS_NAME) not in coordinator.data
    assert coordinator.data[_oid(SNMP_OID_OUTLETS_NAME, "2", "2")] == "Server 2"


async def test_refresh_metadata_after_failure(
    coordinator: SnmpCoordinator, snmp_api: MagicMock, readings: dict
) -> None:
    """Discard a partial refresh and recheck all metadata on recovery."""
    await coordinator.async_refresh()
    previous = dict(coordinator.data)
    readings[_oid(SNMP_OID_UNITS_DEVICE_NAME)] = "Renamed"
    with patch.object(snmp_api, "get_bulk", side_effect=PySnmpError("timeout")):
        await coordinator.async_refresh()
    assert not coordinator.last_update_success
    assert coordinator.data == previous
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data == readings
