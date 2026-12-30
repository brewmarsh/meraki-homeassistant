"""Sensor for Meraki switch port status."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import callback

from ...coordinators import MerakiSwitchCoordinator
from ...core.models.device import MerakiDevice
from ...entity import MerakiSensor

_LOGGER = logging.getLogger(__name__)


class MerakiSwitchPortBaseSensor(MerakiSensor, ABC):
    """Base representation of a Meraki switch port sensor."""

    coordinator: MerakiSwitchCoordinator
    _device: MerakiDevice
    _port: dict[str, Any]
    _config_entry: ConfigEntry

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device: MerakiDevice,
        port: dict[str, Any],
        config_entry: ConfigEntry,
        sensor_type: str,
        name_suffix: str,
        port_prefix: str = "port",
    ) -> None:
        """Initialize the base sensor."""
        super().__init__(coordinator)
        self._device = device
        self._device_serial = str(device.serial)
        self._port = port
        self._config_entry = config_entry

        port_id = self._get_port_id_from_data(port)
        self._attr_unique_id = (
            f"{self._device.serial}_{port_prefix}_{port_id}_{sensor_type}"
        )
        self._attr_name = f"Port {port_id}{name_suffix}"

    @property
    def available(self) -> bool:
        """Return if the entity is available."""
        if self.coordinator.data is None:
            return False
        # An entity is only available if its parent device is online.
        return self._device.status == "online"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return
        updated_device, updated_port = self._find_updated_device_and_port()
        if updated_device:
            self._device = updated_device
        if updated_port:
            self._port = updated_port
        else:
            current_port_id = self._get_port_id_from_data(self._port)
            _LOGGER.debug(
                "Could not find updated data for device serial '%s', port ID '%s' "
                "in coordinator data.",
                self._device.serial,
                current_port_id,
            )
        self.async_write_ha_state()

    def _get_port_id_from_data(self, port_data: dict[str, Any]) -> str | int | None:
        """Extract the port ID from port data, preferring 'portId' then 'number'."""
        return port_data.get("portId") or port_data.get("number")

    def _find_updated_device_and_port(
        self,
    ) -> tuple[MerakiDevice | None, dict[str, Any] | None]:
        """Find the updated device and port data in O(1) via coordinator lookup."""
        if self.coordinator.data is None:
            return None, None
        current_port_id = self._get_port_id_from_data(self._port)
        if not current_port_id:
            return None, None

        device = self.coordinator.get_device(self._device_serial)
        if not device:
            return None, None

        ports: list[Any] = []
        switch_ports = getattr(device, "switch_ports", [])
        if isinstance(switch_ports, list):
            ports.extend(switch_ports)
        appliance_ports = getattr(device, "appliance_ports", [])
        if isinstance(appliance_ports, list):
            ports.extend(appliance_ports)

        for port_data in ports:
            port = port_data.to_dict() if hasattr(port_data, "to_dict") else port_data
            if not isinstance(port, dict):
                continue
            if self._get_port_id_from_data(port) == current_port_id:
                return device, port
        return device, None

    @property
    @abstractmethod
    def native_value(self) -> Any:
        """Return the native value of the sensor."""
        # This must be implemented by subclasses
        pass


class MerakiSwitchPortSensor(MerakiSwitchPortBaseSensor):
    """Representation of a Meraki switch port status sensor."""

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device: MerakiDevice,
        port: dict[str, Any],
        config_entry: ConfigEntry,
        port_prefix: str = "port",
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator,
            device,
            port,
            config_entry,
            sensor_type="status",
            name_suffix=" status",
            port_prefix=port_prefix,
        )

    @property
    def native_value(self) -> str | None:
        """Return the state of the sensor (port status)."""
        return self._port.get("status")

    @property
    def icon(self) -> str | None:
        """Return the icon based on connection status."""
        status = self.native_value
        if status and status.lower() == "connected":
            return "mdi:ethernet"
        return "mdi:ethernet-cable-off"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        port_id = self._get_port_id_from_data(self._port)
        return {
            "name": self._port.get("name"),
            "enabled": self._port.get("enabled"),
            "speed": self._port.get("speed"),
            "duplex": self._port.get("duplex"),
            "vlan": self._port.get("vlan"),
            "type": self._port.get("type"),
            "poe_enabled": self._port.get("poeEnabled"),
            "port_id": port_id,
            "mac": self._device.mac,  # MAC is a device-level attribute
        }


class MerakiSwitchPortPowerSensor(MerakiSwitchPortBaseSensor):
    """Representation of a Meraki switch port power sensor."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "power"

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device: MerakiDevice,
        port: dict[str, Any],
        config_entry: ConfigEntry,
        port_prefix: str = "port",
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator,
            device,
            port,
            config_entry,
            sensor_type="power",
            name_suffix=" power",
            port_prefix=port_prefix,
        )

    @property
    def native_value(self) -> float:
        """Return the state of the sensor (power in Watts)."""
        power_usage_wh = self._port.get("powerUsageInWh", 0) or 0
        if power_usage_wh > 0:
            # FIX: Force 24h window (86400s) as discussed
            timespan = 86400
            # Power (W) = Energy (Wh) * 3600 (s/h) / Timespan (s)
            return round(float(power_usage_wh * 3600 / timespan), 2)
        return 0.0


class MerakiSwitchPortEnergySensor(MerakiSwitchPortBaseSensor):
    """Representation of a Meraki switch port energy sensor."""

    _attr_device_class: SensorDeviceClass | None = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement: str = UnitOfEnergy.WATT_HOUR
    _attr_state_class: SensorStateClass = SensorStateClass.TOTAL
    _attr_translation_key: str = "energy"

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device: MerakiDevice,
        port: dict[str, Any],
        config_entry: ConfigEntry,
        port_prefix: str = "port",
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator,
            device,
            port,
            config_entry,
            sensor_type="energy",
            name_suffix=" energy",
            port_prefix=port_prefix,
        )

    @property
    def native_value(self) -> float:
        """Return the state of the sensor (energy in Watt-hours)."""
        return round(float(self._port.get("powerUsageInWh", 0) or 0), 2)
