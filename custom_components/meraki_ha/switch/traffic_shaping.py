"""Switch for Meraki Traffic Shaping."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback

from ..coordinators import MerakiSwitchCoordinator
from ..core.entities.meraki_network_entity import MerakiNetworkEntity
from ..core.models.network import MerakiTrafficShaping
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiTrafficShapingSwitch(MerakiNetworkEntity, SwitchEntity):
    """Representation of a Meraki Traffic Shaping switch."""

    coordinator: MerakiSwitchCoordinator
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        config_entry: ConfigEntry,
        network_id: str,
        traffic_shaping: MerakiTrafficShaping,
    ) -> None:
        """Initialize the switch."""
        network = coordinator.get_network(network_id)
        if not network:
            raise ValueError(f"Network {network_id} not found")

        super().__init__(coordinator, config_entry, network)
        self._traffic_shaping = traffic_shaping
        self._attr_unique_id = f"{network_id}_traffic_shaping_switch"
        self._attr_name = "Traffic Shaping"
        self._update_internal_state()

    def _update_internal_state(self) -> None:
        """Update the internal state of the switch."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            _LOGGER.debug(
                "Not updating state for %s because a pending update is registered",
                self.unique_id,
            )
            return
        self._attr_is_on = self._traffic_shaping.enabled

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if not self.coordinator.data:
            return
        traffic_shaping_by_network = self.coordinator.data.get("traffic_shaping", {})
        if self._network_id in traffic_shaping_by_network:
            self._traffic_shaping = traffic_shaping_by_network[self._network_id]
            self._update_internal_state()
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        await async_optimistic_update(
            self,
            "_attr_is_on",
            True,
            lambda: self.coordinator.api.appliance.update_traffic_shaping(
                network_id=self._network_id or "",
                enabled=True,
            ),
            f"enabling traffic shaping for {self._network_id}",
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await async_optimistic_update(
            self,
            "_attr_is_on",
            False,
            lambda: self.coordinator.api.appliance.update_traffic_shaping(
                network_id=self._network_id or "",
                enabled=False,
            ),
            f"disabling traffic shaping for {self._network_id}",
        )
