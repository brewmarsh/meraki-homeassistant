"""Type definitions for Meraki API data structures and integration runtime data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry

from .core.models import MerakiAppliancePort
from .core.models.device import MerakiDevice
from .core.models.network import (
    MerakiFirewallRule,
    MerakiNetwork,
    MerakiTrafficShaping,
    MerakiVlan,
    MerakiVpn,
)

if TYPE_CHECKING:
    from .coordinators import MerakiMainCoordinator
    from .core.api import MerakiApiClientProtocol
    from .discovery.service import DeviceDiscoveryService
    from .services.camera_service import CameraService
    from .services.device_control_service import DeviceControlService
    from .services.network_control_service import NetworkControlService
    from .services.switch_port_service import SwitchPortService


@dataclass
class MerakiRuntimeData:
    """Runtime data stored on a Meraki config entry."""

    api_client: MerakiApiClientProtocol
    coordinator: MerakiMainCoordinator
    discovery_service: DeviceDiscoveryService
    camera_service: CameraService
    control_service: DeviceControlService
    network_control_service: NetworkControlService
    switch_port_service: SwitchPortService
    webhook_id: str | None = None


type MerakiConfigEntry = ConfigEntry[MerakiRuntimeData]

__all__ = [
    "MerakiAppliancePort",
    "MerakiConfigEntry",
    "MerakiDevice",
    "MerakiFirewallRule",
    "MerakiNetwork",
    "MerakiRuntimeData",
    "MerakiTrafficShaping",
    "MerakiVlan",
    "MerakiVpn",
]
