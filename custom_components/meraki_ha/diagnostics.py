"""Diagnostics support for Meraki."""

from __future__ import annotations

from typing import Any, Final

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.meraki_ha.const.integration import DOMAIN

from .coordinators import MerakiMainCoordinator
from .helpers.serialization import to_serializable
from .types import MerakiRuntimeData

TO_REDACT: Final = {
    "api_key",
    "meraki_api_key",
    "serial",
    "serial_number",
    "mac",
    "macaddress",
    "mac_address",
    "password",
    "passphrase",
    "psk",
    "secret",
    "sharedSecret",
    "shared_secret",
    "webhook_secret",
    "webhook_validator",
    "webhook_url",
    "radiusServers",
    "rtspUrl",
    "rtsp_url",
    "ip",
    "lanIp",
    "publicIp",
    "wan1Ip",
    "wan2Ip",
    "latitude",
    "longitude",
    "organizationId",
    "organization_id",
    "networkId",
    "network_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    runtime_data = getattr(entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        coordinator: MerakiMainCoordinator = runtime_data.coordinator
    else:
        entry_data = hass.data[DOMAIN][entry.entry_id]
        coordinator = entry_data.get("main_coordinator") or entry_data["coordinator"]

    return async_redact_data(
        {
            "config_entry": entry.as_dict(),
            "coordinator_data": to_serializable(coordinator.data),
        },
        TO_REDACT,
    )
