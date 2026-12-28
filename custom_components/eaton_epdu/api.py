"""API for Eaton ePDU."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any

import pysnmp.hlapi.v3arch.asyncio as hlapi
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryError
from pyasn1.type.base import Asn1Type
from pysnmp.error import PySnmpError
from pysnmp.hlapi.v3arch.asyncio import SnmpEngine
from pysnmp.proto.rfc1902 import Integer, OctetString
from pysnmp.proto.rfc1905 import EndOfMibView, NoSuchInstance, NoSuchObject

from .const import (
    ATTR_HOST,
    ATTR_PORT,
    SNMP_METADATA_OID_PREFIXES,
    SNMP_PORT_DEFAULT,
    AuthProtocol,
    PrivProtocol,
    SnmpVersion,
    SnmpVersionWrite,
)
from .settings import READ, WRITE, CredentialFields, v3_errors

AUTH_MAP = {
    AuthProtocol.NO_AUTH: hlapi.USM_AUTH_NONE,
    AuthProtocol.MD5: hlapi.USM_AUTH_HMAC96_MD5,
    AuthProtocol.SHA: hlapi.USM_AUTH_HMAC96_SHA,
    AuthProtocol.SHA_224: hlapi.USM_AUTH_HMAC128_SHA224,
    AuthProtocol.SHA_256: hlapi.USM_AUTH_HMAC192_SHA256,
    AuthProtocol.SHA_384: hlapi.USM_AUTH_HMAC256_SHA384,
    AuthProtocol.SHA_512: hlapi.USM_AUTH_HMAC384_SHA512,
}

PRIV_MAP = {
    PrivProtocol.NO_PRIV: hlapi.USM_PRIV_NONE,
    PrivProtocol.DES: hlapi.USM_PRIV_CBC56_DES,
    PrivProtocol.DES_3: hlapi.USM_PRIV_CBC168_3DES,
    PrivProtocol.AES: hlapi.USM_PRIV_CFB128_AES,
    PrivProtocol.AES_192: hlapi.USM_PRIV_CFB192_AES,
    PrivProtocol.AES_256: hlapi.USM_PRIV_CFB256_AES,
    PrivProtocol.AES_BLUMENTHAL_192: hlapi.USM_PRIV_CFB192_AES_BLUMENTHAL,
    PrivProtocol.AES_BLUMENTHAL_256: hlapi.USM_PRIV_CFB256_AES_BLUMENTHAL,
}

SNMP_EXCEPTION_TYPES = (NoSuchObject, NoSuchInstance, EndOfMibView)

_LOGGER = logging.getLogger(__name__)


class SnmpApi:
    """Provide an api for Eaton ePDU."""

    _credentials: hlapi.CommunityData | hlapi.UsmUserData
    _credentials_write: hlapi.CommunityData | hlapi.UsmUserData | None
    _target: hlapi.UdpTransportTarget | hlapi.Udp6TransportTarget
    _version: str

    def __init__(self, snmp_engine: SnmpEngine) -> None:
        """Init the SnmpApi."""
        self._snmp_engine = snmp_engine
        self._split_gets: set[tuple[str, ...]] = set()

    @staticmethod
    def _profile(
        data: Mapping[str, Any], fields: CredentialFields
    ) -> hlapi.CommunityData | hlapi.UsmUserData:
        """Build one profile without letting stale keys change its security level."""
        version = data.get(fields.version)
        if version == SnmpVersion.V1:
            if not data.get(fields.community):
                raise ConfigEntryError(
                    "Missing SNMPv1 community. Check the integration options."
                )
            return hlapi.CommunityData(data[fields.community], mpModel=0)
        if version != SnmpVersion.V3:
            raise ConfigEntryError(
                "Unsupported SNMP version. Check the integration options."
            )
        if v3_errors(data, fields):
            access = "write" if fields == WRITE else "read"
            raise ConfigEntryError(
                f"Invalid SNMPv3 {access} credentials. Check the authentication "
                "and privacy settings in the integration options."
            )
        auth = data.get(fields.auth_protocol, AuthProtocol.NO_AUTH)
        privacy = data.get(fields.priv_protocol, PrivProtocol.NO_PRIV)
        return hlapi.UsmUserData(
            data[fields.username],
            data.get(fields.auth_key) if auth != AuthProtocol.NO_AUTH else None,
            data.get(fields.priv_key) if privacy != PrivProtocol.NO_PRIV else None,
            AUTH_MAP[auth],
            PRIV_MAP[privacy],
        )

    async def setup(self, entry: ConfigEntry) -> None:
        """Validate both credential sets before resolving the transport target."""
        self._split_gets.clear()
        data = entry.data
        self._credentials = self._profile(data, READ)
        self._version = data[READ.version]
        self._credentials_write = (
            None
            if data.get(WRITE.version) in (None, SnmpVersionWrite.NO_Version)
            else self._profile(data, WRITE)
        )
        address = (data[ATTR_HOST], data.get(ATTR_PORT, SNMP_PORT_DEFAULT))
        try:
            self._target = await hlapi.UdpTransportTarget.create(address, timeout=10)
        except PySnmpError:
            self._target = await hlapi.Udp6TransportTarget.create(address, timeout=10)

    @staticmethod
    def construct_object_types(oids: Iterable[str]) -> list[hlapi.ObjectType]:
        """Prepare desired objects from a list of OIDs."""
        return [hlapi.ObjectType(hlapi.ObjectIdentity(oid.rstrip("."))) for oid in oids]

    async def get(self, oids: Iterable[str]) -> dict[str, int | float | str]:
        """Read numeric OIDs without resolving response labels in PySNMP."""
        requested = tuple(oids)
        remaining_oids = list(requested)
        while remaining_oids:
            if requested in self._split_gets:
                # Remember an agent's tooBig response for this exact group only.
                # Both reads must succeed before the coordinator sees any data.
                middle = len(requested) // 2
                left = await self.get(requested[:middle])
                right = await self.get(requested[middle:])
                return left | right
            _LOGGER.debug("Get OID(s) %s", remaining_oids)
            (
                error_indication,
                error_status,
                error_index,
                var_binds,
            ) = await hlapi.get_cmd(
                self._snmp_engine,
                self._credentials,
                self._target,
                hlapi.ContextData(),
                *self.construct_object_types(remaining_oids),
                lookupMib=False,
            )

            if not error_indication and error_status == 1 and len(remaining_oids) > 1:
                self._split_gets.add(requested)
                continue

            if (
                not error_indication
                and error_status == 2
                and self._version == SnmpVersion.V1
                and 0 < error_index <= len(remaining_oids)
            ):
                # SNMPv1 reports unsupported OIDs using noSuchName.
                _LOGGER.debug(
                    "Skip unsupported OID %s", remaining_oids[error_index - 1]
                )
                remaining_oids.pop(error_index - 1)
                continue

            if error_indication or error_status:
                raise RuntimeError(
                    f"Got SNMP error: {error_indication} {error_status} {error_index}"
                )

            data = {}
            for oid, raw_value in var_binds:
                key = str(oid)
                if (value := self.cast(raw_value, key)) is not None:
                    data[key] = value
            return data

        return {}

    async def get_bulk(
        self,
        oids: Iterable[str],
        count: int,
        start_from: int = 1,
    ) -> list[dict[str, int | float | str]]:
        """Read table columns by numeric OID, without resolving response labels."""
        roots = [oid.rstrip(".") for oid in oids]
        _LOGGER.debug("Get %s bulk OID(s) %s", count, roots)
        if count <= 0 or not roots:
            return []

        request_oids = roots
        if start_from > 1:
            request_oids = [f"{root}.{start_from - 1}" for root in roots]

        result = []
        remaining = count
        var_binds = self.construct_object_types(request_oids)
        while remaining and roots:
            width = len(roots)
            (
                error_indication,
                error_status,
                error_index,
                var_bind_table,
            ) = await hlapi.bulk_cmd(
                self._snmp_engine,
                self._credentials,
                self._target,
                hlapi.ContextData(),
                0,
                min(4, remaining),
                *var_binds,
                lookupMib=False,
            )

            if (
                not error_indication
                and error_status == 2
                and self._version == SnmpVersion.V1
                and 0 < error_index <= width
            ):
                # PySNMP maps a v1 bulk walk to GETNEXT. An inaccessible
                # column invalidates the row, so retry its peers in place.
                roots.pop(error_index - 1)
                var_binds.pop(error_index - 1)
                continue

            if error_indication or error_status:
                raise RuntimeError(
                    f"Got SNMP error: {error_indication} {error_status} {error_index}"
                )

            rows = [
                var_bind_table[index : index + width]
                for index in range(0, len(var_bind_table), width)
                if len(var_bind_table[index : index + width]) == width
            ]
            if not rows:
                break

            for row in rows:
                items = {}
                finished = True
                for root, (oid, raw_value) in zip(roots, row, strict=True):
                    oid = str(oid)
                    if not oid.startswith(f"{root}.") or isinstance(
                        raw_value, SNMP_EXCEPTION_TYPES
                    ):
                        continue
                    finished = False
                    if (value := self.cast(raw_value, oid)) is not None:
                        items[oid] = value

                if finished:
                    return result
                result.append(items)
                remaining -= 1
                if not remaining:
                    return result

            var_binds = list(rows[-1])

        return result

    async def get_bulk_auto(
        self,
        oids: Iterable[str],
        count_oid: str,
        start_from: int = 1,
    ) -> list[dict[str, int | float | str]]:
        """Get table rows using the count reported by the device."""
        data = await self.get([count_oid])
        return await self.get_bulk(oids, int(data.get(count_oid, 0)), start_from)

    @staticmethod
    def cast(value: Asn1Type, oid: str = "") -> int | float | str | None:
        """Cast an SNMP value, treating missing readings as unknown."""
        if isinstance(value, SNMP_EXCEPTION_TYPES):
            return None
        if oid.startswith(SNMP_METADATA_OID_PREFIXES):
            return str(value) or None
        try:
            return int(value)
        except (ValueError, TypeError):
            try:
                return float(value)
            except (ValueError, TypeError):
                return str(value) or None

    async def set(
        self, oid: str, value: int | str, value_type: str = "OctetString"
    ) -> bool:
        """Set SNMP value for the given OID.

        Args:
            oid: OID string to set.
            value: The value to set.
            value_type: Type of the SNMP value as string ("OctetString", "Integer", etc.)

        Returns:
            True if set succeeded, otherwise raises RuntimeError.
        """

        if value_type == "OctetString":
            snmp_value = OctetString(value)
        elif value_type == "Integer":
            snmp_value = Integer(value)
        else:
            raise ValueError(f"Unsupported SNMP type: {value_type}")

        credentials = self._credentials
        if self._credentials_write is not None:
            credentials = self._credentials_write

        error_indication, error_status, error_index, _var_binds = await hlapi.set_cmd(
            self._snmp_engine,
            credentials,
            self._target,
            hlapi.ContextData(),
            hlapi.ObjectType(hlapi.ObjectIdentity(oid), snmp_value),
        )

        if error_indication:
            raise RuntimeError(f"SNMP set error: {error_indication}")
        if error_status:
            raise RuntimeError(
                f"SNMP set error at {error_index} - {error_status.prettyPrint()}"
            )
        return True
