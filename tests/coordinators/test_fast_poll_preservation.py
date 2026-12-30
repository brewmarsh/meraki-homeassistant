"""Tests for preserving slow-poll MT sensor and batch data across fast polls."""

from __future__ import annotations

from custom_components.meraki_ha.coordinators.main import (
    _preserve_slow_poll_data,
    _preserve_slow_poll_fields,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice


def test_preserve_slow_poll_fields_keeps_mt_readings_and_scalars() -> None:
    """Fast-poll devices default readings=[] and None scalars; previous data must survive."""
    prev = MerakiDevice(
        serial="Q3CC-MT15-0001",
        name="Kitchen MT15",
        model="MT15",
        readings=[{"metric": "temperature", "temperature": {"celsius": 21.5}}],
        temperature=21.5,
        humidity=48.0,
        co2=520.0,
        pm25=4.0,
        tvoc=110.0,
        ambient_noise=35.0,
        outlet_status=True,
        door_open=False,
        firmware_upgrades={"status": "Available"},
    )
    fast_device = MerakiDevice(
        serial="Q3CC-MT15-0001",
        name="Kitchen MT15",
        model="MT15",
        status="online",
    )

    assert fast_device.readings == []
    assert fast_device.temperature is None

    _preserve_slow_poll_fields([fast_device], {"Q3CC-MT15-0001": prev})

    assert fast_device.readings == prev.readings
    assert fast_device.temperature == 21.5
    assert fast_device.humidity == 48.0
    assert fast_device.co2 == 520.0
    assert fast_device.pm25 == 4.0
    assert fast_device.tvoc == 110.0
    assert fast_device.ambient_noise == 35.0
    assert fast_device.outlet_status is True
    assert fast_device.door_open is False
    assert fast_device.firmware_upgrades == {"status": "Available"}


def test_preserve_slow_poll_data_keeps_sensor_readings_and_switch_ports() -> None:
    """Fast-poll None values must not overwrite slow-poll coordinator maps."""
    prev_data = {
        "sensor_readings": {
            "Q3CC-MT15-0001": [
                {"metric": "temperature", "temperature": {"celsius": 21.5}}
            ]
        },
        "appliance_uplink_statuses": [{"serial": "Q2MX-0001", "uplinks": []}],
        "firmware_upgrades": [{"networkId": "N_1", "productType": "switch"}],
        "switch_ports_Q2SW-0001": [{"portId": "1", "enabled": True}],
    }
    fast_data: dict[str, object] = {
        "sensor_readings": None,
        "appliance_uplink_statuses": None,
        "firmware_upgrades": None,
    }

    _preserve_slow_poll_data(fast_data, prev_data)

    assert fast_data["sensor_readings"] == prev_data["sensor_readings"]
    assert (
        fast_data["appliance_uplink_statuses"] == prev_data["appliance_uplink_statuses"]
    )
    assert fast_data["firmware_upgrades"] == prev_data["firmware_upgrades"]
    assert fast_data["switch_ports_Q2SW-0001"] == prev_data["switch_ports_Q2SW-0001"]
