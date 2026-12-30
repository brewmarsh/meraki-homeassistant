"""Unified device client count sensor for Meraki APs and switches."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback

from ...coordinators import MerakiMainCoordinator
from ...entity import MerakiSensor

if TYPE_CHECKING:
    from ...core.models.device import MerakiDevice


class MerakiDeviceClientCountSensor(MerakiSensor):
    """Unified sensor for Meraki device client counts (AP or Switch)."""

    _attr_icon = "mdi:account-network"
    _attr_native_unit_of_measurement = "clients"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
        description_key: str = "device_client_count",
    ) -> None:
        """Initialize the device client count sensor."""
        super().__init__(coordinator)
        self._device_serial: str | None = device_data.serial
        self._config_entry = config_entry
        self.entity_description = SensorEntityDescription(
            key=description_key,
            name="Client Count",
        )
        self._update_state()

    def _get_current_device_data(self) -> MerakiDevice | None:
        """Retrieve the latest data for this sensor's device."""
        if self._device_serial:
            return self.coordinator.get_device(self._device_serial)
        return None

    @callback
    def _update_state(self) -> None:
        """Update the client count from coordinator data."""
        if not self.coordinator.data:
            self._attr_native_value = 0
            return
        clients_by_serial = self.coordinator.data.get("clients_by_serial", {})
        device_clients = (
            clients_by_serial.get(self._device_serial)
            if isinstance(clients_by_serial, dict)
            else None
        )
        self._attr_native_value = (
            len(device_clients) if isinstance(device_clients, list) else 0
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return True if the coordinator has data and the device exists."""
        if self.coordinator.data is None:
            return False
        return super().available and self._get_current_device_data() is not None


class MerakiAPClientCountSensor(MerakiDeviceClientCountSensor):
    """Client count sensor for a Meraki wireless access point."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the AP client count sensor."""
        super().__init__(
            coordinator, device_data, config_entry, description_key="ap_client_count"
        )


class MerakiSwitchClientCountSensor(MerakiDeviceClientCountSensor):
    """Client count sensor for a Meraki switch."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the switch client count sensor."""
        super().__init__(
            coordinator,
            device_data,
            config_entry,
            description_key="switch_client_count",
        )
