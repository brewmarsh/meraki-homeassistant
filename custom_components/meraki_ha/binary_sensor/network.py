"""Binary sensor for Meraki network status."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.types import MerakiRuntimeData

from ..coordinators import MerakiMainCoordinator
from ..core.models.network import MerakiNetwork
from ..core.utils.naming_utils import standardize_device_name
from ..entity import MerakiBinarySensor
from ..helpers.device_info_helpers import resolve_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Meraki network status binary sensor entities."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        coordinator: MerakiMainCoordinator = runtime_data.coordinator
    else:
        coordinator = hass.data[DOMAIN][config_entry.entry_id]["main_coordinator"]

    if not coordinator.data:
        return
    networks = coordinator.data.get("networks")
    if asyncio.iscoroutine(networks):
        networks = await networks

    if not networks:
        return

    entities = []
    for network in networks:
        try:
            entities.append(MerakiNetworkStatus(coordinator, network))
        except Exception as err:
            _LOGGER.error(
                "Failed to initialize network status sensor for %s: %s",
                network.id if hasattr(network, "id") else "Unknown",
                err,
                exc_info=True,
            )
    if entities:
        async_add_entities(entities)


class MerakiNetworkStatus(MerakiBinarySensor[MerakiMainCoordinator]):
    """Representation of a Meraki network status sensor."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        network: MerakiNetwork,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._network = network
        network_id = network.id or "unknown_network"
        self._network_id = network_id
        self._attr_unique_id = f"meraki-network-{network_id}-status"
        self._attr_name = f"{network.name} Uplink Status"

    @property
    def is_on(self) -> bool:
        """Return True if at least one device/uplink in the network is online."""
        if not self.coordinator.data:
            return False

        devices = self.coordinator.data.get("devices", [])
        network_devices = [
            d for d in devices if getattr(d, "network_id", None) == self._network_id
        ]
        if not network_devices:
            return True

        for device in network_devices:
            status = str(getattr(device, "status", "") or "").lower()
            if status in ("online", "alerting", "dormant"):
                return True
        return False

    @property
    def device_info(self) -> DeviceInfo:
        """Return canonical Virtual Controller device information."""
        if info := resolve_device_info(
            self._network.to_dict(), self.coordinator.config_entry
        ):
            return info

        raw_name = self._network.name or f"Network {self._network_id}"
        name = raw_name if str(raw_name).startswith("Site: ") else f"Site: {raw_name}"
        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{self._network_id}")},
            name=standardize_device_name(name),
            manufacturer="Cisco Meraki",
            model="Network Controller Service",
            entry_type=DeviceEntryType.SERVICE,
        )
