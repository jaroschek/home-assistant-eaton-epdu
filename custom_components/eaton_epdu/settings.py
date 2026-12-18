"""SNMP credential fields shared by the API and both configuration flows."""

from collections.abc import Mapping
from typing import Any, NamedTuple

from .const import (
    ATTR_ACCURATE_POWER,
    ATTR_AUTH_KEY,
    ATTR_AUTH_KEY_WRITE,
    ATTR_AUTH_PROTOCOL,
    ATTR_AUTH_PROTOCOL_WRITE,
    ATTR_COMMUNITY,
    ATTR_COMMUNITY_WRITE,
    ATTR_HOST,
    ATTR_NAME,
    ATTR_PORT,
    ATTR_PRIV_KEY,
    ATTR_PRIV_KEY_WRITE,
    ATTR_PRIV_PROTOCOL,
    ATTR_PRIV_PROTOCOL_WRITE,
    ATTR_UPDATE_INTERVAL,
    ATTR_USERNAME,
    ATTR_USERNAME_WRITE,
    ATTR_VERSION,
    ATTR_VERSION_WRITE,
    SNMP_PORT_DEFAULT,
    UPDATE_INTERVAL_DEFAULT,
    UPDATE_INTERVAL_MAX,
    UPDATE_INTERVAL_MIN,
    AuthProtocol,
    PrivProtocol,
    SnmpVersion,
    SnmpVersionWrite,
)


class CredentialFields(NamedTuple):
    """Names of the configuration fields for one SNMP profile."""

    version: str
    community: str
    username: str
    auth_protocol: str
    auth_key: str
    priv_protocol: str
    priv_key: str


READ = CredentialFields(
    ATTR_VERSION,
    ATTR_COMMUNITY,
    ATTR_USERNAME,
    ATTR_AUTH_PROTOCOL,
    ATTR_AUTH_KEY,
    ATTR_PRIV_PROTOCOL,
    ATTR_PRIV_KEY,
)
WRITE = CredentialFields(
    ATTR_VERSION_WRITE,
    ATTR_COMMUNITY_WRITE,
    ATTR_USERNAME_WRITE,
    ATTR_AUTH_PROTOCOL_WRITE,
    ATTR_AUTH_KEY_WRITE,
    ATTR_PRIV_PROTOCOL_WRITE,
    ATTR_PRIV_KEY_WRITE,
)


def v3_errors(data: Mapping[str, Any], fields: CredentialFields) -> dict[str, str]:
    """Reject incomplete profiles before PySNMP infers a weaker security level."""
    errors = {}
    auth = data.get(fields.auth_protocol, AuthProtocol.NO_AUTH)
    privacy = data.get(fields.priv_protocol, PrivProtocol.NO_PRIV)
    if not (data.get(fields.username) or "").strip():
        errors[fields.username] = "username_required"
    if auth not in AuthProtocol:
        errors[fields.auth_protocol] = "invalid_protocol"
    if privacy not in PrivProtocol:
        errors[fields.priv_protocol] = "invalid_protocol"
    if privacy != PrivProtocol.NO_PRIV and auth == AuthProtocol.NO_AUTH:
        errors[fields.auth_protocol] = "privacy_requires_auth"
    if auth != AuthProtocol.NO_AUTH and not (data.get(fields.auth_key) or "").strip():
        errors[fields.auth_key] = "auth_key_required"
    if (
        privacy != PrivProtocol.NO_PRIV
        and not (data.get(fields.priv_key) or "").strip()
    ):
        errors[fields.priv_key] = "priv_key_required"
    return errors


_ENTRY_FIELDS = {
    ATTR_HOST,
    ATTR_NAME,
    ATTR_PORT,
    ATTR_UPDATE_INTERVAL,
    ATTR_ACCURATE_POWER,
    *READ,
    *WRITE,
}


def update_interval(data: Mapping[str, Any]) -> int:
    """Keep valid polling intervals and apply safe defaults to older entries."""
    seconds = data.get(ATTR_UPDATE_INTERVAL)
    if not isinstance(seconds, int) or not 0 < seconds <= UPDATE_INTERVAL_MAX:
        return UPDATE_INTERVAL_DEFAULT
    return max(UPDATE_INTERVAL_MIN, seconds)


def connection_data(data: Mapping[str, Any]) -> dict[str, Any]:
    """Apply defaults and keep only credentials used by each enabled profile."""
    result = dict(data)
    result.setdefault(ATTR_PORT, SNMP_PORT_DEFAULT)
    result[ATTR_UPDATE_INTERVAL] = update_interval(data)
    result.setdefault(ATTR_ACCURATE_POWER, False)
    for fields in (READ, WRITE):
        version = result.get(fields.version)
        if fields == WRITE and version in (None, SnmpVersionWrite.NO_Version):
            for key in fields:
                result.pop(key, None)
        elif version == SnmpVersion.V1:
            for key in (
                fields.username,
                fields.auth_protocol,
                fields.auth_key,
                fields.priv_protocol,
                fields.priv_key,
            ):
                result.pop(key, None)
        elif version == SnmpVersion.V3:
            result.pop(fields.community, None)
            auth = result.setdefault(fields.auth_protocol, AuthProtocol.NO_AUTH)
            privacy = result.setdefault(fields.priv_protocol, PrivProtocol.NO_PRIV)
            if auth == AuthProtocol.NO_AUTH:
                result.pop(fields.auth_key, None)
            if privacy == PrivProtocol.NO_PRIV:
                result.pop(fields.priv_key, None)
    return result


def entry_options(options: Mapping[str, Any]) -> dict[str, Any]:
    """Remove old copies of connection settings without losing unrelated options."""
    return {key: value for key, value in options.items() if key not in _ENTRY_FIELDS}
