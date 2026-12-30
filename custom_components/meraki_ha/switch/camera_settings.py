"""Base classes for Meraki camera switch entities."""

from __future__ import annotations

import dataclasses
import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback

from custom_components.meraki_ha.coordinators import MerakiSwitchCoordinator

from ..core.api import MerakiApiClientProtocol
from ..core.models.device import MerakiDevice
from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiEntity

_LOGGER = logging.getLogger(__name__)


class MerakiCameraSettingSwitchBase(MerakiEntity, SwitchEntity):
    """Base class for a Meraki Camera Setting Switch."""

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        meraki_client: MerakiApiClientProtocol,
        device_data: MerakiDevice,
        key: str,
        api_field: str | tuple[str, ...],
    ) -> None:
        """Initialize a camera setting switch."""
        super().__init__(coordinator)
        self.client = meraki_client
        self._device_data = device_data
        self._key = key
        self._api_fields: tuple[str, ...] = (
            (api_field,) if isinstance(api_field, str) else api_field
        )
        self._attr_unique_id = f"{device_data.serial}{self.__class__.__name__.lower()}"
        self._attr_is_on = False
        self._update_state()

    def _resolve_field_path(self, device: MerakiDevice, field_path: str) -> Any:
        """Traverse a dot-delimited field path on a device model."""
        value: Any = device
        for key in field_path.split("."):
            if isinstance(value, dict) and key in value:
                value = value[key]
            elif dataclasses.is_dataclass(value) and hasattr(value, key):
                value = getattr(value, key)
            else:
                return None
        return value

    def _get_value_from_device(self, device: MerakiDevice | None) -> bool:
        """Drill down into the device data to get the state value."""
        if device is None:
            return False
        for field_path in self._api_fields:
            value = self._resolve_field_path(device, field_path)
            if value is not None:
                return bool(value)
        return False

    def _update_state(self) -> None:
        """Update the internal state of the switch unless pending."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return
        if self._device_data.serial:
            device = self.coordinator.get_device(self._device_data.serial)
            if device is not None:
                self._device_data = device
            self._attr_is_on = self._get_value_from_device(device)
        else:
            self._attr_is_on = False

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state()
        self.async_write_ha_state()

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID that prevents platform collisions."""
        if (
            hasattr(self, "_device_data")
            and self._device_data
            and self._device_data.serial
        ):
            return (
                f"{self._device_data.serial}_{self.__class__.__name__.lower()}_"
                f"{self._key}"
            )
        return getattr(self, "_attr_unique_id", None)

    @property
    def is_on(self) -> bool | None:
        """Return the current state of the switch."""
        return self._attr_is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on optimistically."""
        await async_optimistic_update(
            self,
            "_attr_is_on",
            True,
            lambda: self._async_update_setting(True),
            f"enabling camera setting {self._key} for {self._device_data.serial}",
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off optimistically."""
        await async_optimistic_update(
            self,
            "_attr_is_on",
            False,
            lambda: self._async_update_setting(False),
            f"disabling camera setting {self._key} for {self._device_data.serial}",
        )

    async def _async_update_setting(self, is_on: bool) -> None:
        """Update the setting via the Meraki API."""
        raise NotImplementedError
