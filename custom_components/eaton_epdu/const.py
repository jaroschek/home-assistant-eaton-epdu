"""Constants for the Eaton ePDU integration."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

from homeassistant.const import Platform

DOMAIN = "eaton_epdu"

MANUFACTURER = "Eaton"

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]

ATTR_NAME = "name"
ATTR_HOST = "host"
ATTR_PORT = "port"
ATTR_VERSION = "version"
ATTR_VERSION_WRITE = "version_write"
ATTR_COMMUNITY = "community"
ATTR_COMMUNITY_WRITE = "community_write"
ATTR_USERNAME = "username"
ATTR_USERNAME_WRITE = "username_write"
ATTR_AUTH_PROTOCOL = "auth_protocol"
ATTR_AUTH_PROTOCOL_WRITE = "auth_protocol_write"
ATTR_AUTH_KEY = "auth_key"
ATTR_AUTH_KEY_WRITE = "auth_key_write"
ATTR_PRIV_PROTOCOL = "priv_protocol"
ATTR_PRIV_PROTOCOL_WRITE = "priv_protocol_write"
ATTR_PRIV_KEY = "priv_key"
ATTR_PRIV_KEY_WRITE = "priv_key_write"
ATTR_UPDATE_INTERVAL = "update_interval"
ATTR_ACCURATE_POWER = "accurate_power"

UPDATE_INTERVAL_DEFAULT = 60
UPDATE_INTERVAL_MIN = 5
UPDATE_INTERVAL_MAX = timedelta.max // timedelta(seconds=1)


class SnmpVersion(StrEnum):
    """Enum with snmp versions."""

    V1 = "1"
    V3 = "3"


class SnmpVersionWrite(StrEnum):
    """Enum with snmp versions."""

    NO_Version = "None"
    V1 = "1"
    V3 = "3"


class AuthProtocol(StrEnum):
    """Enum with snmp auth protocol options."""

    NO_AUTH = "no auth"
    MD5 = "md5"
    SHA = "sha"
    SHA_224 = "sha224"
    SHA_256 = "sha256"
    SHA_384 = "sha384"
    SHA_512 = "sha512"


class PrivProtocol(StrEnum):
    """Enum with snmp priv protocol options."""

    NO_PRIV = "no priv"
    DES = "des"
    DES_3 = "des3"
    AES = "aes"
    AES_192 = "aes192"
    AES_256 = "aes256"
    AES_BLUMENTHAL_192 = "aesBlumenthal192"
    AES_BLUMENTHAL_256 = "aesBlumenthal256"


SNMP_API_CLIENT = "snmp_api_client"

SNMP_PORT_DEFAULT = 161

# https://mibs.observium.org/mib/EATON-EPDU-MIB/

SNMP_OID_UNITS = "1.3.6.1.4.1.534.6.6.7.1.1.0"
SNMP_OID_UNITS_PRODUCT_NAME = "1.3.6.1.4.1.534.6.6.7.1.2.1.2.unit"
SNMP_OID_UNITS_PART_NUMBER = "1.3.6.1.4.1.534.6.6.7.1.2.1.3.unit"
SNMP_OID_UNITS_SERIAL_NUMBER = "1.3.6.1.4.1.534.6.6.7.1.2.1.4.unit"
SNMP_OID_UNITS_FIRMWARE_VERSION = "1.3.6.1.4.1.534.6.6.7.1.2.1.5.unit"
SNMP_OID_UNITS_DEVICE_NAME = "1.3.6.1.4.1.534.6.6.7.1.2.1.6.unit"
SNMP_OID_UNITS_INPUT_COUNT = "1.3.6.1.4.1.534.6.6.7.1.2.1.20.unit"
SNMP_OID_UNITS_OUTLET_COUNT = "1.3.6.1.4.1.534.6.6.7.1.2.1.22.unit"

SNMP_OID_INPUTS_FEED_NAME = "1.3.6.1.4.1.534.6.6.7.3.1.1.10.unit.index"
SNMP_OID_INPUTS_VOLTAGE = "1.3.6.1.4.1.534.6.6.7.3.2.1.3.unit.1.index"
SNMP_OID_INPUTS_CURRENT = "1.3.6.1.4.1.534.6.6.7.3.3.1.4.unit.1.index"
SNMP_OID_INPUTS_PF = "1.3.6.1.4.1.534.6.6.7.3.4.1.7.unit.1.index"
SNMP_OID_INPUTS_WATTS = "1.3.6.1.4.1.534.6.6.7.3.4.1.4.unit.1.index"
SNMP_OID_INPUTS_POWER_FACTOR = "1.3.6.1.4.1.534.6.6.7.3.4.1.7.unit.1.index"
SNMP_OID_INPUTS_WATT_HOURS = "1.3.6.1.4.1.534.6.6.7.3.4.1.5.unit.1.index"

SNMP_OID_OUTLETS_ID = "1.3.6.1.4.1.534.6.6.7.6.1.1.2.unit.index"
SNMP_OID_OUTLETS_NAME = "1.3.6.1.4.1.534.6.6.7.6.1.1.3.unit.index"
SNMP_OID_OUTLETS_DESIGNATOR = "1.3.6.1.4.1.534.6.6.7.6.1.1.6.unit.index"
SNMP_OID_OUTLETS_CURRENT = "1.3.6.1.4.1.534.6.6.7.6.4.1.3.unit.index"
SNMP_OID_OUTLETS_PF = "1.3.6.1.4.1.534.6.6.7.6.5.1.6.unit.index"
SNMP_OID_OUTLETS_WATTS = "1.3.6.1.4.1.534.6.6.7.6.5.1.3.unit.index"
SNMP_OID_OUTLETS_WATT_HOURS = "1.3.6.1.4.1.534.6.6.7.6.5.1.4.unit.index"
SNMP_OID_OUTLETS_STATUS = "1.3.6.1.4.1.534.6.6.7.6.6.1.2.unit.index"
SNMP_OID_OUTLETS_SWITCH_ON = "1.3.6.1.4.1.534.6.6.7.6.6.1.4.unit.index"
SNMP_OID_OUTLETS_SWITCH_OFF = "1.3.6.1.4.1.534.6.6.7.6.6.1.3.unit.index"

# Only these fields are cached. They are text even when they contain only digits.
SNMP_UNIT_DETAILS = (
    SNMP_OID_UNITS_PRODUCT_NAME,
    SNMP_OID_UNITS_PART_NUMBER,
    SNMP_OID_UNITS_SERIAL_NUMBER,
    SNMP_OID_UNITS_FIRMWARE_VERSION,
    SNMP_OID_UNITS_DEVICE_NAME,
)
SNMP_INPUT_LABELS = (SNMP_OID_INPUTS_FEED_NAME,)
SNMP_OUTLET_LABELS = (SNMP_OID_OUTLETS_NAME, SNMP_OID_OUTLETS_DESIGNATOR)
SNMP_METADATA_OID_PREFIXES = tuple(
    oid.partition("unit")[0]
    for oid in (*SNMP_UNIT_DETAILS, *SNMP_INPUT_LABELS, *SNMP_OUTLET_LABELS)
)
