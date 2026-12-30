"""Platform for Meraki traffic shaping sensors."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ...coordinators import MerakiMainCoordinator
from ...core.entities.meraki_network_entity import MerakiNetworkEntity
from ...core.models.network import MerakiNetwork


class TrafficShapingSensor(MerakiNetworkEntity, SensorEntity):
    """Representation of a sensor that shows traffic shaping settings."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        network_id: str,
    ) -> None:
        """Initialize the sensor."""
        network: MerakiNetwork | None = next(
            (net for net in coordinator.data["networks"] if net.id == network_id),
            None,
        )
        if network is None:
            raise ValueError(f"Network {network_id} not found in coordinator data")

        super().__init__(coordinator, config_entry, network)
        self._attr_unique_id = f"meraki-network-{network_id}-traffic-shaping"
        self._attr_name = f"{network.name} Traffic Shaping"
        self._attr_native_value = "Unknown"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if not self.coordinator.data:
            return
        traffic_shaping = self.coordinator.data.get("traffic_shaping", {}).get(
            self._network_id
        )
        if isinstance(traffic_shaping, dict):
            enabled = bool(traffic_shaping.get("enabled"))
        elif traffic_shaping is not None:
            enabled = bool(getattr(traffic_shaping, "enabled", False))
        else:
            enabled = False
        self._attr_native_value = "Enabled" if enabled else "Disabled"
        self.async_write_ha_state()
