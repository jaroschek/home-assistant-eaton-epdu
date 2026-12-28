"""Eaton ePDU coordinator."""

from __future__ import annotations

import logging
from datetime import timedelta
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pysnmp.error import PySnmpError

from .api import SnmpApi
from .const import (
    DOMAIN,
    SNMP_INPUT_LABELS,
    SNMP_METADATA_OID_PREFIXES,
    SNMP_OID_INPUTS_CURRENT,
    SNMP_OID_INPUTS_PF,
    SNMP_OID_INPUTS_VOLTAGE,
    SNMP_OID_INPUTS_WATT_HOURS,
    SNMP_OID_INPUTS_WATTS,
    SNMP_OID_OUTLETS_CURRENT,
    SNMP_OID_OUTLETS_PF,
    SNMP_OID_OUTLETS_STATUS,
    SNMP_OID_OUTLETS_WATT_HOURS,
    SNMP_OID_OUTLETS_WATTS,
    SNMP_OID_UNITS,
    SNMP_OID_UNITS_INPUT_COUNT,
    SNMP_OID_UNITS_OUTLET_COUNT,
    SNMP_OUTLET_LABELS,
    SNMP_UNIT_DETAILS,
)
from .settings import update_interval

_LOGGER = logging.getLogger(__name__)

_METADATA_TTL = 10 * 60  # Seconds between full reads of device details and labels.
_UNIT_COUNTS = (SNMP_OID_UNITS_INPUT_COUNT, SNMP_OID_UNITS_OUTLET_COUNT)
_INPUT_VALUES = (
    SNMP_OID_INPUTS_CURRENT,
    SNMP_OID_INPUTS_PF,
    SNMP_OID_INPUTS_VOLTAGE,
    SNMP_OID_INPUTS_WATTS,
    SNMP_OID_INPUTS_WATT_HOURS,
)
_OUTLET_VALUES = (
    SNMP_OID_OUTLETS_CURRENT,
    SNMP_OID_OUTLETS_PF,
    SNMP_OID_OUTLETS_WATTS,
    SNMP_OID_OUTLETS_WATT_HOURS,
    SNMP_OID_OUTLETS_STATUS,
)


class SnmpCoordinator(DataUpdateCoordinator):
    """Data update coordinator."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SnmpApi) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=update_interval(entry.data)),
        )
        self._api = api
        self._metadata_expires_at = 0.0
        self.unit_identifiers: dict[str, str] = {}

    async def _update_data(self) -> dict:
        """Read every live value and reuse only metadata from a successful poll."""
        previous = (
            self.data
            if self.last_update_success and monotonic() < self._metadata_expires_at
            else None
        )
        # Check the whole chain in one GET while the layout is known. A changed
        # unit list or port count requires new labels before publishing readings.
        topology = [SNMP_OID_UNITS]
        if previous:
            topology.extend(
                oid.replace("unit", unit)
                for unit in self.get_units(previous)
                for oid in _UNIT_COUNTS
            )

        try:
            data = await self._api.get(topology)
            refresh_metadata = not previous or any(
                data.get(oid) != previous.get(oid) for oid in topology
            )
            if refresh_metadata:
                # The probe can include counts for units that just disappeared.
                for oid in topology[1:]:
                    data.pop(oid, None)
            else:
                data.update(
                    (oid, value)
                    for oid, value in previous.items()
                    if oid.startswith(SNMP_METADATA_OID_PREFIXES)
                )

            for unit in self.get_units(data):
                if refresh_metadata:
                    data.update(
                        await self._api.get(
                            [
                                oid.replace("unit", unit)
                                for oid in (*SNMP_UNIT_DETAILS, *_UNIT_COUNTS)
                            ]
                        )
                    )

                for count_oid, labels, values in (
                    (SNMP_OID_UNITS_INPUT_COUNT, SNMP_INPUT_LABELS, _INPUT_VALUES),
                    (SNMP_OID_UNITS_OUTLET_COUNT, SNMP_OUTLET_LABELS, _OUTLET_VALUES),
                ):
                    count = data.get(count_oid.replace("unit", unit), 0)
                    if count <= 0:
                        continue
                    columns = labels + values if refresh_metadata else values
                    roots = [
                        oid.replace("unit", unit).removesuffix("index")
                        for oid in columns
                    ]
                    for row in await self._api.get_bulk(roots, count):
                        data.update(row)
        except (RuntimeError, PySnmpError) as err:
            raise UpdateFailed(err) from err

        if refresh_metadata:
            self._metadata_expires_at = monotonic() + _METADATA_TTL
        return data

    def get_units(self, data: dict | None = None) -> list[str]:
        """Return the units reported by the ePDU."""
        if data is None:
            data = self.data
        units = data.get(SNMP_OID_UNITS)
        if units in (None, ""):
            return []
        return [unit.strip() for unit in str(units).split(",") if unit.strip()]

    async def _async_update_data(self) -> dict:
        """Fetch the latest data from the source."""
        return await self._update_data()

    async def set_snmp_value(
        self, oid: str, value, value_type: str = "OctetString"
    ) -> bool:
        """Set SNMP value and refresh data."""
        result = await self._api.set(oid, value, value_type)
        _LOGGER.debug("Successfully set SNMP OID %s to %s", oid, value)
        await self.async_refresh()
        return result
