"""Switch for a Meraki VLAN's DHCP handling."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.entity import EntityCategory

from ..coordinators import MerakiSwitchCoordinator
from ..core.entities.meraki_vlan_entity import MerakiVLANEntity
from ..core.models.network import MerakiVlan
from ..core.utils.entity_id_utils import get_vlan_entity_id
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiVLANDHCPSwitch(MerakiVLANEntity, SwitchEntity):
    """Representation of a Meraki VLAN's DHCP handling switch."""

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        config_entry: ConfigEntry,
        network_id: str,
        vlan: MerakiVlan,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, config_entry, network_id, vlan)
        if not self._network_id:
            raise ValueError("Network ID cannot be None for a VLAN entity")
        vlan_id = self._vlan.id
        if not vlan_id:
            raise ValueError("VLAN ID should not be None here")

        self._attr_name = f"{vlan.name} (VLAN {vlan_id}) DHCP"
        self._attr_has_entity_name = False
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_unique_id = get_vlan_entity_id(
            self._network_id, vlan_id, "dhcp_handling"
        )
        self._update_internal_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes for the VLAN DHCP switch."""
        attrs = super().extra_state_attributes
        attrs.update(
            {
                "vlan_id": self._vlan.id,
                "vlan_name": self._vlan.name,
                "subnet": self._vlan.subnet,
                "gateway": self._vlan.appliance_ip,
            }
        )
        return attrs

    def _update_internal_state(self) -> None:
        """Update the internal state of the switch."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            _LOGGER.debug(
                "Not updating state for %s because a pending update is registered",
                self.unique_id,
            )
            return
        self._attr_is_on = self._vlan.dhcp_handling == "Run a DHCP server"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if not self.coordinator.data:
            return
        vlans_data = self.coordinator.data.get("vlans", {})
        if not isinstance(vlans_data, dict):
            return
        vlans = vlans_data.get(self._network_id, [])
        if not isinstance(vlans, list):
            return

        for vlan in vlans:
            if vlan and getattr(vlan, "id", None) == self._vlan.id:
                self._vlan = vlan
                break
        self._update_internal_state()
        self.async_write_ha_state()

    async def _async_set_dhcp(self, enabled: bool) -> None:
        """Set VLAN DHCP handling mode with optimistic UI and rollback."""
        vlan_id = self._vlan.id
        if not vlan_id or not self._network_id:
            _LOGGER.error("Cannot update DHCP for VLAN without network or VLAN ID")
            return
        mode = "Run a DHCP server" if enabled else "Do not respond to DHCP requests"
        await async_optimistic_update(
            self,
            "_attr_is_on",
            enabled,
            lambda: self.coordinator.api.appliance.update_network_vlan(
                network_id=self._network_id or "",
                vlan_id=vlan_id,
                dhcpHandling=mode,
            ),
            f"setting DHCP handling for VLAN {vlan_id}",
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        await self._async_set_dhcp(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await self._async_set_dhcp(False)
