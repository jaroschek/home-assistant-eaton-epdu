"""Tests for ePDU outlet availability, discovery and pending states."""

from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eaton_epdu.api import SnmpApi
from custom_components.eaton_epdu.const import (
    SNMP_OID_OUTLETS_DESIGNATOR,
    SNMP_OID_OUTLETS_STATUS,
    SNMP_OID_UNITS,
    SNMP_OID_UNITS_OUTLET_COUNT,
)
from custom_components.eaton_epdu.coordinator import SnmpCoordinator
from custom_components.eaton_epdu.switch import SnmpSwitchEntity, async_setup_entry


@pytest.mark.parametrize(
    ("value", "last_update_success", "available", "is_on"),
    [
        pytest.param(0, True, True, False, id="off"),
        pytest.param(1, True, True, True, id="on"),
        pytest.param(2, True, True, False, id="pending-off"),
        pytest.param(3, True, True, True, id="pending-on"),
        pytest.param(1, False, False, True, id="failed-refresh"),
        pytest.param(None, True, False, None, id="missing-status"),
        pytest.param(99, True, True, None, id="invalid-status"),
        pytest.param(-1, True, True, None, id="negative"),
        pytest.param("1", True, True, None, id="string"),
        pytest.param(True, True, True, None, id="boolean"),
        pytest.param(0.0, True, True, None, id="float"),
    ],
)
async def test_switch_availability(
    coordinator: SnmpCoordinator,
    value: object,
    last_update_success: bool,
    available: bool,
    is_on: bool | None,
) -> None:
    """Outlet switches must respect failures without changing pending states."""
    coordinator.data[
        SNMP_OID_OUTLETS_STATUS.replace("unit", "1").replace("index", "1")
    ] = value
    coordinator.last_update_success = last_update_success
    switch = SnmpSwitchEntity(coordinator, "1", "1")
    assert switch.available is available
    assert switch.is_on is is_on
    if is_on is None:
        assert switch.state is None


async def test_late_switch_discovery(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Discover valid states once per unit and outlet across gaps and failures."""
    coord = entry.runtime_data = SnmpCoordinator(hass, entry, MagicMock(spec=SnmpApi))
    coord.unit_identifiers = {"1": "first", "2": "second"}
    first = SNMP_OID_OUTLETS_STATUS.replace("unit", "1").replace("index", "1")
    second = SNMP_OID_OUTLETS_STATUS.replace("unit", "2").replace("index", "1")
    label = SNMP_OID_OUTLETS_DESIGNATOR.replace("unit", "2").replace("index", "1")
    layout = {
        SNMP_OID_UNITS: "1,2",
        SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", "1"): 1,
        SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", "2"): 1,
        label: "002",
    }
    coord.async_set_updated_data({**layout, first: 0})
    added = []
    await async_setup_entry(hass, entry, added.extend)
    assert [switch.is_on for switch in added] == [False]

    coord.async_set_updated_data({**layout, first: 1, second: 99})
    assert len(added) == 1
    coord.async_set_updated_data({**layout, first: 1, second: 3})
    assert [switch.is_on for switch in added] == [True, True]
    assert added[1].unique_id == f"eaton_epdu_second_{second}"
    assert "Outlet 002" in added[1].name

    coord.async_set_updated_data(layout)
    assert not any(switch.available for switch in added)
    coord.async_set_updated_data({**layout, first: 2, second: 0})
    assert [switch.is_on for switch in added] == [False, False]
    await entry._async_process_on_unload(hass)


async def test_discovery_lifecycle(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Skip failed refreshes and stop looking for missing switches on unload."""
    coord = entry.runtime_data = SnmpCoordinator(hass, entry, MagicMock(spec=SnmpApi))
    coord.unit_identifiers = {"1": "first"}
    status = SNMP_OID_OUTLETS_STATUS.replace("unit", "1").replace("index", "1")
    data = {
        SNMP_OID_UNITS: 1,
        SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", "1"): 1,
        status: 1,
    }
    coord.async_set_updated_data(data)
    coord.last_update_success = False
    added = []
    await async_setup_entry(hass, entry, added.extend)
    assert not added
    await entry._async_process_on_unload(hass)
    coord.async_set_updated_data(data)
    assert not added


async def test_late_status_with_cached_label(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Keep the original port label when the first usable status arrives later."""
    api = MagicMock(spec=SnmpApi)
    coord = entry.runtime_data = SnmpCoordinator(hass, entry, api)
    coord.unit_identifiers = {"1": "first"}
    status = SNMP_OID_OUTLETS_STATUS.replace("unit", "1").replace("index", "1")
    label = SNMP_OID_OUTLETS_DESIGNATOR.replace("unit", "1").replace("index", "1")
    counts = {SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", "1"): 1}
    topology = {SNMP_OID_UNITS: 1, **counts}
    api.get.side_effect = [
        {SNMP_OID_UNITS: 1},
        counts,
        topology.copy(),
        topology.copy(),
    ]
    api.get_bulk.side_effect = [[{label: "007"}], [{status: 0}], [{status: 1}]]

    await coord.async_refresh()
    added = []
    await async_setup_entry(hass, entry, added.extend)
    assert not added
    await coord.async_refresh()
    assert len(added) == 1
    assert added[0].is_on is False
    assert "Outlet 007" in added[0].name
    await coord.async_refresh()
    assert len(added) == 1
    assert added[0].is_on is True
    await entry._async_process_on_unload(hass)
