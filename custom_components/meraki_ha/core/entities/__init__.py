"""Base entity classes for the Meraki integration."""

from __future__ import annotations

import logging
from abc import ABC
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo

from ...coordinators import MerakiMainCoordinator
from ...entity import MerakiEntity
from ...helpers.device_info_helpers import resolve_device_info

_LOGGER = logging.getLogger(__name__)


class BaseMerakiEntity(MerakiEntity[MerakiMainCoordinator], ABC):
    """Unified base entity class for device- and network-scoped Meraki entities."""

    coordinator: MerakiMainCoordinator
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        serial: str | None = None,
        network_id: str | None = None,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._config_entry = config_entry
        self._entity_serial = serial
        self._network_id = network_id
        self._network = self.coordinator.get_network(network_id) if network_id else None

    @property
    def _serial(self) -> str | None:
        """Return the device serial for device-scoped entities."""
        if self._entity_serial is not None:
            return self._entity_serial
        return super()._serial

    @property
    def device_data(self) -> Any | None:
        """Get the updated device data from the coordinator."""
        if not self.coordinator.data or not self._serial:
            return None
        devices_map = self.coordinator.data.get("devices_by_serial")
        if not isinstance(devices_map, dict):
            return None
        return devices_map.get(self._serial)

    @property
    def network_data(self) -> Any | None:
        """Get the updated network data from the coordinator."""
        if not self.coordinator.data or not self._network_id:
            return None
        networks_map = self.coordinator.data.get("networks_by_id")
        if not isinstance(networks_map, dict):
            return None
        return networks_map.get(self._network_id)

    @property
    def device_info(self) -> DeviceInfo | None:
        """Get device info for this entity."""
        if self._network_id and not self._serial:
            network = self.network_data
            if network:
                return resolve_device_info(network, self.coordinator.config_entry)

        if self._serial:
            device = self.device_data
            if device:
                return resolve_device_info(device, self.coordinator.config_entry)

        return None

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        if self.coordinator.data is None or not self.coordinator.last_update_success:
            return False

        if self._serial:
            device = self.device_data
            if not device:
                return False
            if hasattr(device, "is_online"):
                return bool(device.is_online)
            status = device.get("status", "offline")
            return str(status).lower() in ("online", "alerting", "dormant")

        if self._network_id:
            return bool(self.network_data)

        return True
