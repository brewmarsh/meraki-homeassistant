"""Tests for the Meraki SSID Band Selection sensor."""

from unittest.mock import MagicMock

import pytest
from homeassistant.const import EntityCategory

from custom_components.meraki_ha.sensor.network.ssid_sensor import (
    SSID_SENSOR_DESCRIPTIONS_BY_KEY,
    MerakiSSIDSensor,
)


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Fixture for a mocked MerakiMainCoordinator."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.config_entry = MagicMock()
    coordinator.config_entry.options = {}
    ssid = {
        "number": 0,
        "name": "Test SSID",
        "enabled": True,
        "bandSelection": "Dual band operation with Band Steering",
        "networkId": "net1",
    }
    coordinator.data = {"ssids": [ssid]}
    coordinator.get_ssid.return_value = ssid
    return coordinator


def test_ssid_band_selection_sensor(mock_coordinator: MagicMock) -> None:
    """Test the SSID Band Selection sensor."""
    ssid_data = mock_coordinator.data["ssids"][0]

    sensor = MerakiSSIDSensor(
        mock_coordinator,
        mock_coordinator.config_entry,
        ssid_data,
        SSID_SENSOR_DESCRIPTIONS_BY_KEY["band_selection"],
    )

    assert sensor.entity_category == EntityCategory.DIAGNOSTIC
    assert sensor.name == "SSID Test SSID Band Selection"
    assert sensor.native_value == "Dual band operation with Band Steering"
    assert sensor.icon == "mdi:wifi-arrow-up-down"
