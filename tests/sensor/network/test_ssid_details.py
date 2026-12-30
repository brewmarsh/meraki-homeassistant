"""Test the consolidated Meraki SSID detail sensors."""

from unittest.mock import MagicMock

from homeassistant.const import UnitOfDataRate

from custom_components.meraki_ha.sensor.network.ssid_sensor import (
    SSID_SENSOR_DESCRIPTIONS_BY_KEY,
    MerakiSSIDSensor,
)


async def test_ssid_total_upload_limit_sensor() -> None:
    """Test the SSID total upload limit sensor."""
    coordinator = MagicMock()
    coordinator.get_ssid.return_value = None
    config_entry = MagicMock()
    ssid_data = {
        "networkId": "N_123",
        "number": 0,
        "name": "Test SSID",
        "enabled": True,
        "perSsidBandwidthLimitUp": 3000,
    }
    coordinator.data = {"wireless_settings": {"N_123": [ssid_data]}}

    sensor = MerakiSSIDSensor(
        coordinator,
        config_entry,
        ssid_data,
        SSID_SENSOR_DESCRIPTIONS_BY_KEY["total_upload_limit"],
    )

    assert sensor.has_entity_name is True
    assert sensor.name == "SSID Test SSID Total Upload Limit"
    assert sensor.native_value == 3000
    assert sensor.native_unit_of_measurement == UnitOfDataRate.KILOBITS_PER_SECOND

    new_ssid_data = {**ssid_data, "perSsidBandwidthLimitUp": 4000}
    coordinator.data["wireless_settings"]["N_123"] = [new_ssid_data]
    object.__setattr__(sensor, "async_write_ha_state", MagicMock())

    sensor._handle_coordinator_update()
    assert sensor.native_value == 4000


async def test_ssid_min_bitrate_24ghz_sensor() -> None:
    """Test the SSID minimum bitrate 2.4GHz sensor."""
    coordinator = MagicMock()
    coordinator.get_ssid.return_value = None
    config_entry = MagicMock()
    ssid_data = {
        "networkId": "N_123",
        "number": 0,
        "name": "Test SSID",
        "enabled": True,
    }
    rf_profile = {"id": "rf_1", "twoFourGhzSettings": {"minBitrate": 18}}
    coordinator.data = {
        "wireless_settings": {"N_123": [ssid_data]},
        "rf_profiles": {"N_123": [rf_profile]},
    }

    sensor = MerakiSSIDSensor(
        coordinator,
        config_entry,
        ssid_data,
        SSID_SENSOR_DESCRIPTIONS_BY_KEY["min_bitrate_24"],
        rf_profile=rf_profile,
    )

    assert sensor.has_entity_name is True
    assert sensor.name == "SSID Test SSID Minimum Bitrate 2.4GHz"
    assert sensor.native_value == 18

    new_rf_profile = {"id": "rf_1", "twoFourGhzSettings": {"minBitrate": 24}}
    coordinator.data["rf_profiles"]["N_123"] = [new_rf_profile]
    object.__setattr__(sensor, "async_write_ha_state", MagicMock())

    sensor._handle_coordinator_update()
    assert sensor.native_value == 24
