"""Tests for the Meraki SSID device switch."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import UNDEFINED

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.switch.meraki_ssid_device_switch import (
    MerakiSSIDBroadcastSwitch,
    MerakiSSIDEnabledSwitch,
)


@pytest.fixture
def mock_coordinator_with_ssid_data(mock_coordinator: MagicMock) -> MagicMock:
    """Fixture for a mocked MerakiMainCoordinator with SSID data."""
    mock_coordinator.config_entry.options = {}
    mock_coordinator.async_request_refresh = AsyncMock()
    mock_coordinator.is_pending.return_value = False
    ssid_data = {
        "number": 0,
        "name": "Test SSID",
        "enabled": True,
        "visible": True,
        "networkId": "net-123",
        "productType": "ssid",
    }
    mock_coordinator.data = {"ssids": [ssid_data]}
    mock_coordinator.get_ssid.return_value = ssid_data
    return mock_coordinator


@pytest.fixture
def mock_meraki_client() -> MagicMock:
    """Fixture for a mocked MerakiApiClientProtocol."""
    client = MagicMock()
    # Mock the specific method that will be called by the switch
    client.wireless.update_network_wireless_ssid = AsyncMock()
    return client


async def test_meraki_ssid_enabled_switch(
    hass: HomeAssistant,
    mock_coordinator_with_ssid_data: MagicMock,
    mock_meraki_client: MagicMock,
    mock_config_entry: MagicMock,
) -> None:
    """Test the Meraki SSID enabled switch."""
    ssid_data = mock_coordinator_with_ssid_data.data["ssids"][0]

    # Test with prefix format
    switch = MerakiSSIDEnabledSwitch(
        mock_coordinator_with_ssid_data,
        mock_meraki_client,
        mock_config_entry,
        ssid_data,
    )

    assert switch.is_on is True
    assert "SSID Test SSID Enabled" in switch.name
    assert switch.entity_category is None
    device_info = switch.device_info
    assert device_info is not None
    # Refactor: SSID entities attach to Virtual Controller (Network Device)
    assert device_info.identifiers == {(DOMAIN, "network_net-123")}
    # Name is no longer provided in device_info for SSIDs
    # (it's provided by Network Entity)
    assert device_info.name is UNDEFINED

    switch.hass = hass
    switch.entity_id = "switch.test"
    await switch.async_turn_off()
    mock_meraki_client.wireless.update_network_wireless_ssid.assert_called_with(
        network_id="net-123", number=0, enabled=False
    )

    # Test extra_state_attributes
    attrs = switch.extra_state_attributes
    assert attrs["authMode"] == ssid_data.get("authMode")
    assert attrs["encryptionMode"] == ssid_data.get("encryptionMode")


async def test_meraki_ssid_broadcast_switch(
    hass: HomeAssistant,
    mock_coordinator_with_ssid_data: MagicMock,
    mock_meraki_client: MagicMock,
    mock_config_entry: MagicMock,
) -> None:
    """Test the Meraki SSID broadcast switch."""
    ssid_data = mock_coordinator_with_ssid_data.data["ssids"][0]

    # Test with prefix format
    switch = MerakiSSIDBroadcastSwitch(
        mock_coordinator_with_ssid_data,
        mock_meraki_client,
        mock_config_entry,
        ssid_data,
    )

    assert switch.is_on is True
    assert "SSID Test SSID Broadcast" in switch.name
    assert switch.entity_category is None
    device_info = switch.device_info
    assert device_info is not None
    # Refactor: SSID entities attach to Virtual Controller (Network Device)
    assert device_info.identifiers == {(DOMAIN, "network_net-123")}
    # Name is no longer provided in device_info for SSIDs
    assert device_info.name is UNDEFINED

    switch.hass = hass
    switch.entity_id = "switch.test"
    await switch.async_turn_off()
    mock_meraki_client.wireless.update_network_wireless_ssid.assert_called_with(
        network_id="net-123", number=0, visible=False
    )

    # Test extra_state_attributes
    attrs = switch.extra_state_attributes
    assert attrs["authMode"] == ssid_data.get("authMode")
    assert attrs["visible"] is True
