"""Base class for Meraki MT binary sensor entities."""

import logging
from typing import Any, cast

from homeassistant.components.binary_sensor import (
    BinarySensorEntityDescription,
)
from homeassistant.core import callback

try:
    from homeassistant.helpers.typing import Undefined
except ImportError:  # Home Assistant < 2026.12
    from homeassistant.helpers.typing import (  # type: ignore[attr-defined,no-redef]
        UNDEFINED as Undefined,
    )

from ...coordinators import MerakiSensorCoordinator as MerakiDataCoordinator
from ...core.models.device import MerakiDevice
from ...entity import MerakiBinarySensor

_LOGGER = logging.getLogger(__name__)


class MerakiMtBinarySensor(MerakiBinarySensor):
    """Representation of a Meraki MT binary sensor."""

    def __init__(
        self,
        coordinator: MerakiDataCoordinator,
        device: MerakiDevice,
        entity_description: BinarySensorEntityDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator)
        self._device = device
        self.entity_description = entity_description
        self._attr_has_entity_name = True
        if self.entity_description.name is not Undefined:
            self._attr_name = cast(str | None, self.entity_description.name)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            return

        # Use the optimized coordinator helper
        if hasattr(self.coordinator, "get_device"):
            if device := self.coordinator.get_device(self._device.serial):
                self._device = device
                self.async_write_ha_state()
                return

        # Fallback to manual loop
        for device in self.coordinator.data.get("devices", []):
            if device.serial == self._device.serial:
                self._device = device
                self.async_write_ha_state()
                return

    def _get_metric_data(self) -> dict[str, Any] | None:
        """Return the dictionary containing data for the configured metric."""
        if self.coordinator.data is None:
            return None
        readings = self._device.readings
        if not isinstance(readings, list):
            return None

        for reading in readings:
            if reading.get("metric") == self.entity_description.key:
                metric_data = reading.get(self.entity_description.key)
                if isinstance(metric_data, dict):
                    return metric_data
        return None

    @property
    def is_on(self) -> bool | None:
        """Return true if the binary sensor is on."""
        # 1. Try to extract from raw readings (latest data)
        metric_data = self._get_metric_data()
        if metric_data:
            # Map metric to the key holding its value in the Meraki API response
            key_map = {
                "water": "present",
                "door": "open",
            }
            value_key = key_map.get(self.entity_description.key)
            if value_key:
                val = metric_data.get(value_key)
                if isinstance(val, bool):
                    last_reported = metric_data.get("last_reported")
                    self._attr_extra_state_attributes = {
                        "last_reported": str(last_reported)
                        if last_reported is not None
                        else None,
                    }
                    return val

        # 2. Fallback to dataclass attributes (processed data)
        # Map HA key to dataclass attribute name
        attr_map = {
            "door": "door_open",
            "water": "water_present",
        }
        attr_name = attr_map.get(self.entity_description.key)
        if attr_name and hasattr(self._device, attr_name):
            return getattr(self._device, attr_name)

        return None

    @property
    def available(self) -> bool:
        """Return if the sensor is available."""
        if self.coordinator.data is None:
            return False
        # The sensor is available if there is a valid dict reading for its metric.
        return self._get_metric_data() is not None
