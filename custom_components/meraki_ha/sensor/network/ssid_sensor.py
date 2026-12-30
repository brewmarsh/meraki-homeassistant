"""Data-driven sensor and binary sensor entities for Meraki SSIDs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from custom_components.meraki_ha.const.integration import DOMAIN

from ...coordinators import MerakiMainCoordinator
from ...entity import MerakiEntity
from .ssid_descriptions import (
    SSID_CLIENT_COUNT_DESCRIPTION,
    SSID_SENSOR_DESCRIPTIONS,
    SSID_SENSOR_DESCRIPTIONS_BY_KEY,
    MerakiSsidSensorEntityDescription,
)

__all__ = [
    "MerakiSSIDAvailabilityBinarySensor",
    "MerakiSSIDClientCountSensor",
    "MerakiSSIDSensor",
    "MerakiSsidSensorEntityDescription",
    "SSID_CLIENT_COUNT_DESCRIPTION",
    "SSID_SENSOR_DESCRIPTIONS",
    "SSID_SENSOR_DESCRIPTIONS_BY_KEY",
]


def _lookup_ssid(
    coordinator: Any, network_id: str | None, ssid_number: Any
) -> dict[str, Any] | None:
    """Retrieve the latest SSID dict from coordinator data."""
    if not coordinator or not coordinator.data:
        return None
    if hasattr(coordinator, "get_ssid"):
        result = coordinator.get_ssid(network_id, ssid_number)
        if isinstance(result, dict):
            return result
    wireless = coordinator.data.get("wireless_settings")
    if isinstance(wireless, dict):
        for ssid in wireless.get(network_id) or []:
            if isinstance(ssid, dict) and str(ssid.get("number")) == str(ssid_number):
                return ssid
    for ssid in coordinator.data.get("ssids") or []:
        if (
            isinstance(ssid, dict)
            and ssid.get("networkId") == network_id
            and str(ssid.get("number")) == str(ssid_number)
        ):
            return ssid
    return None


def _lookup_rf_profile(
    coordinator: Any, network_id: str | None, fallback: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Retrieve the RF profile for the SSID's network."""
    if not coordinator or not coordinator.data:
        return fallback
    rf_profiles = coordinator.data.get("rf_profiles")
    if isinstance(rf_profiles, dict):
        net_profiles = rf_profiles.get(network_id)
        if net_profiles:
            return next(iter(net_profiles), fallback)
    return fallback


class MerakiSSIDSensor(MerakiEntity, SensorEntity):
    """Data-driven sensor for a Meraki SSID property."""

    entity_description: MerakiSsidSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
        description: MerakiSsidSensorEntityDescription,
        rf_profile: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the SSID sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._config_entry = config_entry
        self._ssid_data = ssid_data
        self._rf_profile = rf_profile
        self._network_id: str | None = ssid_data.get("networkId")
        self._ssid_number: Any = ssid_data.get("number")

        ssid_name = ssid_data.get("name") or f"SSID {self._ssid_number}"
        self._attr_name = f"SSID {ssid_name} {description.name}"
        self._attr_unique_id = (
            f"{self._network_id}_ssid_{self._ssid_number}_{description.key}"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"network_{self._network_id}")},
        )
        self._update_state()

    @property
    def available(self) -> bool:
        """Return True if the coordinator is healthy and the SSID is enabled."""
        if not super().available or self.coordinator.data is None:
            return False
        current = _lookup_ssid(self.coordinator, self._network_id, self._ssid_number)
        return current is not None and bool(current.get("enabled", False))

    @callback
    def _update_state(self) -> None:
        """Compute native value and attributes from the latest SSID data."""
        current = (
            _lookup_ssid(self.coordinator, self._network_id, self._ssid_number)
            or self._ssid_data
        )
        self._ssid_data = current
        self._rf_profile = _lookup_rf_profile(
            self.coordinator, self._network_id, self._rf_profile
        )
        self._attr_native_value = self.entity_description.value_fn(
            current, self._rf_profile
        )
        network = (
            self.coordinator.get_network(self._network_id) if self._network_id else None
        )
        attrs: dict[str, Any] = {
            "network_id": self._network_id,
            "network_name": network.name if network else None,
            "ssid_number": self._ssid_number,
            "ssid_name": current.get("name"),
            "enabled": current.get("enabled", False),
            "auth_mode": current.get("authMode"),
        }
        if self.entity_description.extra_attrs_fn:
            attrs.update(self.entity_description.extra_attrs_fn(current))
        self._attr_extra_state_attributes = attrs

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return
        self._update_state()
        self.async_write_ha_state()


class MerakiSSIDClientCountSensor(MerakiSSIDSensor):
    """Sensor for the active client count on a Meraki SSID."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
    ) -> None:
        """Initialize the SSID client count sensor."""
        super().__init__(
            coordinator, config_entry, ssid_data, SSID_CLIENT_COUNT_DESCRIPTION
        )

    @callback
    def _update_state(self) -> None:
        """Update client count with fallback counting from coordinator clients."""
        super()._update_state()
        if self._attr_native_value is not None:
            return
        clients = (
            self.coordinator.data.get("clients", []) if self.coordinator.data else []
        )
        ssid_name = self._ssid_data.get("name")
        if not isinstance(clients, list) or not ssid_name:
            self._attr_native_value = 0
            return
        self._attr_native_value = sum(
            1
            for client in clients
            if isinstance(client, dict)
            and client.get("networkId") == self._network_id
            and client.get("ssid") == ssid_name
            and str(client.get("status") or "").lower() == "online"
        )


class MerakiSSIDAvailabilityBinarySensor(MerakiEntity, BinarySensorEntity):
    """Binary sensor representing whether a Meraki SSID is enabled."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_icon = "mdi:check-circle-outline"

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
    ) -> None:
        """Initialize the SSID availability binary sensor."""
        super().__init__(coordinator)
        self._config_entry = config_entry
        self._ssid_data = ssid_data
        self._network_id: str | None = ssid_data.get("networkId")
        self._ssid_number: Any = ssid_data.get("number")
        ssid_name = ssid_data.get("name") or f"SSID {self._ssid_number}"
        self._attr_name = f"SSID {ssid_name} Availability"
        self._attr_unique_id = (
            f"{self._network_id}_ssid_{self._ssid_number}_availability"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"network_{self._network_id}")},
        )
        self._attr_is_on = bool(ssid_data.get("enabled", False))

    @property
    def available(self) -> bool:
        """Stay available even when the SSID is disabled so state reads Off."""
        if not super().available or self.coordinator.data is None:
            return False
        return (
            _lookup_ssid(self.coordinator, self._network_id, self._ssid_number)
            is not None
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Update binary state from coordinator data."""
        if self.coordinator.data is None:
            return
        current = _lookup_ssid(self.coordinator, self._network_id, self._ssid_number)
        if current is not None:
            self._ssid_data = current
            self._attr_is_on = bool(current.get("enabled", False))
        self.async_write_ha_state()
