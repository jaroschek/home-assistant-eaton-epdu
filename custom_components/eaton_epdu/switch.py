"""Support for Eaton ePDU switches."""

from __future__ import annotations

import asyncio

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    SNMP_OID_OUTLETS_STATUS,
    SNMP_OID_OUTLETS_SWITCH_OFF,
    SNMP_OID_OUTLETS_SWITCH_ON,
    SNMP_OID_UNITS_OUTLET_COUNT,
)
from .coordinator import SnmpCoordinator
from .entity import SnmpEntity


def _outlet_state(value: object) -> bool | None:
    """Map off/on and pendingOff/pendingOn to the requested switch state."""
    if type(value) is not int or value not in (0, 1, 2, 3):
        return None
    return value in (1, 3)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Discover each outlet once, even if its first status arrives after setup."""
    coordinator: SnmpCoordinator = entry.runtime_data
    discovered: set[tuple[str, int]] = set()

    @callback
    def discover_switches() -> None:
        """Create switches only for known units with a confirmed outlet status."""
        if not coordinator.last_update_success:
            return
        switches: list[SwitchEntity] = []
        for unit in coordinator.get_units():
            if unit not in coordinator.unit_identifiers:
                continue
            count = coordinator.data.get(
                SNMP_OID_UNITS_OUTLET_COUNT.replace("unit", unit), 0
            )
            for index in range(1, count + 1):
                if (unit, index) in discovered:
                    continue
                oid = SNMP_OID_OUTLETS_STATUS.replace("unit", unit).replace(
                    "index", str(index)
                )
                if _outlet_state(coordinator.data.get(oid)) is None:
                    continue
                switches.append(SnmpSwitchEntity(coordinator, unit, str(index)))
                discovered.add((unit, index))
        if switches:
            async_add_entities(switches)

    discover_switches()
    entry.async_on_unload(coordinator.async_add_listener(discover_switches))


class SnmpSwitchEntity(SnmpEntity, SwitchEntity):
    """Representation of a Eaton ePDU outlet as a switch."""

    _name_suffix = "Switch"

    _value_oid = SNMP_OID_OUTLETS_STATUS

    def __init__(self, coordinator: SnmpCoordinator, unit: str, index: str) -> None:
        """Initialize a Eaton ePDU outlet switch."""
        super().__init__(coordinator, unit)
        self._value_oid = self._value_oid.replace("unit", unit).replace("index", index)
        device_name = self.device_name
        outlet_label = self.get_outlet_label(index)
        self._attr_name = f"{device_name} {outlet_label} {self._name_suffix}"
        self._attr_unique_id = f"{DOMAIN}_{self.identifier}_{self._value_oid}"

        self._oid_on = SNMP_OID_OUTLETS_SWITCH_ON.replace("unit", unit).replace(
            "index", index
        )
        self._oid_off = SNMP_OID_OUTLETS_SWITCH_OFF.replace("unit", unit).replace(
            "index", index
        )

    @property
    def is_on(self) -> bool | None:
        """Do not report an unrecognized status as a confirmed power-off."""
        return _outlet_state(self.coordinator.data.get(self._value_oid))

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return (
            super().available and self.coordinator.data.get(self._value_oid) is not None
        )

    async def async_turn_on(self, **kwargs):
        """Turn the switch on."""
        await self.coordinator.set_snmp_value(self._oid_on, 1, "Integer")
        await asyncio.sleep(2)
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs):
        """Turn the switch off."""
        await self.coordinator.set_snmp_value(self._oid_off, 1, "Integer")
        await asyncio.sleep(2)
        await self.coordinator.async_refresh()
