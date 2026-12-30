"""Base class for Meraki MT sensor entities."""

from __future__ import annotations

import logging
from typing import Any, cast

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorEntityDescription,
)
from homeassistant.core import callback

try:
    from homeassistant.helpers.typing import Undefined
except ImportError:  # Home Assistant < 2026.12
    from homeassistant.helpers.typing import (  # type: ignore[attr-defined,no-redef]
        UNDEFINED as Undefined,
    )

from ...coordinators import MerakiSensorCoordinator
from ...core.models.device import MerakiDevice
from ...entity import MerakiSensor

_LOGGER = logging.getLogger(__name__)


class MerakiMtSensor(MerakiSensor, RestoreSensor):
    """Representation of a Meraki MT sensor."""

    _attr_native_value: str | float | bool | None

    def __init__(
        self,
        coordinator: MerakiSensorCoordinator,
        device: MerakiDevice,
        entity_description: SensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._device = device
        self.entity_description = entity_description

        self._attr_has_entity_name = True

        if self.entity_description.name is not Undefined:
            self._attr_name = cast(str | None, self.entity_description.name)

        self._attr_native_value = None
        self._meraki_metric_key = self._translate_ha_key(self.entity_description.key)
        self._update_native_value()

    def _translate_ha_key(self, ha_key: str) -> str:
        translations = {"pm2_5": "pm25"}
        return translations.get(ha_key, ha_key)

    def _maybe_get_value(self, value: Any) -> Any | None:
        return value if value is not Undefined else None

    async def async_added_to_hass(self) -> None:
        """Restore previous sensor value only when fresh coordinator data is absent."""
        await super().async_added_to_hass()
        if self._attr_native_value is not None:
            return
        if (last_sensor_data := await self.async_get_last_sensor_data()) is not None:
            value = last_sensor_data.native_value
            if value is not Undefined:
                if isinstance(value, (str, float, bool)):
                    self._attr_native_value = value
                elif isinstance(value, int):
                    self._attr_native_value = float(value)

    def _get_readings_list(self) -> list[dict[str, Any]] | None:
        if not self.coordinator.data or not self._serial:
            return None
        readings_map = self.coordinator.data.get("sensor_readings")
        if not isinstance(readings_map, dict):
            return None
        return readings_map.get(self._serial)

    def _fuzzy_match_metric(self, metric: str, target: str) -> bool:
        if not metric or not target:
            return False
        m_clean = str(metric).lower().replace("_", "")
        t_clean = str(target).lower().replace("_", "")
        return m_clean == t_clean or (t_clean == "realpower" and m_clean == "power")

    def _extract_from_readings_robustly(self) -> Any | None:
        readings = self._get_readings_list()
        if not readings:
            return None

        target_key = self.entity_description.key

        for reading in readings:
            metric = reading.get("metric")
            if self._fuzzy_match_metric(metric, target_key):
                payload = reading.get(metric)
                if isinstance(payload, dict):
                    for val_key in [
                        "concentration",
                        "celsius",
                        "relativePercentage",
                        "percentage",
                        "level",
                        "draw",
                        "kWh",
                        "present",
                        "pressType",
                        "factor",
                    ]:
                        if val_key in payload:
                            return self._maybe_get_value(payload[val_key])

                    if "ambient" in payload and isinstance(payload["ambient"], dict):
                        return self._maybe_get_value(payload["ambient"].get("level"))

        return None

    def _update_native_value(self) -> None:
        self._attr_native_value = None

        # BUG FIX: Use 'is not None' to allow 0.0 values!
        value = self._extract_from_readings_robustly()
        if value is not None:
            self._attr_native_value = value
            return

        target_key = self.entity_description.key

        # Convert target_key from camelCase to snake_case if needed
        import re

        snake_target = re.sub(r"(?<!^)(?=[A-Z])", "_", target_key).lower()

        metric_aliases: dict[str, tuple[str, ...]] = {
            "energy": ("energy_kWh", "energy"),
            "energy_kwh": ("energy_kWh", "energy"),
            "door": ("door_open",),
            "noise": ("ambient_noise",),
            "realPower": ("real_power",),
            "real_power": ("real_power",),
            "powerFactor": ("power_factor",),
            "power_factor": ("power_factor",),
        }

        fallback_keys = [
            target_key,
            snake_target,
            target_key.replace("_", ""),
            *metric_aliases.get(target_key, ()),
            *metric_aliases.get(snake_target, ()),
        ]

        for fk in fallback_keys:
            # Try attribute access first (for dataclasses)
            val = self._maybe_get_value(getattr(self._device, fk, Undefined))
            if val is not None:
                self._attr_native_value = val
                return

            # Fallback to dict access (for backward compatibility or nested data)
            if isinstance(self._device, dict):
                val = self._maybe_get_value(self._device.get(fk, Undefined))
                if val is not None:
                    self._attr_native_value = val
                    return

    @callback
    def _handle_coordinator_update(self) -> None:
        if device := self.device_data:
            self._device = device
            self._update_native_value()
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> str | float | bool | None:
        """Return the native value of the sensor."""
        return self._attr_native_value

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        if not super().available:
            return False
        if self.native_value is not None:
            return True
        readings = self._get_readings_list()
        if readings:
            target_key = self.entity_description.key
            for reading in readings:
                if self._fuzzy_match_metric(reading.get("metric"), target_key):
                    return True
        return False
