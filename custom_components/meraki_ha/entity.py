"""Base entity for all Meraki entities."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.device_tracker import ScannerEntity
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from .coordinators.base import MerakiBaseCoordinator

_LOGGER = logging.getLogger(__name__)


class MerakiEntity[T: "MerakiBaseCoordinator"](CoordinatorEntity[T]):
    """Base Cisco Meraki entity."""

    _attr_has_entity_name = True
    _was_unavailable: bool = False

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return consistent device information across all platforms."""
        from .helpers.device_info_helpers import resolve_device_info

        device_data = self.device_data
        if device_data:
            return resolve_device_info(
                device_data,
                self.coordinator.config_entry,
                hass=getattr(self.coordinator, "hass", None),
            )
        return getattr(self, "_attr_device_info", None)

    @property
    def _serial(self) -> str | None:
        """Extract the serial number from various possible attributes."""
        for attr in ("_device", "_device_data"):
            val = getattr(self, attr, None)
            if isinstance(val, dict) and "serial" in val:
                return val.get("serial")
            if hasattr(val, "serial"):
                return val.serial

        if hasattr(self, "_device_serial"):
            return self._device_serial

        return getattr(self, "serial", None)

    @property
    def device_data(self) -> Any | None:
        """Get the live device data from the coordinator."""
        serial = self._serial
        fallback_device = getattr(self, "_device", None)
        if fallback_device is None:
            fallback_device = getattr(self, "_device_data", None)

        if not serial:
            return fallback_device

        data = self.coordinator.data
        has_live_devices = isinstance(data, dict) and (
            "devices_by_serial" in data or "devices" in data
        )

        if hasattr(self.coordinator, "get_device"):
            device = self.coordinator.get_device(serial)
            if device is not None:
                return device

        if isinstance(data, dict):
            devices_map = data.get("devices_by_serial")
            if isinstance(devices_map, dict):
                return devices_map.get(serial)

            devices_list = data.get("devices")
            if isinstance(devices_list, list):
                for dev in devices_list:
                    if getattr(dev, "serial", None) == serial or (
                        isinstance(dev, dict) and dev.get("serial") == serial
                    ):
                        return dev
                return None

            if serial in data:
                return data[serial]

        if isinstance(data, list):
            for dev in data:
                if getattr(dev, "serial", None) == serial or (
                    isinstance(dev, dict) and dev.get("serial") == serial
                ):
                    return dev
            return None

        # Only fall back to initial snapshot before coordinator has loaded device lists
        return None if has_live_devices else fallback_device

    @property
    def available(self) -> bool:
        """Return True if the coordinator and underlying device are available."""
        if not super().available or not self.coordinator.data:
            return False

        if self._serial:
            device = self.device_data
            if device is None:
                return False

            status = (
                device.get("status")
                if isinstance(device, dict)
                else getattr(device, "status", None)
            )
            if status is None:
                return True
            return str(status).lower() in ("online", "alerting", "dormant")

        return True

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle coordinator updates and log availability transitions once."""
        currently_available = self.available
        if not currently_available and not self._was_unavailable:
            self._was_unavailable = True
            _LOGGER.debug("Entity %s is unavailable", self.entity_id or self.unique_id)
        elif currently_available and self._was_unavailable:
            self._was_unavailable = False
            _LOGGER.debug("Entity %s is back online", self.entity_id or self.unique_id)
        super()._handle_coordinator_update()

    @property
    def unique_id(self) -> str | None:
        """Return a stable unique ID for the entity."""
        if hasattr(self, "_attr_unique_id") and self._attr_unique_id is not None:
            return self._attr_unique_id

        serial = self._serial
        if (
            not serial
            and hasattr(self, "_network_id")
            and hasattr(self, "_ssid_number")
        ):
            serial = f"{self._network_id}ssid{self._ssid_number}"

        if serial:
            if (
                hasattr(self, "entity_description")
                and self.entity_description
                and self.entity_description.key
            ):
                return f"{serial}_{self.entity_description.key}"

            return f"{serial}_{self.__class__.__name__.lower()}"

        return None


class MerakiSensor[T: "MerakiBaseCoordinator"](MerakiEntity[T], SensorEntity):
    """Base Cisco Meraki sensor entity."""


class MerakiBinarySensor[T: "MerakiBaseCoordinator"](
    MerakiEntity[T], BinarySensorEntity
):
    """Base Cisco Meraki binary sensor entity."""


class MerakiSelect[T: "MerakiBaseCoordinator"](MerakiEntity[T], SelectEntity):
    """Base Cisco Meraki select entity."""


class MerakiSwitch[T: "MerakiBaseCoordinator"](MerakiEntity[T], SwitchEntity):
    """Base Cisco Meraki switch entity."""


class MerakiDeviceTracker[T: "MerakiBaseCoordinator"](MerakiEntity[T], ScannerEntity):
    """Base Cisco Meraki device tracker entity."""
