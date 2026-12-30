"""Number entities for Meraki uplink bandwidth."""

from __future__ import annotations

import copy
import logging

from homeassistant.components.number import NumberDeviceClass, NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfDataRate
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from ..coordinators import MerakiApplianceCoordinator
from ..core.entities.meraki_network_entity import MerakiNetworkEntity
from ..core.models.network import MerakiNetwork
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiUplinkBandwidthNumber(MerakiNetworkEntity, NumberEntity):
    """Representation of a Meraki uplink bandwidth number."""

    _attr_device_class = NumberDeviceClass.DATA_RATE
    _attr_entity_category = EntityCategory.CONFIG
    coordinator: MerakiApplianceCoordinator

    def __init__(
        self,
        coordinator: MerakiApplianceCoordinator,
        config_entry: ConfigEntry,
        network: MerakiNetwork,
        uplink: str,
        direction: str,
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, config_entry, network)
        self._uplink = uplink
        self._direction = direction
        self._attr_unique_id = (
            f"uplink_bandwidth_{self._network_id}_{self._uplink}_{self._direction}"
        )
        self._attr_name = (
            f"{self._uplink.capitalize()} {self._direction.capitalize()} Limit"
        )
        self._attr_native_unit_of_measurement = UnitOfDataRate.KILOBITS_PER_SECOND
        self._attr_native_min_value = 0
        self._attr_native_max_value = 1000000
        self._attr_native_step = 1
        self._update_internal_state()

    def _get_bandwidth_limits(self) -> dict[str, dict[str, int]] | None:
        """Extract bandwidth limits safely from dict or dataclass traffic shaping."""
        if not self.coordinator.data or not self._network_id:
            return None
        traffic_shaping = self.coordinator.data.get("traffic_shaping", {}).get(
            self._network_id
        )
        if not traffic_shaping:
            return None
        if isinstance(traffic_shaping, dict):
            return traffic_shaping.get("bandwidthLimits")
        return getattr(traffic_shaping, "bandwidth_limits", None)

    def _update_internal_state(self) -> None:
        """Update the internal state of the number unless pending."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            _LOGGER.debug(
                "Not updating state for %s because a pending update is registered",
                self.unique_id,
            )
            return
        limits = self._get_bandwidth_limits()
        if limits:
            uplink_limits = limits.get(self._uplink, {})
            value = uplink_limits.get(f"limit{self._direction.capitalize()}")
            self._attr_native_value = float(value) if value is not None else None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_internal_state()
        self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        """Update the current bandwidth limit with optimistic UI and rollback."""
        if not self._network_id:
            raise HomeAssistantError("Network ID is not available.")
        existing_limits = self._get_bandwidth_limits()
        if existing_limits is None:
            raise HomeAssistantError(
                f"Traffic shaping data unavailable for network {self._network_id}"
            )

        updated_limits = copy.deepcopy(existing_limits)
        updated_limits.setdefault(self._uplink, {})[
            f"limit{self._direction.capitalize()}"
        ] = int(value)
        network_id = self._network_id

        await async_optimistic_update(
            self,
            "_attr_native_value",
            value,
            lambda: self.coordinator.api.appliance.update_traffic_shaping(
                network_id=network_id,
                bandwidthLimits=updated_limits,
            ),
            f"updating {self._uplink} {self._direction} limit for {network_id}",
        )
