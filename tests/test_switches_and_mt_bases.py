"""Unit tests for VLAN DHCP switch, SSID switches, and MT sensor/binary sensor bases."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.binary_sensor import BinarySensorEntityDescription
from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.binary_sensor.device.meraki_mt_binary_base import (
    MerakiMtBinarySensor,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiVlan
from custom_components.meraki_ha.sensor.device.meraki_mt_base import MerakiMtSensor
from custom_components.meraki_ha.switch.meraki_ssid_device_switch import (
    MerakiSSIDBroadcastSwitch,
    MerakiSSIDEnabledSwitch,
)
from custom_components.meraki_ha.switch.vlan_dhcp import MerakiVLANDHCPSwitch


async def test_vlan_dhcp_switch_all_paths() -> None:
    """Cover MerakiVLANDHCPSwitch init validation, attrs, coordinator update, and turn on/off."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    coord = MagicMock()
    coord.is_pending.return_value = False
    coord.api.appliance.update_network_vlan = AsyncMock()
    vlan = MerakiVlan(
        id=10,
        name="Corp",
        subnet="10.0.0.0/24",
        appliance_ip="10.0.0.1",
        dhcp_handling="Run a DHCP server",
    )

    coord.get_network.return_value = SimpleNamespace(id="", name="Empty")
    with pytest.raises(ValueError):
        MerakiVLANDHCPSwitch(coord, entry, "", vlan)
    coord.get_network.return_value = SimpleNamespace(id="N1", name="HQ")
    with pytest.raises(ValueError):
        MerakiVLANDHCPSwitch(coord, entry, "N1", MerakiVlan(id="", name="Bad"))

    sw = MerakiVLANDHCPSwitch(coord, entry, "N1", vlan)
    sw.async_write_ha_state = MagicMock()
    assert sw.is_on is True
    assert sw.extra_state_attributes["vlan_id"] == 10

    # Pending update skips state overwrite
    coord.is_pending.return_value = True
    sw._update_internal_state()
    coord.is_pending.return_value = False

    # Coordinator update branches: None, non-dict vlans, non-list, valid match
    coord.data = None
    sw._handle_coordinator_update()
    coord.data = {"vlans": "bad"}
    sw._handle_coordinator_update()
    coord.data = {"vlans": {"N1": "bad"}}
    sw._handle_coordinator_update()
    coord.data = {
        "vlans": {
            "N1": [
                MerakiVlan(id=10, name="Corp", dhcp_handling="Do not respond to DHCP requests")
            ]
        }
    }
    sw._handle_coordinator_update()
    assert sw.is_on is False

    await sw.async_turn_on()
    assert sw.is_on is True
    await sw.async_turn_off()
    assert sw.is_on is False

    sw._network_id = ""
    await sw._async_set_dhcp(True)


async def test_ssid_switches_all_paths() -> None:
    """Cover MerakiSSIDEnabledSwitch and MerakiSSIDBroadcastSwitch."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    ssid = {"networkId": "N1", "number": 0, "name": "Corp", "enabled": True, "visible": True}
    rf = {"twoFourGhzSettings": {"minBitrate": 11}, "fiveGhzSettings": {"minBitrate": 12}}
    coord = MagicMock()
    coord.last_update_success = True
    coord.is_pending.return_value = False
    coord.data = {"ssids": ["bad", ssid]}
    coord.get_ssid.return_value = ssid
    client = MagicMock()
    client.wireless.update_network_wireless_ssid = AsyncMock()

    en_sw = MerakiSSIDEnabledSwitch(coord, client, entry, ssid, rf_profile=rf)
    en_sw.async_write_ha_state = MagicMock()
    assert en_sw.available is True
    assert en_sw.icon
    assert en_sw.device_info is not None
    assert en_sw.extra_state_attributes["minBitrate24ghz"] == 11
    assert en_sw.extra_state_attributes["minBitrate5ghz"] == 12

    bc_sw = MerakiSSIDBroadcastSwitch(coord, client, entry, ssid)
    bc_sw.async_write_ha_state = MagicMock()
    assert bc_sw.available is True

    # Fallback loop when get_ssid absent
    del coord.get_ssid
    assert bc_sw._get_current_ssid_data() == ssid
    coord.data = None
    assert bc_sw._get_current_ssid_data() is None
    bc_sw._handle_coordinator_update()

    coord.data = {"ssids": [ssid]}
    coord.is_pending.return_value = True
    en_sw._update_internal_state()
    coord.is_pending.return_value = False
    en_sw._handle_coordinator_update()

    await en_sw.async_turn_off()
    await en_sw.async_turn_on()
    assert client.wireless.update_network_wireless_ssid.await_count == 2

    en_sw._network_id = None
    with pytest.raises(HomeAssistantError):
        await en_sw.async_turn_on()


async def test_mt_sensor_and_mt_binary_sensor_bases() -> None:
    """Cover MerakiMtSensor and MerakiMtBinarySensor extraction, restore, and availability."""
    dev = MerakiDevice(
        serial="MT1",
        name="Lab",
        model="MT10",
        temperature=22.0,
        door_open=True,
        readings=[{"metric": "door", "door": {"open": True, "last_reported": "2026-01-01"}}],
    )
    coord = MagicMock()
    coord.last_update_success = True
    coord.get_device.return_value = dev
    coord.data = {
        "devices": [dev],
        "sensor_readings": {
            "MT1": [
                {"metric": "noise", "noise": {"ambient": {"level": 40}}},
                {"metric": "pm25", "pm25": {"concentration": 7}},
            ]
        },
    }

    noise_desc = SensorEntityDescription(key="noise", name="Noise")
    s_noise = MerakiMtSensor(coord, dev, noise_desc)
    assert s_noise.native_value == 40
    assert s_noise.available is True

    # Fallback to dataclass attribute
    temp_desc = SensorEntityDescription(key="temperature", name="Temp")
    s_temp = MerakiMtSensor(coord, dev, temp_desc)
    assert s_temp.native_value == 22.0

    # Restore sensor when value is None (int -> float conversion)
    co2_desc = SensorEntityDescription(key="co2", name="CO2")
    s_co2 = MerakiMtSensor(coord, dev, co2_desc)
    s_co2.async_get_last_sensor_data = AsyncMock(return_value=SimpleNamespace(native_value=450))
    await s_co2.async_added_to_hass()
    assert s_co2.native_value == 450.0

    # Coordinator update + fuzzy match availability when native_value is None
    s_noise.async_write_ha_state = MagicMock()
    s_noise._handle_coordinator_update()
    s_noise._attr_native_value = None
    assert s_noise.available is True
    assert s_noise._fuzzy_match_metric("", "noise") is False

    # Dict device fallback
    s_dict = MerakiMtSensor(coord, {"serial": "MTX", "co2": 500}, co2_desc)  # type: ignore[arg-type]
    assert s_dict.native_value == 500

    # MerakiMtBinarySensor
    door_desc = BinarySensorEntityDescription(key="door", name="Door")
    bs = MerakiMtBinarySensor(coord, dev, door_desc)
    bs.async_write_ha_state = MagicMock()
    assert bs.is_on is True
    assert bs.available is True
    bs._handle_coordinator_update()

    # Fallback loop when get_device absent + fallback to dataclass attribute
    del coord.get_device
    bs._handle_coordinator_update()
    dev.readings = []
    assert bs.is_on is True
    assert bs.available is False

    coord.data = None
    bs._handle_coordinator_update()
    assert bs.available is False
