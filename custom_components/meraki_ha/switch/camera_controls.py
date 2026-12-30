"""Switch entities for controlling Meraki camera settings."""

from __future__ import annotations

from ..coordinators import MerakiSwitchCoordinator
from ..core.api import MerakiApiClientProtocol
from ..core.models.device import MerakiDevice
from .camera_settings import MerakiCameraSettingSwitchBase


class AnalyticsSwitch(MerakiCameraSettingSwitchBase):
    """Switch to control analytics on a Meraki camera."""

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        meraki_client: MerakiApiClientProtocol,
        device_data: MerakiDevice,
    ) -> None:
        """Initialize the analytics switch."""
        super().__init__(
            coordinator,
            meraki_client,
            device_data,
            "sense_enabled",
            (
                "sense_settings.senseEnabled",
                "sense_settings.sense_enabled",
                "sense_settings.camera_analyticsEnabled",
            ),
        )
        self._attr_name = "Analytics"
        self._attr_icon = "mdi:chart-bar"

    async def _async_update_setting(self, is_on: bool) -> None:
        """Update the setting via the Meraki API."""
        await self.client.camera.update_camera_sense_settings(
            serial=self._device_data.serial,
            sense_enabled=is_on,
        )
        await self.coordinator.async_request_refresh()
