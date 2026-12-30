"""Regression tests for Issue #3039: sensor consolidation, metadata, and naming."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfDataRate, UnitOfInformation

from custom_components.meraki_ha.binary_sensor.device.switch_port import (
    SwitchPortSensor,
)
from custom_components.meraki_ha.binary_sensor.device.wan_connectivity import (
    MerakiWAN1ConnectivitySensor,
    MerakiWAN2ConnectivitySensor,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import (
    MerakiNetwork,
    MerakiTrafficShaping,
)
from custom_components.meraki_ha.device_tracker import MerakiClientTracker
from custom_components.meraki_ha.sensor.device.bandwidth import MerakiBandwidthSensor
from custom_components.meraki_ha.sensor.device.camera_analytics import (
    MerakiPersonCountSensor,
)
from custom_components.meraki_ha.sensor.device.data_usage import MerakiDataUsageSensor
from custom_components.meraki_ha.sensor.device.poe_usage import MerakiPoeUsageSensor
from custom_components.meraki_ha.sensor.device.switch_poe import MerakiSwitchPoESensor
from custom_components.meraki_ha.sensor.device.switch_port import (
    MerakiSwitchPortEnergySensor,
    MerakiSwitchPortSensor,
)
from custom_components.meraki_ha.sensor.network.ssid_sensor import (
    SSID_SENSOR_DESCRIPTIONS,
    MerakiSSIDSensor,
)
from custom_components.meraki_ha.switch.traffic_shaping import (
    MerakiTrafficShapingSwitch,
)
from custom_components.meraki_ha.text.meraki_ssid_name import MerakiSSIDNameText


def test_all_ssid_descriptions_have_explicit_non_none_names() -> None:
    """Every consolidated SSID description must have a non-empty name."""
    coordinator = MagicMock()
    coordinator.data = {"ssids": []}
    coordinator.get_ssid.return_value = None
    coordinator.get_network.return_value = None
    config_entry = MagicMock()
    ssid = {"networkId": "N_1", "number": 0, "name": "Guest", "enabled": True}

    names: set[str] = set()
    for desc in SSID_SENSOR_DESCRIPTIONS:
        assert desc.name is not None and isinstance(desc.name, str)
        sensor = MerakiSSIDSensor(coordinator, config_entry, ssid, desc)
        assert sensor.name is not None
        assert sensor.name not in names
        names.add(sensor.name)


def test_wan_connectivity_uses_binary_sensor_device_class() -> None:
    """WAN connectivity entities must be binary sensors with CONNECTIVITY class."""
    device = MerakiDevice(
        serial="Q2MX-1",
        name="MX",
        model="MX68",
        status="online",
        wan1_ip="1.2.3.4",
        wan2_ip=None,
    )
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.data = {"devices": [device]}
    coordinator.get_device.return_value = device
    entry = MagicMock()
    entry.options = {}

    wan1 = MerakiWAN1ConnectivitySensor(coordinator, device, entry)
    wan2 = MerakiWAN2ConnectivitySensor(coordinator, device, entry)

    assert wan1.device_class == BinarySensorDeviceClass.CONNECTIVITY
    assert wan2.device_class == BinarySensorDeviceClass.CONNECTIVITY
    assert wan1.is_on is True
    assert wan2.is_on is False


def test_data_usage_metadata_constant_and_decimal_math() -> None:
    """Data usage must keep DATA_SIZE/MEASUREMENT/MB constant and return None when disabled."""
    device = MerakiDevice(
        serial="Q2MX-2", name="MX", model="MX68", network_id="N_1", status="online"
    )
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.get_device.return_value = device
    coordinator.data = {"appliance_traffic": {"N_1": {"error": "disabled"}}}
    entry = MagicMock()
    entry.options = {}

    sensor = MerakiDataUsageSensor(coordinator, device, entry)
    sensor.async_write_ha_state = MagicMock()

    assert sensor.device_class == SensorDeviceClass.DATA_SIZE
    assert sensor.state_class == SensorStateClass.MEASUREMENT
    assert sensor.native_unit_of_measurement == UnitOfInformation.MEGABYTES
    assert sensor.native_value is None
    assert sensor.extra_state_attributes["status"] == "disabled"

    # Decimal SI math: 1000 KB sent + 2000 KB recv = 3.0 MB
    coordinator.data = {
        "appliance_traffic": {"N_1": [{"sent": 1000, "recv": 2000}]}
    }
    sensor._handle_coordinator_update()
    assert sensor.native_value == 3.0
    assert sensor.state_class == SensorStateClass.MEASUREMENT
    assert sensor.native_unit_of_measurement == UnitOfInformation.MEGABYTES


def test_sensor_metadata_for_poe_energy_camera_and_bandwidth() -> None:
    """Verify fixed device_class, state_class, and decimal Mb/s math."""
    device = MerakiDevice(
        serial="Q2SW-1",
        name="Switch",
        model="MS120",
        status="online",
        uplinks=[{"interface": "wan1", "sent": 7_500_000}],
    )
    coordinator = MagicMock()
    coordinator.data = {"devices": [device]}
    coordinator.get_device.return_value = device
    entry = MagicMock()
    entry.options = {}

    poe = MerakiPoeUsageSensor(coordinator, device)
    assert poe.device_class == SensorDeviceClass.POWER

    energy = MerakiSwitchPortEnergySensor(
        coordinator, device, {"portId": "1", "powerUsageInWh": 42.5}, entry
    )
    assert energy.device_class == SensorDeviceClass.ENERGY
    assert energy.state_class == SensorStateClass.TOTAL

    person = MerakiPersonCountSensor(coordinator, device)  # type: ignore[arg-type]
    assert person.state_class == SensorStateClass.MEASUREMENT

    bw = MerakiBandwidthSensor(
        coordinator,
        device,
        entry,
        "wan1",
        "sent",
        SensorEntityDescription(key="wan1_bandwidth_sent", name="WAN1 Upload"),
    )
    # 7,500,000 bytes * 8 = 60,000,000 bits / 60s = 1,000,000 bps = 1.0 Mb/s decimal
    assert bw.native_unit_of_measurement == UnitOfDataRate.MEGABITS_PER_SECOND
    assert bw.native_value == 1.0


def test_port_entities_propagate_attribute_updates_when_state_unchanged() -> None:
    """Port sensors and binary sensors must call async_write_ha_state on attribute changes."""
    port_v1 = {"portId": "1", "status": "Connected", "enabled": True, "speed": "100 Mbps"}
    port_v2 = {"portId": "1", "status": "Connected", "enabled": True, "speed": "1 Gbps"}
    device = MerakiDevice(
        serial="Q2SW-2", name="SW", model="MS120", status="online", switch_ports=[port_v1]
    )
    coordinator = MagicMock()
    coordinator.data = {"devices": [device]}
    coordinator.get_device.return_value = device
    entry = MagicMock()

    status_sensor = MerakiSwitchPortSensor(coordinator, device, port_v1, entry)
    status_sensor.async_write_ha_state = MagicMock()
    bin_sensor = SwitchPortSensor(coordinator, device, port_v1)
    bin_sensor.async_write_ha_state = MagicMock()
    poe_sensor = MerakiSwitchPoESensor(coordinator, device, port_v1, entry)  # type: ignore[arg-type]
    poe_sensor.async_write_ha_state = MagicMock()

    # State stays "Connected" / True / 0.0, but speed attribute changes
    device.switch_ports = [port_v2]
    status_sensor._handle_coordinator_update()
    bin_sensor._handle_coordinator_update()
    poe_sensor._handle_coordinator_update()

    status_sensor.async_write_ha_state.assert_called_once()
    bin_sensor.async_write_ha_state.assert_called_once()
    poe_sensor.async_write_ha_state.assert_called_once()
    assert status_sensor.extra_state_attributes["speed"] == "1 Gbps"
    assert bin_sensor.extra_state_attributes["speed"] == "1 Gbps"


def test_naming_fixes_tracker_ssid_text_and_traffic_shaping() -> None:
    """Verify no duplicate/None entity names on tracker, SSID text, and traffic shaping."""
    coordinator = MagicMock()
    coordinator.data = {}
    network = MerakiNetwork(id="N_1", name="HQ")
    coordinator.get_network.return_value = network
    entry = MagicMock()
    entry.options = {}

    tracker = MerakiClientTracker(
        coordinator,
        {"mac": "aa:bb:cc:dd:ee:ff", "description": "Laptop", "status": None},
        entry,
    )
    assert tracker.has_entity_name is True
    assert tracker._attr_name is None
    assert tracker.extra_state_attributes["status"] == "offline"

    ssid_text = MerakiSSIDNameText(
        coordinator,
        MagicMock(),
        entry,
        {"networkId": "N_1", "number": 0, "name": "Guest"},
    )
    assert ssid_text.name == "SSID Guest Name"

    ts_switch = MerakiTrafficShapingSwitch(
        coordinator, entry, "N_1", MerakiTrafficShaping(enabled=True)
    )
    assert ts_switch.has_entity_name is True
