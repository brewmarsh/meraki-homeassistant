"""Base entity for Meraki Networks."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from custom_components.meraki_ha.const.integration import DOMAIN

from ...coordinators import MerakiMainCoordinator
from ...core.models.network import MerakiNetwork
from ...core.utils.naming_utils import standardize_device_name
from ...helpers.device_info_helpers import resolve_device_info
from . import BaseMerakiEntity

_LOGGER = logging.getLogger(__name__)


class MerakiNetworkEntity(BaseMerakiEntity):
    """Representation of a Meraki Network."""

    coordinator: MerakiMainCoordinator
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        network: MerakiNetwork,
    ) -> None:
        """Initialize the network entity."""
        super().__init__(
            coordinator=coordinator, config_entry=config_entry, network_id=network.id
        )
        self._network = network

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes for the network."""
        network = self.network_data or self._network
        return {
            "network_id": self._network_id,
            "network_name": network.name if network else None,
            "product_types": network.product_types
            if network and hasattr(network, "product_types")
            else [],
        }

    @property
    def device_info(self) -> DeviceInfo:
        """Return canonical Virtual Controller device info for the network."""
        network = self.network_data or self._network
        if network is None:
            raise ValueError("Network cannot be None")
        if network.id is None:
            raise ValueError("Network ID cannot be None")

        network_dict = network.to_dict() if hasattr(network, "to_dict") else network
        if info := resolve_device_info(network_dict, self.coordinator.config_entry):
            return info

        raw_name = network.name or f"Network {network.id}"
        name = raw_name if str(raw_name).startswith("Site: ") else f"Site: {raw_name}"
        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{network.id}")},
            name=standardize_device_name(name),
            manufacturer="Cisco Meraki",
            model="Network Controller Service",
            entry_type=DeviceEntryType.SERVICE,
        )
