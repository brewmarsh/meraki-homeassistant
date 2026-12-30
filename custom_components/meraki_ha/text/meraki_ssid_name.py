"""Text entity for controlling Meraki SSID Name."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.text import TextEntity, TextEntityDescription, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from custom_components.meraki_ha.const.integration import DOMAIN

from ..coordinators import MerakiWirelessCoordinator
from ..core.api import MerakiApiClientProtocol
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiSSIDNameText(CoordinatorEntity[MerakiWirelessCoordinator], TextEntity):
    """Representation of a Meraki SSID Name text entity."""

    coordinator: MerakiWirelessCoordinator
    _attr_mode = TextMode.TEXT
    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MerakiWirelessCoordinator,
        meraki_client: MerakiApiClientProtocol,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
    ) -> None:
        """Initialize the Meraki SSID Name text entity."""
        super().__init__(coordinator)
        self._meraki_client = meraki_client
        self._config_entry = config_entry
        self._ssid_data = ssid_data

        self._network_id: str | None = ssid_data.get("networkId")
        self._ssid_number: Any | None = ssid_data.get("number")

        network = (
            coordinator.get_network(self._network_id) if self._network_id else None
        )
        network_name = network.name if network else f"Network {self._network_id}"
        self.entity_description = TextEntityDescription(
            key=f"{self._network_id}ssid{self._ssid_number}_ssid_name",
            name=f"{network_name} SSID {ssid_data.get('name')} name",
            icon="mdi:form-textbox",
            native_min=1,
            native_max=32,
        )

        self._attr_name = None
        self._attr_unique_id = f"{self._network_id}ssid{self._ssid_number}_name_text"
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
        if self.coordinator.data is None or not super().available:
            return False
        return self._get_current_ssid_data() is not None

    def _get_current_ssid_data(self) -> dict[str, Any] | None:
        """Retrieve the latest data for this SSID from the coordinator."""
        if not self.coordinator.data or "ssids" not in self.coordinator.data:
            return None
        for ssid in self.coordinator.data["ssids"]:
            if ssid.get("networkId") == self._network_id and str(
                ssid.get("number")
            ) == str(self._ssid_number):
                return ssid
        return None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return
        self._update_internal_state()
        self.async_write_ha_state()

    def _update_internal_state(self) -> None:
        """Update the internal state of the text entity unless pending."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return

        current_ssid_data = self._get_current_ssid_data()
        self._attr_native_value = (
            current_ssid_data.get("name") if current_ssid_data else None
        )

    async def async_set_value(self, value: str) -> None:
        """Change the SSID name with optimistic UI and rollback."""
        if self._network_id is None or self._ssid_number is None:
            _LOGGER.error(
                "Cannot update SSID name for %s: Missing networkId or SSID number.",
                self.entity_id or self._attr_unique_id,
            )
            return

        network_id = self._network_id
        ssid_number = str(self._ssid_number)

        async def _call() -> None:
            await self._meraki_client.wireless.update_network_wireless_ssid(
                network_id=network_id,
                number=ssid_number,
                name=value,
            )
            await self.coordinator.async_request_refresh()

        await async_optimistic_update(
            self,
            "_attr_native_value",
            value,
            _call,
            f"setting SSID name to '{value}'",
        )
