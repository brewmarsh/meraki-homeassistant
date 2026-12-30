"""Helper functions for managing the Home Assistant device registry."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import device_registry as dr

from custom_components.meraki_ha.const.integration import DOMAIN

from ..utils.naming_utils import standardize_device_name

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from ..models.network import MerakiNetwork


def async_ensure_network_devices_exist(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    networks: list[MerakiNetwork | dict[str, Any]],
) -> None:
    """Pre-register canonical Virtual Controller network devices in the registry."""
    device_registry = dr.async_get(hass)

    for network in networks:
        if isinstance(network, dict):
            network_id = network.get("id")
            raw_name = network.get("name") or "Unknown Network"
        else:
            network_id = network.id
            raw_name = network.name or "Unknown Network"

        if not network_id:
            continue

        name = raw_name if str(raw_name).startswith("Site: ") else f"Site: {raw_name}"

        device_registry.async_get_or_create(
            config_entry_id=config_entry.entry_id,
            identifiers={(DOMAIN, f"network_{network_id}")},
            name=standardize_device_name(name),
            manufacturer="Cisco Meraki",
            model="Network Controller Service",
            entry_type=dr.DeviceEntryType.SERVICE,
            configuration_url=(
                f"https://dashboard.meraki.com/gen/n/{network_id}/manage/nodes"
            ),
        )
