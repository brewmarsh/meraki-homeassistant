"""Tests for the Meraki SSID Availability binary sensor."""

from unittest.mock import MagicMock

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass

from custom_components.meraki_ha.sensor.network.ssid_sensor import (
    MerakiSSIDAvailabilityBinarySensor,
)


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Fixture for a mocked MerakiMainCoordinator."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.config_entry = MagicMock()
    coordinator.config_entry.options = {}
    ssid = {"number": 0, "name": "Test SSID", "enabled": True, "networkId": "net1"}
    coordinator.data = {"ssids": [ssid]}
    coordinator.get_ssid.return_value = ssid
    return coordinator


def test_ssid_availability_sensor(mock_coordinator: MagicMock) -> None:
    """Test the SSID Availability binary sensor stays available when disabled."""
    ssid_data = {"number": 0, "name": "Test SSID", "enabled": True, "networkId": "net1"}

    sensor = MerakiSSIDAvailabilityBinarySensor(
        mock_coordinator, mock_coordinator.config_entry, ssid_data
    )
    sensor.async_write_ha_state = MagicMock()

    assert sensor.device_class == BinarySensorDeviceClass.CONNECTIVITY
    assert sensor.is_on is True
    assert sensor.available is True
    assert sensor.icon == "mdi:check-circle-outline"

    # When SSID is disabled, binary sensor stays available and reports is_on=False
    disabled = {**ssid_data, "enabled": False}
    mock_coordinator.get_ssid.return_value = disabled
    sensor._handle_coordinator_update()
    assert sensor.is_on is False
    assert sensor.available is True
