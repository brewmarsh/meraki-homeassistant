"""Universal Discovery Handler for Meraki devices."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_CAMERA_ENTITIES,
    CONF_ENABLE_DEVICE_SENSORS,
    CONF_ENABLE_DEVICE_STATUS,
    CONF_ENABLE_PORT_SENSORS,
    DEFAULT_ENABLE_CAMERA_ENTITIES,
    DEFAULT_ENABLE_DEVICE_SENSORS,
    DEFAULT_ENABLE_DEVICE_STATUS,
    DEFAULT_ENABLE_PORT_SENSORS,
)
from custom_components.meraki_ha.const.device import (
    DEFAULT_CAPS,
    DEVICE_CAPABILITIES,
)

from ...binary_sensor.device.meraki_mt_binary_base import MerakiMtBinarySensor
from ...binary_sensor.device.status import MerakiConnectivityBinarySensor
from ...button.device.mt15_refresh_data import MerakiMt15RefreshDataButton
from ...button.reboot import MerakiRebootButton
from ...descriptions import (
    MT_BATTERY_DESCRIPTION,
    MT_BUTTON_DESCRIPTION,
    MT_CO2_DESCRIPTION,
    MT_DOOR_DESCRIPTION,
    MT_HUMIDITY_DESCRIPTION,
    MT_NOISE_DESCRIPTION,
    MT_PM25_DESCRIPTION,
    MT_SIGNAL_STRENGTH_DESCRIPTION,
    MT_TEMPERATURE_DESCRIPTION,
    MT_TVOC_DESCRIPTION,
    MT_WATER_DESCRIPTION,
)
from ...sensor.device.device_status import MerakiDeviceStatusSensor
from ...sensor.device.meraki_mt_base import MerakiMtSensor
from ...sensor.device.poe_usage import MerakiPoeUsageSensor
from ...switch.mt40_power_outlet import MerakiMt40PowerOutlet
from ...update import MerakiUpdateEntity
from ..providers import (
    AppliancePortProvider,
    CameraAnalyticsProvider,
    CameraStreamProvider,
    MT40PowerMonitorProvider,
    PhysicalSensorProvider,
    UplinkPerformanceProvider,
    UplinkProvider,
    WirelessRadioProvider,
)
from .base import BaseDeviceHandler

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity import Entity

    from ...coordinators import (
        MerakiDeviceCoordinator,
        MerakiMainCoordinator,
        MerakiSensorCoordinator,
    )
    from ...core.models.device import MerakiDevice
    from ...services.camera_service import CameraService
    from ...services.device_control_service import DeviceControlService
    from ...services.network_control_service import NetworkControlService


_LOGGER = logging.getLogger(__name__)

SPECIAL_HANDLERS: set[type] = {
    MerakiRebootButton,
    MerakiMt15RefreshDataButton,
    MerakiMt40PowerOutlet,
}


class UniversalHandler(BaseDeviceHandler):
    """Universal handler for all Meraki devices."""

    # Mapping of capability strings to entity descriptions, classes, or providers
    CAP_TO_ENTITY: dict[str, Any] = {
        "temperature": MT_TEMPERATURE_DESCRIPTION,
        "humidity": MT_HUMIDITY_DESCRIPTION,
        "battery": MT_BATTERY_DESCRIPTION,
        "signal_strength": MT_SIGNAL_STRENGTH_DESCRIPTION,
        "co2": MT_CO2_DESCRIPTION,
        "tvoc": MT_TVOC_DESCRIPTION,
        "pm25": MT_PM25_DESCRIPTION,
        "noise": MT_NOISE_DESCRIPTION,
        "button_press": MT_BUTTON_DESCRIPTION,
        "water": MT_WATER_DESCRIPTION,
        "door": MT_DOOR_DESCRIPTION,
        "power_monitor": MT40PowerMonitorProvider,
        "remote_switch": MerakiMt40PowerOutlet,
        "uplinks": UplinkProvider,
        "performance": UplinkPerformanceProvider,
        "appliance_ports": AppliancePortProvider,
        "poe_usage": MerakiPoeUsageSensor,
        "camera_analytics": CameraAnalyticsProvider,
        "mt15_refresh": MerakiMt15RefreshDataButton,
        "reboot": MerakiRebootButton,
        "status": MerakiDeviceStatusSensor,
        "physical_sensors": PhysicalSensorProvider,
        "camera_stream": CameraStreamProvider,
        "wireless": WirelessRadioProvider,
        "connectivity": MerakiConnectivityBinarySensor,
        "update": MerakiUpdateEntity,
    }

    # Mapping of capabilities to their configuration option toggle
    CAP_TO_OPTION: dict[str, str] = {
        "physical_sensors": CONF_ENABLE_DEVICE_SENSORS,
        "temperature": CONF_ENABLE_DEVICE_SENSORS,
        "humidity": CONF_ENABLE_DEVICE_SENSORS,
        "battery": CONF_ENABLE_DEVICE_SENSORS,
        "signal_strength": CONF_ENABLE_DEVICE_SENSORS,
        "co2": CONF_ENABLE_DEVICE_SENSORS,
        "tvoc": CONF_ENABLE_DEVICE_SENSORS,
        "pm25": CONF_ENABLE_DEVICE_SENSORS,
        "noise": CONF_ENABLE_DEVICE_SENSORS,
        "button_press": CONF_ENABLE_DEVICE_SENSORS,
        "water": CONF_ENABLE_DEVICE_SENSORS,
        "door": CONF_ENABLE_DEVICE_SENSORS,
        "power_monitor": CONF_ENABLE_DEVICE_SENSORS,
        "remote_switch": CONF_ENABLE_DEVICE_SENSORS,
        "poe_usage": CONF_ENABLE_DEVICE_SENSORS,
        "uplinks": CONF_ENABLE_PORT_SENSORS,
        "performance": CONF_ENABLE_PORT_SENSORS,
        "appliance_ports": CONF_ENABLE_PORT_SENSORS,
        "camera_analytics": CONF_ENABLE_CAMERA_ENTITIES,
        "mt15_refresh": CONF_ENABLE_DEVICE_SENSORS,
        "camera_stream": CONF_ENABLE_CAMERA_ENTITIES,
        "status": CONF_ENABLE_DEVICE_STATUS,
        "wireless": CONF_ENABLE_DEVICE_SENSORS,
        "connectivity": CONF_ENABLE_DEVICE_STATUS,
    }

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        device: MerakiDevice,
        config_entry: ConfigEntry,
        camera_service: CameraService,
        control_service: DeviceControlService,
        network_control_service: NetworkControlService,
        capabilities: list[str] | None = None,
        status_coordinator: MerakiDeviceCoordinator | None = None,
        sensor_coordinator: MerakiSensorCoordinator | None = None,
    ) -> None:
        """Initialize the UniversalHandler."""
        super().__init__(coordinator, device, config_entry)
        self._status_coordinator = status_coordinator
        self._sensor_coordinator = sensor_coordinator
        self.capabilities = (
            capabilities
            if capabilities is not None
            else self._resolve_capabilities(device.model)
        )

        # Fallback: if model is unknown but product_type indicates wireless, add ssids
        if "ssids" not in self.capabilities:
            if (device.product_type == "wireless") or (
                device.model and device.model.startswith("MR")
            ):
                self.capabilities.append("ssids")
        self._camera_service = camera_service
        self._control_service = control_service
        self._network_control_service = network_control_service

    @staticmethod
    def _resolve_capabilities(model: str | None) -> list[str]:
        """Resolve device capabilities using exact match then longest prefix match."""
        if not model:
            return DEFAULT_CAPS[:]
        if model in DEVICE_CAPABILITIES:
            return DEVICE_CAPABILITIES[model][:]
        for prefix in sorted(DEVICE_CAPABILITIES, key=len, reverse=True):
            if model.startswith(prefix):
                return DEVICE_CAPABILITIES[prefix][:]
        return DEFAULT_CAPS[:]

    async def discover_entities(self) -> AsyncIterator[Entity]:
        """Discover entities based on capabilities."""
        for cap in self.capabilities:
            async for entity in self._discover_capability(cap):
                yield entity

    async def _discover_capability(self, cap: str) -> AsyncIterator[Entity]:
        """Discover entities for a specific capability."""
        if not self._is_capability_enabled(cap):
            return

        provider = self.CAP_TO_ENTITY.get(cap)
        if not provider:
            return

        async for entity in self._instantiate_entities(cap, provider):
            yield entity

    def _is_capability_enabled(self, cap: str) -> bool:
        """Check if a capability is enabled in configuration options."""
        option_key = self.CAP_TO_OPTION.get(cap)
        if not option_key:
            return True
        default_map = {
            CONF_ENABLE_DEVICE_SENSORS: DEFAULT_ENABLE_DEVICE_SENSORS,
            CONF_ENABLE_PORT_SENSORS: DEFAULT_ENABLE_PORT_SENSORS,
            CONF_ENABLE_CAMERA_ENTITIES: DEFAULT_ENABLE_CAMERA_ENTITIES,
            CONF_ENABLE_DEVICE_STATUS: DEFAULT_ENABLE_DEVICE_STATUS,
        }
        default_val = default_map.get(option_key, True)
        return bool(self._config_entry.options.get(option_key, default_val))

    async def _instantiate_entities(
        self, cap: str, provider: type | Any
    ) -> AsyncIterator[Entity]:
        """Instantiate entities for a given capability and provider."""
        try:
            if (
                cap == "signal_strength"
                and self.device.model
                and self.device.model.startswith("MT")
            ):
                return

            if hasattr(provider, "get_entities"):
                async for entity in self._handle_provider_class(provider):
                    yield entity
                return

            yield self._instantiate_single_entity(cap, provider)
        except Exception as e:
            _LOGGER.error(
                "Failed to instantiate entity for capability %s on %s (%s): %s",
                cap,
                self.device.serial,
                self.device.model,
                e,
            )

    MT_BINARY_CAPS: frozenset[str] = frozenset({"water", "door"})
    MT_SENSOR_CAPS: frozenset[str] = frozenset(
        {
            "temperature",
            "humidity",
            "battery",
            "signal_strength",
            "co2",
            "tvoc",
            "pm25",
            "noise",
            "button_press",
        }
    )

    def _instantiate_single_entity(self, cap: str, provider: Any) -> Entity:
        """Instantiate a single entity from a description or class."""
        coordinator = self._coordinator
        if self.device.model and self.device.model.startswith("MT"):
            if hasattr(self, "_sensor_coordinator") and self._sensor_coordinator:
                coordinator = self._sensor_coordinator

        if cap in self.MT_BINARY_CAPS:
            return MerakiMtBinarySensor(coordinator, self.device, provider)
        if cap in self.MT_SENSOR_CAPS:
            return MerakiMtSensor(coordinator, self.device, provider)

        if cap == "status" and self._status_coordinator:
            return provider(self._status_coordinator, self.device, self._config_entry)
        if provider in SPECIAL_HANDLERS:
            return self._handle_special_entities(provider)
        return self._handle_default_entity(cap, provider, coordinator)

    async def _handle_provider_class(self, provider: Any) -> AsyncIterator[Entity]:
        """Handle provider classes with get_entities method."""
        res = provider.get_entities(
            self._coordinator,
            self.device,
            self._config_entry,
            camera_service=self._camera_service,
            control_service=self._control_service,
            network_control_service=self._network_control_service,
        )
        entities = await res if hasattr(res, "__await__") else res
        for entity in entities:
            yield entity

    def _handle_special_entities(self, provider: type) -> Entity:
        """Handle special entities with unique constructor signatures."""
        if provider == MerakiRebootButton:
            return provider(
                self._status_coordinator or self._coordinator,
                self._control_service,
                self.device,
                self._config_entry,
            )
        return provider(
            self._coordinator, self.device, self._config_entry, self._coordinator.api
        )

    def _handle_default_entity(
        self, cap: str, provider: type, coordinator: Any = None
    ) -> Entity:
        """Handle standard entity instantiation with fallback."""
        coord = coordinator or self._coordinator
        try:
            return provider(coord, self.device, self._config_entry)
        except TypeError:
            return provider(coord, self.device)
