"""Unified binary sensor for Meraki WAN1/WAN2 uplink connectivity."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, cast

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ...coordinators import MerakiMainCoordinator
from ...entity import MerakiBinarySensor

if TYPE_CHECKING:
    from ...core.models.device import MerakiDevice


class MerakiWANConnectivityBinarySensor(MerakiBinarySensor):
    """Binary sensor representing WAN1 or WAN2 connectivity for a Meraki device."""

    coordinator: MerakiMainCoordinator
    _attr_icon = "mdi:wan"
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
        wan_index: Literal[1, 2],
    ) -> None:
        """Initialize the WAN connectivity binary sensor."""
        super().__init__(coordinator)
        self._device = device_data
        self._device_serial: str = cast(str, device_data.serial)
        self._config_entry = config_entry
        self._wan_index = wan_index
        self._attr_unique_id = f"{self._device_serial}_wan{wan_index}_connectivity"
        self._attr_name = f"WAN {wan_index} Connectivity"
        self._update_state()

    def _get_current_device_data(self) -> MerakiDevice | None:
        """Retrieve the latest device model from the coordinator."""
        return self.coordinator.get_device(self._device_serial)

    @callback
    def _update_state(self) -> None:
        """Update binary connectivity state and IP attribute."""
        device = self._get_current_device_data()
        ip_attr_name = f"wan{self._wan_index}_ip"
        attr_key = f"wan{self._wan_index}_ip_address"

        if not device:
            self._attr_is_on = False
            self._attr_extra_state_attributes = {}
            return

        wan_ip = getattr(device, ip_attr_name, None)
        device_status = str(device.status or "").lower()
        self._attr_is_on = bool(wan_ip and device_status == "online")
        self._attr_extra_state_attributes = {attr_key: wan_ip or "N/A"}

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return True when the coordinator has data and the device exists."""
        if self.coordinator.data is None:
            return False
        return super().available and self._get_current_device_data() is not None


class MerakiWAN1ConnectivitySensor(MerakiWANConnectivityBinarySensor):
    """WAN 1 connectivity binary sensor."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the WAN 1 connectivity binary sensor."""
        super().__init__(coordinator, device_data, config_entry, wan_index=1)


class MerakiWAN2ConnectivitySensor(MerakiWANConnectivityBinarySensor):
    """WAN 2 connectivity binary sensor."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the WAN 2 connectivity binary sensor."""
        super().__init__(coordinator, device_data, config_entry, wan_index=2)
