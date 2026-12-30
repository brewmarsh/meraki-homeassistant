"""Tests for data-driven Meraki SSID auth mode sensor."""

from unittest.mock import MagicMock

import pytest

from custom_components.meraki_ha.sensor.network.ssid_sensor import (
    SSID_SENSOR_DESCRIPTIONS_BY_KEY,
    MerakiSSIDSensor,
)


@pytest.mark.asyncio
async def test_ssid_auth_mode_sensor() -> None:
    """Test the data-driven SSID auth mode sensor."""
    mock_coordinator = MagicMock()
    mock_coordinator.last_update_success = True
    mock_coordinator.get_ssid.side_effect = (
        lambda net_id, num: mock_coordinator.data["wireless_settings"][net_id][0]
    )
    mock_coordinator.data = {
        "wireless_settings": {
            "N123": [
                {"number": 1, "name": "Test SSID", "enabled": True, "authMode": "open"}
            ]
        }
    }

    mock_network = MagicMock()
    mock_network.name = "Test Network"
    mock_coordinator.get_network.return_value = mock_network

    ssid_data = {
        "networkId": "N123",
        "number": 1,
        "name": "Test SSID",
        "authMode": "open",
    }
    mock_config_entry = MagicMock()

    sensor = MerakiSSIDSensor(
        mock_coordinator,
        mock_config_entry,
        ssid_data,
        SSID_SENSOR_DESCRIPTIONS_BY_KEY["auth_mode"],
    )
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    assert sensor.unique_id == "N123_ssid_1_auth_mode"
    assert sensor.name == "SSID Test SSID Auth Mode"
    assert sensor.native_value == "open"
    assert sensor.available is True

    mock_coordinator.data["wireless_settings"]["N123"][0]["authMode"] = "psk"
    sensor._handle_coordinator_update()
    assert sensor.native_value == "psk"

    mock_coordinator.data["wireless_settings"]["N123"][0]["enabled"] = False
    sensor._handle_coordinator_update()
    assert sensor.available is False
