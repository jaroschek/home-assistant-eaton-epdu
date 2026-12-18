"""The Eaton ePDU integration."""

from homeassistant.components.snmp.util import async_get_snmp_engine
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.device_registry import DeviceEntry
from pysnmp.error import PySnmpError
from pysnmp.hlapi.v3arch.asyncio import SnmpEngine
from pysnmp.smi.view import MibViewController

from .api import SnmpApi
from .const import ATTR_VERSION, ATTR_VERSION_WRITE, PLATFORMS, SnmpVersion
from .coordinator import SnmpCoordinator
from .identity import async_unit_identifiers
from .settings import connection_data, entry_options


def _create_snmp_engine() -> SnmpEngine:
    """Load PySNMP's MIB files in the executor before the first request."""
    engine = SnmpEngine()
    builder = engine.get_mib_builder()
    builder.load_modules()
    engine.cache["mibViewController"] = MibViewController(builder)
    return engine


async def _async_entry_engine(hass: HomeAssistant, entry: ConfigEntry) -> SnmpEngine:
    """Isolate SNMPv3 users, which PySNMP caches by name across targets."""
    if SnmpVersion.V3 not in (
        entry.data.get(ATTR_VERSION),
        entry.data.get(ATTR_VERSION_WRITE),
    ):
        return await async_get_snmp_engine(hass)

    engine = await hass.async_add_executor_job(_create_snmp_engine)

    @callback
    def close_engine(_event: Event | None = None) -> None:
        """Close this entry's transports on unload, failed setup or shutdown."""
        engine.close_dispatcher()

    entry.async_on_unload(close_engine)
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, close_engine)
    )
    return engine


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eaton ePDU from a config entry."""
    data = connection_data(entry.data)
    options = entry_options(entry.options)
    if entry.data != data or entry.options != options:
        hass.config_entries.async_update_entry(entry, data=data, options=options)

    snmp_engine = await _async_entry_engine(hass, entry)
    api = SnmpApi(snmp_engine)
    try:
        await api.setup(entry)
    except PySnmpError as err:
        raise ConfigEntryNotReady(f"Unable to resolve SNMP host: {err}") from err
    coordinator = SnmpCoordinator(hass=hass, entry=entry, api=api)
    await coordinator.async_config_entry_first_refresh()

    coordinator.unit_identifiers = async_unit_identifiers(hass, entry, coordinator)
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Remove a config entry from a device."""
    return True
