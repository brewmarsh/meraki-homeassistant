"""Meraki reboot button entity."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ..const.device import DEFAULT_CAPS, DEVICE_CAPABILITIES
from ..entity import MerakiEntity

if TYPE_CHECKING:
    from ..coordinators import MerakiDeviceCoordinator
    from ..core.models.device import MerakiDevice
    from ..services.device_control_service import DeviceControlService

_LOGGER = logging.getLogger(__name__)


def _resolve_capabilities(model: str) -> list[str]:
    """Resolve static capabilities by exact or longest prefix match."""
    if not model:
        return DEFAULT_CAPS
    if model in DEVICE_CAPABILITIES:
        return DEVICE_CAPABILITIES[model]
    base_model = model.split("-")[0].split(" ")[0]
    if base_model in DEVICE_CAPABILITIES:
        return DEVICE_CAPABILITIES[base_model]
    for prefix in sorted(DEVICE_CAPABILITIES, key=len, reverse=True):
        if model.startswith(prefix):
            return DEVICE_CAPABILITIES[prefix]
    return DEFAULT_CAPS


class MerakiRebootButton(MerakiEntity, ButtonEntity):
    """A button to reboot a Meraki device."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: MerakiDeviceCoordinator,
        control_service: DeviceControlService,
        device: MerakiDevice,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the reboot button."""
        super().__init__(coordinator)
        self._control_service = control_service
        self._device = device
        self._config_entry = config_entry
        self._attr_name = "Reboot"
        if serial := getattr(device, "serial", None):
            self._attr_unique_id = f"{serial}_merakirebootbutton"

    @property
    def available(self) -> bool:
        """Return True if coordinator succeeded, device exists, and supports reboot."""
        if not self.coordinator.last_update_success or not self.coordinator.data:
            return False

        if not self._serial or self.device_data is None:
            return False

        model_str = (
            self._device.get("model", "")
            if isinstance(self._device, dict)
            else getattr(self._device, "model", "")
        ) or ""
        return "reboot" in _resolve_capabilities(model_str)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if device := self.device_data:
            self._device = device
        super()._handle_coordinator_update()

    async def async_press(self) -> None:
        """Handle the button press."""
        if serial := self._serial:
            await self._control_service.async_reboot(serial)
