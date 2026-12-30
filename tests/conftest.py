"""Global fixtures for meraki_ha integration."""

from __future__ import annotations

import sys
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.meraki_ha.const.integration import DOMAIN
from tests.const import (
    MOCK_ALL_DATA,
    MOCK_DEVICE_INIT,
    MOCK_GX_DEVICE_INIT,
    MOCK_MX_DEVICE_INIT,
    MOCK_NETWORK_INIT,
)


@pytest.fixture(autouse=True)
def cleanup_ipsk_manager(hass: HomeAssistant) -> Generator[None, None, None]:
    """Ensure IPSKManager is unloaded after tests to avoid lingering timers."""
    yield
    if DOMAIN in hass.data and "ipsk_manager" in hass.data[DOMAIN]:
        hass.data[DOMAIN]["ipsk_manager"].async_unload()


@pytest.fixture(autouse=True)
def mock_aiortc() -> Generator[None, None, None]:
    """Mock aiortc modules cleanly with teardown restoration."""
    targets = ("aiortc", "aiortc.contrib", "aiortc.contrib.media")
    saved = {name: sys.modules.get(name) for name in targets}
    for name in targets:
        if name not in sys.modules:
            sys.modules[name] = MagicMock()
    try:
        yield
    finally:
        for name, original in saved.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


@pytest.fixture
def mock_http(hass: HomeAssistant) -> None:
    """Mock the http component."""
    hass.http = MagicMock()
    hass.http.register_view = MagicMock()
    hass.http.register_static_path = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()


@pytest.fixture
def mock_frontend(hass: HomeAssistant) -> None:
    """Mock the frontend component."""
    hass.data["frontend_extra_module_url"] = set()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None, None, None]:
    """Enable custom integrations defined in the test dir."""
    yield


@pytest.fixture
def bypass_platform_setup() -> Generator[None, None, None]:
    """Bypass platform setup to avoid hass_frontend dependency."""
    with patch("homeassistant.setup.async_setup_component", return_value=True):
        yield


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Fixture for a mocked MerakiMainCoordinator."""
    coordinator = MagicMock()
    coordinator.config_entry.options = {}
    coordinator.data = MOCK_ALL_DATA
    coordinator.async_request_refresh = AsyncMock()
    coordinator.async_write_ha_state = MagicMock()
    coordinator.is_pending = MagicMock(return_value=False)
    coordinator.is_update_pending = MagicMock(return_value=False)
    coordinator.register_pending_update = MagicMock()
    return coordinator


@pytest.fixture
def mock_config_entry() -> MagicMock:
    """Fixture for a mocked ConfigEntry."""
    entry = MagicMock()
    entry.options = {}
    return entry


@pytest.fixture
def mock_meraki_client():
    """Fixture for a mocked Meraki AsyncDashboardAPI client."""
    with patch(
        "custom_components.meraki_ha.core.api.client.meraki.aio.AsyncDashboardAPI"
    ) as mock_api:
        mock_dashboard = mock_api.return_value
        mock_dashboard.__aenter__ = AsyncMock(return_value=mock_dashboard)
        mock_dashboard.__aexit__ = AsyncMock(return_value=None)

        # Organizations
        mock_dashboard.organizations = MagicMock()
        mock_dashboard.organizations.getOrganizations = AsyncMock(
            return_value=[{"id": "12345", "name": "Test Organization"}]
        )
        mock_dashboard.organizations.getOrganization = AsyncMock(
            return_value={"id": "12345", "name": "Test Organization"}
        )
        mock_dashboard.organizations.getOrganizationNetworks = AsyncMock(
            return_value=[MOCK_NETWORK_INIT]
        )
        mock_dashboard.organizations.getOrganizationDevices = AsyncMock(
            return_value=[MOCK_DEVICE_INIT, MOCK_MX_DEVICE_INIT, MOCK_GX_DEVICE_INIT]
        )
        mock_dashboard.organizations.getOrganizationDevicesStatuses = AsyncMock(
            return_value=[]
        )
        mock_dashboard.organizations.getOrganizationDevicesAvailabilities = AsyncMock(
            return_value=[]
        )

        # Networks
        mock_dashboard.networks = MagicMock()
        mock_dashboard.networks.getOrganizationNetworks = AsyncMock(
            return_value=[MOCK_NETWORK_INIT]
        )

        # Devices
        mock_dashboard.devices = MagicMock()
        mock_dashboard.devices.getOrganizationDevices = AsyncMock(
            return_value=[MOCK_DEVICE_INIT, MOCK_MX_DEVICE_INIT, MOCK_GX_DEVICE_INIT]
        )

        # Appliance
        appliance = mock_dashboard.appliance = MagicMock()
        appliance.getOrganizationApplianceUplinkStatuses = AsyncMock(return_value=[])
        appliance.getNetworkApplianceVlans = AsyncMock(return_value=[])
        appliance.getNetworkApplianceFirewallL3FirewallRules = AsyncMock(
            return_value={}
        )
        appliance.getNetworkApplianceTrafficShaping = AsyncMock(return_value={})
        appliance.getNetworkApplianceVpnSiteToSiteVpn = AsyncMock(return_value={})
        appliance.getNetworkApplianceContentFiltering = AsyncMock(return_value={})
        appliance.getNetworkApplianceSettings = AsyncMock(return_value={})
        appliance.getNetworkApplianceL7FirewallRules = AsyncMock(return_value={})
        appliance.getNetworkAppliancePorts = AsyncMock(return_value=[])

        # Sensor
        mock_dashboard.sensor = MagicMock()
        mock_dashboard.sensor.getOrganizationSensorReadingsLatest = AsyncMock(
            return_value=[]
        )

        # Wireless
        mock_dashboard.wireless = MagicMock()
        mock_dashboard.wireless.getNetworkWirelessSsids = AsyncMock(return_value=[])
        mock_dashboard.wireless.getNetworkWirelessRfProfiles = AsyncMock(
            return_value=[]
        )

        # Camera
        mock_dashboard.camera = MagicMock()
        mock_dashboard.camera.getDeviceCameraVideoSettings = AsyncMock(return_value={})
        mock_dashboard.camera.getDeviceCameraSense = AsyncMock(return_value={})
        mock_dashboard.camera.getDeviceCameraAnalyticsRecent = AsyncMock(
            return_value=[]
        )

        # Switch
        mock_dashboard.switch = MagicMock()
        mock_dashboard.switch.getDeviceSwitchPortsStatuses = AsyncMock(return_value=[])

        yield mock_api
