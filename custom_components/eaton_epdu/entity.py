"""Definition of base Eaton ePDU Entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_HOST,
    DOMAIN,
    MANUFACTURER,
    SNMP_OID_OUTLETS_DESIGNATOR,
    SNMP_OID_OUTLETS_NAME,
    SNMP_OID_UNITS_DEVICE_NAME,
    SNMP_OID_UNITS_FIRMWARE_VERSION,
    SNMP_OID_UNITS_PART_NUMBER,
    SNMP_OID_UNITS_PRODUCT_NAME,
    SNMP_OID_UNITS_SERIAL_NUMBER,
)
from .coordinator import SnmpCoordinator


class SnmpEntity(CoordinatorEntity[SnmpCoordinator]):
    """Base class for Eaton ePDU entities."""

    def __init__(self, coordinator: SnmpCoordinator, unit: str) -> None:
        """Initialize a Eaton ePDU entity."""
        super().__init__(coordinator)
        self._unit = unit

    def get_unit_data(self, oid: str, default=None):
        """Fetch data from coordinator for current unit."""
        value = self.coordinator.data.get(oid.replace("unit", self._unit))
        return default if value in (None, "") else value

    def get_unit_text(self, oid: str) -> str | None:
        """Return registry metadata as text without stringifying missing values."""
        value = self.get_unit_data(oid)
        return str(value) if value is not None else None

    @property
    def device_name(self) -> str:
        """Resolve the unit name independently of the DeviceInfo representation."""
        return (
            self.get_unit_text(SNMP_OID_UNITS_DEVICE_NAME)
            or self.get_unit_text(SNMP_OID_UNITS_PART_NUMBER)
            or self.coordinator.config_entry.title
        )

    def get_outlet_label(self, index: str) -> str:
        """Return a display label for an outlet.

        Newer ePDUs expose an outlet designator, while older models only expose
        the outlet name. Prefer the designator to retain the existing entity
        names, then fall back to the legacy name and finally the outlet index.
        """
        designator_oid = SNMP_OID_OUTLETS_DESIGNATOR.replace(
            "unit", self._unit
        ).replace("index", index)
        designator = self.coordinator.data.get(designator_oid)
        if designator not in (None, ""):
            return f"Outlet {designator}"

        name_oid = SNMP_OID_OUTLETS_NAME.replace("unit", self._unit).replace(
            "index", index
        )
        name = self.coordinator.data.get(name_oid)
        if name not in (None, ""):
            name = str(name)
            if name.casefold().startswith("outlet "):
                return name
            return f"Outlet {name}"

        return f"Outlet {index}"

    @property
    def identifier(self) -> str:
        """Return the device identifier."""
        return str(
            self.get_unit_data(
                SNMP_OID_UNITS_SERIAL_NUMBER,
                self.get_unit_data(
                    SNMP_OID_UNITS_DEVICE_NAME,
                    self.get_unit_data(
                        SNMP_OID_UNITS_PART_NUMBER,
                        self.get_unit_data(
                            SNMP_OID_UNITS_PRODUCT_NAME,
                            f"{self.coordinator.config_entry.data[ATTR_HOST]}_{self._unit}",
                        ),
                    ),
                ),
            )
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device_info of the device."""
        model = self.get_unit_text(SNMP_OID_UNITS_PRODUCT_NAME)
        if self.get_unit_text(SNMP_OID_UNITS_DEVICE_NAME):
            part = self.get_unit_text(SNMP_OID_UNITS_PART_NUMBER)
            model = " ".join(filter(None, (part, model))) or None

        return DeviceInfo(
            identifiers={(DOMAIN, self.identifier)},
            manufacturer=MANUFACTURER,
            model=model,
            name=self.device_name,
            serial_number=self.get_unit_text(SNMP_OID_UNITS_SERIAL_NUMBER),
            sw_version=self.get_unit_text(SNMP_OID_UNITS_FIRMWARE_VERSION),
        )
