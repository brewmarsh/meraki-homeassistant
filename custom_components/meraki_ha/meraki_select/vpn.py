"""Select entity for controlling Meraki Site-to-Site VPN."""

from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from ..coordinators import MerakiMainCoordinator
from ..core.api import MerakiApiClientProtocol
from ..core.models.network import MerakiNetwork, MerakiVpn
from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiSelect
from ..helpers.device_info_helpers import resolve_device_info

_LOGGER = logging.getLogger(__name__)


class MerakiVpnSelect(MerakiSelect):
    """Representation of a Meraki VPN select entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        meraki_client: MerakiApiClientProtocol,
        config_entry: ConfigEntry,
        network_data: MerakiNetwork,
    ) -> None:
        """Initialize the Meraki VPN select entity."""
        super().__init__(coordinator)
        self._meraki_client = meraki_client
        self._config_entry = config_entry
        self._network_data = network_data
        self._network_id = network_data.id

        self.entity_description = SelectEntityDescription(
            key=f"vpn_status_{self._network_id}",
            name=f"{network_data.name} VPN Mode",
            icon="mdi:vpn",
        )

        self._attr_unique_id = f"meraki-network-{self._network_id}-vpn"
        self._attr_options: list[str] = []
        self._attr_current_option: str | None = None
        self._update_internal_state()

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return device information to link this entity to the network device."""
        return resolve_device_info(
            entity_data=self._network_data,
            config_entry=self._config_entry,
        )

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return self.coordinator.data is not None and super().available

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return
        self._update_internal_state()
        self.async_write_ha_state()

    def _update_internal_state(self) -> None:
        """Update the internal state of the select entity unless pending."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return
        options: list[str] = []
        current_option: str | None = None

        if self.coordinator.data and self.coordinator.data.get("vpn_status"):
            vpn_status = self.coordinator.data["vpn_status"].get(self._network_id)
            if vpn_status and isinstance(vpn_status, MerakiVpn):
                current_option = vpn_status.mode
                options = ["none", "spoke", "hub"]

        self._attr_current_option = current_option
        self._attr_options = options

    async def async_select_option(self, option: str) -> None:
        """Change the selected VPN mode with optimistic UI and rollback."""

        async def _call() -> None:
            await self._meraki_client.appliance.update_vpn_status(
                network_id=self._network_id,
                mode=option,
            )
            await self.coordinator.async_request_refresh()

        await async_optimistic_update(
            self,
            "_attr_current_option",
            option,
            _call,
            f"setting VPN mode to '{option}' for network {self._network_id}",
        )
