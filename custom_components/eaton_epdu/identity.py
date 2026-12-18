"""Match devices and legacy entities to individual units of an ePDU chain."""

import re
from collections import Counter, defaultdict

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, SNMP_OID_UNITS_SERIAL_NUMBER
from .coordinator import SnmpCoordinator

# Input and outlet OIDs encode the unit after the column number. Both the
# normal sensors and the calculated power sensors use this layout.
_ENTITY_ID = re.compile(
    rf"{DOMAIN}_(?P<identifier>.*)_"
    r"(?P<oid>1\.3\.6\.1\.4\.1\.534\.6\.6\.7\.[36]\.\d+\.1\.\d+\."
    r"(?P<unit>\d+)\.(?:1\.)?\d+(?:_watts2)?)"
)


@callback
def async_unit_identifiers(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: SnmpCoordinator
) -> dict[str, str]:
    """Reuse registry identities and assign a distinct fallback to each unit."""
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    registered = {
        device.id: device
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
    }
    occupied = {
        key
        for device in registered.values()
        for domain, key in device.identifiers
        if domain == DOMAIN
    }
    by_unit = defaultdict(set)
    legacy = []
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        if entity.platform != DOMAIN:
            continue
        match = _ENTITY_ID.fullmatch(entity.unique_id)
        if not match:
            continue
        unit = match["unit"]
        if entity.device_id in registered:
            by_unit[unit].add(entity.device_id)
        legacy.append((entity, match))

    serials = {}
    for unit in coordinator.get_units():
        serial = coordinator.data.get(
            SNMP_OID_UNITS_SERIAL_NUMBER.replace("unit", unit)
        )
        serials[unit] = str(serial).strip() if serial is not None else ""
    counts = Counter(serials.values())
    identifiers = {}
    claimed = set()
    for unit in sorted(serials):
        serial = serials[unit]
        fallback = f"{entry.entry_id}_{unit}"
        identifier = serial if serial and counts[serial] == 1 else fallback
        matches = by_unit[unit]
        if len(matches) == 1:
            device = registered[next(iter(matches))]
            previous = [key for domain, key in device.identifiers if domain == DOMAIN]
            if (
                len(previous) == 1
                and device.id not in claimed
                and (
                    hasattr(device, "config_entry_id")
                    or len(device.config_entries) == 1
                )
            ):
                old = previous[0]
                claimed.add(device.id)
                # Retain legacy host/name IDs and numeric serials even after a
                # rename or a change to the formatting returned by SNMP.
                if old not in ("", None):
                    identifier = str(old)
                if old != identifier and identifier not in occupied:
                    devices.async_update_device(
                        device.id,
                        new_identifiers=(device.identifiers - {(DOMAIN, old)})
                        | {(DOMAIN, identifier)},
                    )
        if identifier in identifiers.values():
            identifier = fallback
        identifiers[unit] = identifier

    for entity, match in legacy:
        identifier = identifiers.get(match["unit"])
        if (
            identifier is None
            or match["identifier"] == identifier
            or len(by_unit[match["unit"]]) > 1
        ):
            continue
        new_id = f"{DOMAIN}_{identifier}_{match['oid']}"
        if entities.async_get_entity_id(entity.domain, DOMAIN, new_id) is None:
            entities.async_update_entity(entity.entity_id, new_unique_id=new_id)
    return identifiers
