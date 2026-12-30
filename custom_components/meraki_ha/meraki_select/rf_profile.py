"""Select entity for controlling Meraki RF Profiles."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from custom_components.meraki_ha.const.integration import DOMAIN

from ..coordinators import MerakiMainCoordinator
from ..core.api import MerakiApiClientProtocol
from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiSelect

_LOGGER = logging.getLogger(__name__)


class MerakiRFProfileSelect(MerakiSelect):
    """Representation of a Meraki RF Profile select entity."""

    coordinator: MerakiMainCoordinator
    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        meraki_client: MerakiApiClientProtocol,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
    ) -> None:
        """Initialize the Meraki RF Profile select entity."""
        super().__init__(coordinator)
        self._meraki_client = meraki_client
        self._config_entry = config_entry
        self._ssid_data = ssid_data
        self._network_id = ssid_data["networkId"]
        self._ssid_number = ssid_data["number"]
        self._ssid_name = ssid_data.get("name")

        self.entity_description = SelectEntityDescription(
            key=f"{self._network_id}ssid{self._ssid_number}_rf_profile",
            name="RF profile",
            icon="mdi:wifi-cog",
        )

        network = coordinator.get_network(self._network_id)
        network_name = network.name if network else f"Network {self._network_id}"
        self._attr_name = f"{network_name} {self._ssid_name} RF Profile"
        self._attr_unique_id = (
            f"meraki-network-{self._network_id}-ssid-{self._ssid_number}-rf-profile"
        )
        self._attr_options: list[str] = []
        self._attr_current_option: str | None = None
        self._update_internal_state()

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return device information to link this entity to the Network device."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{self._network_id}")},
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
        """Update options and selected RF profile unless pending."""
        options = ["None"]
        profile_map: dict[str, str] = {}
        if self.coordinator.data:
            rf_profiles = self.coordinator.data.get("rf_profiles", {}).get(
                self._network_id, []
            )
            profile_map = {
                p["name"]: p["id"] for p in rf_profiles if "name" in p and "id" in p
            }
            options.extend(sorted(profile_map.keys()))

        self._attr_options = options
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return

        current_option = "None"
        current_ssid = self.coordinator.get_ssid(
            self._network_id, int(self._ssid_number)
        )
        if current_ssid and (profile_id := current_ssid.get("rfProfileId")):
            for name, prof_id in profile_map.items():
                if prof_id == profile_id:
                    current_option = name
                    break
        self._attr_current_option = current_option

    async def async_select_option(self, option: str) -> None:
        """Change the selected RF profile with optimistic UI and rollback."""
        rf_profiles = (
            (self.coordinator.data or {})
            .get("rf_profiles", {})
            .get(self._network_id, [])
        )
        profile_id = None
        if option != "None":
            profile_id = next(
                (p["id"] for p in rf_profiles if p.get("name") == option), None
            )

        async def _call() -> None:
            await self._meraki_client.wireless.update_network_wireless_ssid(
                network_id=self._network_id,
                number=self._ssid_number,
                rfProfileId=profile_id,
            )
            await self.coordinator.async_request_refresh()

        await async_optimistic_update(
            self,
            "_attr_current_option",
            option,
            _call,
            f"setting RF profile to '{option}' for SSID {self._ssid_number}",
        )
