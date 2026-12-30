"""Sensor for Meraki switch PoE."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPower
from homeassistant.core import callback

from ...coordinators import MerakiSwitchCoordinator
from ...core.models import MerakiSwitchDevice
from ...entity import MerakiSensor


class MerakiSwitchPoESensor(MerakiSensor):
    """Representation of a Meraki switch port PoE sensor."""

    coordinator: MerakiSwitchCoordinator

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:power-plug"

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device: MerakiSwitchDevice,
        port: dict[str, Any],
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._device = device
        self._device_serial = str(device.serial)
        self._port = port
        self._config_entry = config_entry

        self._attr_has_entity_name = True
        port_id = self._port.get("portId") or self._port.get("number")
        self._attr_unique_id = f"{self._device.serial}_port_{port_id}_poe"
        self._attr_name = f"Port {port_id} PoE"

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        if self.coordinator.data is None:
            return False
        return self._device.status == "online"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return
        device = self.coordinator.get_device(self._device_serial)
        if device is not None:
            self._device = device
            switch_ports = getattr(self._device, "switch_ports", [])
            port_id = self._port.get("portId") or self._port.get("number")
            if isinstance(switch_ports, list):
                for port in switch_ports:
                    if not isinstance(port, dict):
                        continue
                    if port.get("portId") == port_id or port.get("number") == port_id:
                        self._port = port
                        break
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        power_usage = self._port.get("powerUsage", {})
        if isinstance(power_usage, dict) and "power" in power_usage:
            return float(power_usage["power"])
        return 0.0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        power_usage = self._port.get("powerUsage", {})
        if not isinstance(power_usage, dict):
            power_usage = {}

        return {
            "current": power_usage.get("current"),
            "power": power_usage.get("power"),
            "voltage": power_usage.get("voltage"),
        }
