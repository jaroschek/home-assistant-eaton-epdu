"""SNMP credential fields shared by the API and both configuration flows."""

from collections.abc import Mapping
from typing import Any, NamedTuple

from .const import (
    ATTR_AUTH_KEY,
    ATTR_AUTH_KEY_WRITE,
    ATTR_AUTH_PROTOCOL,
    ATTR_AUTH_PROTOCOL_WRITE,
    ATTR_COMMUNITY,
    ATTR_COMMUNITY_WRITE,
    ATTR_PRIV_KEY,
    ATTR_PRIV_KEY_WRITE,
    ATTR_PRIV_PROTOCOL,
    ATTR_PRIV_PROTOCOL_WRITE,
    ATTR_USERNAME,
    ATTR_USERNAME_WRITE,
    ATTR_VERSION,
    ATTR_VERSION_WRITE,
    AuthProtocol,
    PrivProtocol,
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
