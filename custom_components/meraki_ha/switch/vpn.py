"""Switch for Meraki Site-to-Site VPN."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ..coordinators import MerakiSwitchCoordinator
from ..core.entities.meraki_network_entity import MerakiNetworkEntity
from ..core.models.network import MerakiNetwork
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiVPNSwitch(MerakiNetworkEntity, SwitchEntity):
    """Representation of a Meraki Site-to-Site VPN switch."""

    _attr_entity_category = EntityCategory.CONFIG
    coordinator: MerakiSwitchCoordinator

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        config_entry: ConfigEntry,
        network: MerakiNetwork,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, config_entry, network)
        self._attr_unique_id = f"vpn_{self._network_id}"
        self._attr_name = "Site-to-Site VPN"
        self._attr_has_entity_name = True
        self._update_internal_state()

    def _update_internal_state(self) -> None:
        """Update the internal state of the switch."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            _LOGGER.debug(
                "Not updating state for %s because a pending update is registered",
                self.unique_id,
            )
            return
        if not self.coordinator.data or not self._network_id:
            return
        vpn_status = self.coordinator.data.get("vpn_status", {}).get(self._network_id)
        if vpn_status:
            self._attr_is_on = vpn_status.mode != "none"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_internal_state()
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        if not self._network_id:
            return
        network_id = self._network_id
        await async_optimistic_update(
            self,
            "_attr_is_on",
            True,
            lambda: self.coordinator.api.appliance.update_vpn_status(
                network_id=network_id,
                mode="spoke",
            ),
            f"enabling Site-to-Site VPN for {network_id}",
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        if not self._network_id:
            return
        network_id = self._network_id
        await async_optimistic_update(
            self,
            "_attr_is_on",
            False,
            lambda: self.coordinator.api.appliance.update_vpn_status(
                network_id=network_id,
                mode="none",
            ),
            f"disabling Site-to-Site VPN for {network_id}",
        )
