"""Unit tests for MerakiEntity, RTSP/network/uplink sensors, switch platform, and switch builders."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha import switch as switch_platform
from custom_components.meraki_ha.const.config import CONF_ENABLE_PORT_SENSORS
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.entity import MerakiEntity
from custom_components.meraki_ha.sensor.appliance.uplink_performance import (
    MerakiUplinkPerformanceSensor,
)
from custom_components.meraki_ha.sensor.device.network_settings import (
    MerakiDeviceDNSSensor,
    MerakiDeviceGatewaySensor,
    MerakiDeviceIPSensor,
)
from custom_components.meraki_ha.sensor.device.rtsp_url import MerakiRtspUrlSensor
from custom_components.meraki_ha.switch.builders.camera import setup_camera_switches
from custom_components.meraki_ha.switch.builders.mt40 import setup_mt40_switches
from custom_components.meraki_ha.switch.builders.ssid import setup_ssid_switches
from custom_components.meraki_ha.types import MerakiRuntimeData


def test_meraki_entity_base_fallbacks() -> None:
    """Cover MerakiEntity device_data lookups, availability transitions, and unique_id fallbacks."""
    coord = MagicMock()
    coord.last_update_success = True
    coord.config_entry = MockConfigEntry(domain=DOMAIN, data={})
    del coord.get_device

    class _TestEntity(MerakiEntity):
        pass

    ent = _TestEntity(coord)
    ent.async_write_ha_state = MagicMock()
    ent._device = {"serial": "S1", "status": "online"}

    # devices_by_serial dict lookup
    coord.data = {"devices_by_serial": {"S1": {"serial": "S1", "status": "online"}}}
    assert ent.device_data["serial"] == "S1"
    assert ent.available is True
    assert ent.unique_id == "S1__testentity"

    # devices list lookup
    coord.data = {"devices": [{"serial": "S1", "status": "offline"}]}
    assert ent.available is False
    ent._handle_coordinator_update()
    assert ent._was_unavailable is True

    # direct key in dict & list data
    coord.data = {"S1": {"serial": "S1", "status": None}}
    assert ent.available is True
    ent._handle_coordinator_update()
    assert ent._was_unavailable is False

    coord.data = [{"serial": "S1", "status": "alerting"}]
    assert ent.device_data["serial"] == "S1"
    coord.data = [{"serial": "OTHER"}]
    assert ent.device_data is None

    # SSID-based unique_id when no serial
    ent2 = _TestEntity(coord)
    ent2._network_id = "N1"
    ent2._ssid_number = 0
    ent2.entity_description = SimpleNamespace(key="mykey")  # type: ignore[assignment]
    assert ent2.unique_id == "N1ssid0_mykey"
    assert _TestEntity(coord).unique_id is None


def test_rtsp_network_settings_and_uplink_performance_sensors() -> None:
    """Cover MerakiRtspUrlSensor, MerakiDeviceIP/Gateway/DNSSensor, and MerakiUplinkPerformanceSensor."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    coord = MagicMock()
    coord.last_update_success = True

    # RTSP sensor: MV2 disabled, LAN IP, API URL, Not available
    mv2 = MerakiDevice(serial="C2", model="MV2")
    coord.get_device.return_value = mv2
    s_mv2 = MerakiRtspUrlSensor(coord, mv2, entry)
    assert s_mv2._attr_available is False and s_mv2.entity_registry_enabled_default is False
    assert s_mv2.native_value == "Not available"

    mv12 = MerakiDevice(
        serial="C1", model="MV12", video_settings={"rtspUrl": "rtsp://cam/live"}
    )
    coord.get_device.return_value = mv12
    s_mv12 = MerakiRtspUrlSensor(coord, mv12, entry)
    s_mv12.async_write_ha_state = MagicMock()
    assert s_mv12.native_value == "rtsp://cam/live"
    assert s_mv12.entity_registry_enabled_default is True

    mv12.lan_ip = "192.168.1.50"
    s_mv12._handle_coordinator_update()
    assert s_mv12.native_value == "rtsp://192.168.1.50:9000/live"

    # Network settings sensors: IPv6 truncation, MT Bluetooth, MX VLANs, uplink fallback, gateway, DNS
    mx = MerakiDevice(
        serial="MX1",
        name="MX",
        model="MX68",
        uplinks=[
            {
                "interface": "wan1",
                "ip": "2001:0db8:85a3:0000:0000:8a2e:0370:7334",
                "publicIp": "1.2.3.4",
                "gateway": "10.0.0.1",
                "dns": ["8.8.8.8", "2001:4860:4860:0000:0000:0000:0000:8888"],
                "latencyMs": "12.5",
                "jitter": "not-a-float",
                "lossPercent": None,
            }
        ],
    )
    coord.get_device.return_value = mx
    ip_lan = MerakiDeviceIPSensor(coord, mx, entry, "lanIp")
    assert ip_lan.native_value == "Multiple (VLANs)"
    ip_pub = MerakiDeviceIPSensor(coord, mx, entry, "publicIp")
    assert ip_pub.native_value == "1.2.3.4"
    ip_wan = MerakiDeviceIPSensor(coord, mx, entry, "wan1")
    ip_wan.async_write_ha_state = MagicMock()
    assert "..." in str(ip_wan.native_value)
    ip_wan._handle_coordinator_update()

    gw = MerakiDeviceGatewaySensor(coord, mx, entry, "wan1")
    gw.async_write_ha_state = MagicMock()
    assert gw.native_value == "10.0.0.1"
    gw._handle_coordinator_update()

    dns = MerakiDeviceDNSSensor(coord, mx, entry, "wan1")
    dns.async_write_ha_state = MagicMock()
    assert "8.8.8.8" in str(dns.native_value) and "..." in str(dns.native_value)
    dns._handle_coordinator_update()

    # MT Bluetooth N/A and missing device
    mt = MerakiDevice(serial="MT1", model="MT10")
    coord.get_device.return_value = mt
    assert MerakiDeviceIPSensor(coord, mt, entry, "lanIp").native_value == "N/A (Bluetooth)"
    assert MerakiDeviceIPSensor(coord, mt, entry, "publicIp").native_value == "N/A (Bluetooth)"
    coord.get_device.return_value = None
    assert MerakiDeviceIPSensor(coord, mt, entry, "ip").native_value is None

    # Uplink performance sensor
    coord.get_device.return_value = mx
    desc = SensorEntityDescription(key="lat", name="WAN1 Latency")
    with pytest.raises(ValueError):
        MerakiUplinkPerformanceSensor(coord, MerakiDevice(serial=""), entry, "wan1", "latency", desc)
    with pytest.raises(ValueError):
        MerakiUplinkPerformanceSensor(coord, mx, entry, "wan1", "bogus", desc)  # type: ignore[arg-type]

    lat = MerakiUplinkPerformanceSensor(coord, mx, entry, "wan1", "latency", desc)
    lat.async_write_ha_state = MagicMock()
    assert lat.native_value == 12.5
    lat._handle_coordinator_update()

    jit = MerakiUplinkPerformanceSensor(coord, mx, entry, "wan1", "jitter", desc)
    assert jit.native_value is None
    loss = MerakiUplinkPerformanceSensor(coord, mx, entry, "wan1", "lossPercent", desc)
    assert loss.native_value is None
    missing_iface = MerakiUplinkPerformanceSensor(coord, mx, entry, "wan2", "latency", desc)
    assert missing_iface.native_value is None
    coord.get_device.return_value = None
    lat._handle_coordinator_update()
    assert lat.native_value is None


class _DummySwitch(SwitchEntity):
    def __init__(self, uid: str) -> None:
        self._attr_unique_id = uid


class _PortSwitch(SwitchEntity):
    _attr_unique_id = "port_1"


async def test_switch_platform_and_builders(hass: HomeAssistant) -> None:
    """Cover switch.async_setup_entry and mt40/ssid/camera builders."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_ENABLE_PORT_SENSORS: False}
    )
    added: list[SwitchEntity] = []
    assert await switch_platform.async_setup_entry(hass, entry, added.extend) is False

    # Missing client -> False
    coord = MagicMock()
    coord.data = {"devices": [], "ssids": []}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "main_coordinator": coord,
        "discovery_service": SimpleNamespace(all_entities=[]),
    }
    assert await switch_platform.async_setup_entry(hass, entry, added.extend) is False

    # Runtime data with duplicate + port skip + helper exception
    sw1 = _DummySwitch("u1")
    sw1_dup = _DummySwitch("u1")
    port_sw = _PortSwitch()
    entry.runtime_data = MerakiRuntimeData(
        coordinator=coord,
        api_client=MagicMock(),
        discovery_service=SimpleNamespace(all_entities=[sw1, sw1_dup, port_sw]),  # type: ignore[arg-type]
        camera_service=MagicMock(),
        control_service=MagicMock(),
        network_control_service=MagicMock(),
        switch_port_service=MagicMock(),
    )
    with patch(
        "custom_components.meraki_ha.switch.async_setup_switches",
        side_effect=RuntimeError("helper fail"),
    ):
        assert await switch_platform.async_setup_entry(hass, entry, added.extend) is True
    assert added == [sw1]

    # Builders: MT40, SSID, Camera
    mt40 = MerakiDevice(serial="MT40_1", model="MT40", network_id="N1")
    other = MerakiDevice(serial="AP1", model="MR46", product_type="wireless")
    cam = MerakiDevice(serial="CAM1", model="MV12", product_type="camera")
    coord.data = {
        "devices": [object(), mt40, other, cam],
        "ssids": ["bad", {"networkId": "N1"}, {"networkId": "N1", "number": 0, "name": "Corp"}],
        "rf_profiles": {"N1": [{"id": "rf1"}]},
    }
    coord.get_ssid.return_value = coord.data["ssids"][2]

    mt40_added: list[SwitchEntity] = []
    seen: set[str] = set()
    setup_mt40_switches(entry, coord, seen, MagicMock(), mt40_added.extend)
    setup_mt40_switches(entry, coord, seen, MagicMock(), mt40_added.extend)  # dedup
    assert len(mt40_added) == 1

    ssid_added: list[SwitchEntity] = []
    setup_ssid_switches(entry, coord, seen, ssid_added.extend)
    setup_ssid_switches(entry, coord, seen, ssid_added.extend)  # dedup
    assert len(ssid_added) == 2

    cam_added: list[SwitchEntity] = []
    setup_camera_switches(entry, coord, seen, cam_added.extend)
    setup_camera_switches(entry, coord, seen, cam_added.extend)  # dedup
    assert len(cam_added) == 1
