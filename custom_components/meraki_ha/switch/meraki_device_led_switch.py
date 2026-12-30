"""Switch for controlling Meraki device LEDs."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ..coordinators import MerakiSwitchCoordinator
from ..core.models.device import MerakiDevice
from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiEntity

_LOGGER = logging.getLogger(__name__)


class MerakiDeviceLEDSwitch(MerakiEntity, SwitchEntity):
    """Switch for controlling Meraki device LEDs."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True
    _attr_icon = "mdi:led-on"

    coordinator: MerakiSwitchCoordinator

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        device_data: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator)
        self._device_serial: str | None = device_data.serial
        self._config_entry = config_entry
        self._attr_unique_id = f"{self._device_serial}_led_control"
        self._attr_name = "LED Control"
        self._update_state()

    @callback
    def _update_state(self) -> None:
        """Update the state of the switch."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return

        device = self.device_data
        management_interface = None
        if device:
            management_interface = (
                device.get("management_interface")
                if isinstance(device, dict)
                else getattr(device, "management_interface", None)
            )

        if management_interface:
            self._attr_is_on = (
                management_interface.get("ledLights", True)
                if isinstance(management_interface, dict)
                else getattr(management_interface, "ledLights", True)
            )
        else:
            self._attr_is_on = True

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state()
        super()._handle_coordinator_update()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the LEDs on."""
        await self._async_set_led_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the LEDs off."""
        await self._async_set_led_state(False)

    async def _async_set_led_state(self, enabled: bool) -> None:
        """Update the LED state via API with optimistic UI and rollback."""
        if not self._device_serial:
            return
        serial = self._device_serial
        await async_optimistic_update(
            self,
            "_attr_is_on",
            enabled,
            lambda: self.coordinator.api.devices.update_device_management_interface(
                serial=serial,
                ledLights=enabled,
            ),
            f"updating LED state for {serial}",
        )

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return super().available
