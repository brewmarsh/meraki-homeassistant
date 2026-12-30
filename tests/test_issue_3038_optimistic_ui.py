"""Tests for Issue #3038: AGENTS.md Optimistic UI compliance & rollback."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.number import NumberDeviceClass
from homeassistant.const import UnitOfDataRate
from homeassistant.exceptions import HomeAssistantError

from custom_components.meraki_ha.button.device.camera_snapshot import (
    MerakiSnapshotButton,
)
from custom_components.meraki_ha.button.device.mt15_refresh_data import (
    MerakiMt15RefreshDataButton,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import (
    MerakiFirewallRule,
    MerakiNetwork,
    MerakiTrafficShaping,
    MerakiVlan,
    MerakiVpn,
)
from custom_components.meraki_ha.meraki_select.meraki_content_filtering import (
    MerakiContentFilteringSelect,
)
from custom_components.meraki_ha.meraki_select.meraki_group_policy_select import (
    MerakiGroupPolicySelect,
)
from custom_components.meraki_ha.meraki_select.rf_profile import MerakiRFProfileSelect
from custom_components.meraki_ha.meraki_select.vpn import MerakiVpnSelect
from custom_components.meraki_ha.number.uplink_bandwidth import (
    MerakiUplinkBandwidthNumber,
)
from custom_components.meraki_ha.switch.adult_content_filtering import (
    MerakiAdultContentFilteringSwitch,
)
from custom_components.meraki_ha.switch.camera_controls import AnalyticsSwitch
from custom_components.meraki_ha.switch.firewall_rule import MerakiFirewallRuleSwitch
from custom_components.meraki_ha.switch.meraki_device_led_switch import (
    MerakiDeviceLEDSwitch,
)
from custom_components.meraki_ha.switch.mt40_power_outlet import MerakiMt40PowerOutlet
from custom_components.meraki_ha.switch.traffic_shaping import (
    MerakiTrafficShapingSwitch,
)
from custom_components.meraki_ha.switch.vlan_dhcp import MerakiVLANDHCPSwitch
from custom_components.meraki_ha.switch.vpn import MerakiVPNSwitch
from custom_components.meraki_ha.text.meraki_ssid_name import MerakiSSIDNameText


def _make_coordinator() -> MagicMock:
    """Create a coordinator mock with real pending-update tracking."""
    pending: set[str] = set()
    coord = MagicMock()
    coord.data = {}
    coord.static_data = {}
    coord.last_update_success = True
    coord.async_request_refresh = AsyncMock()
    coord.register_pending_update = MagicMock(side_effect=lambda uid: pending.add(uid))
    coord.cancel_pending_update = MagicMock(
        side_effect=lambda uid: pending.discard(uid)
    )
    coord.is_pending = MagicMock(side_effect=lambda uid: uid in pending)
    coord.api = MagicMock()
    coord.api.wireless.update_network_wireless_ssid = AsyncMock()
    coord.api.appliance.update_traffic_shaping = AsyncMock()
    coord.api.appliance.update_l3_firewall_rules = AsyncMock()
    coord.api.appliance.update_network_vlan = AsyncMock()
    coord.api.appliance.update_vpn_status = AsyncMock()
    coord.api.devices.update_device_management_interface = AsyncMock()
    return coord


async def test_adult_content_filtering_optimistic_and_rollback() -> None:
    """Verify optimistic state, pending lock, and rollback on API error."""
    coord = _make_coordinator()
    ssid = {"networkId": "N_1", "number": 0, "name": "Guest", "adultContentFilteringEnabled": False}
    coord.get_network.return_value = MerakiNetwork(id="N_1", name="HQ")
    coord.get_ssid.return_value = ssid
    entry = MagicMock()
    entry.options = {}

    sw = MerakiAdultContentFilteringSwitch(coord, entry, ssid)
    sw.async_write_ha_state = MagicMock()
    assert sw.is_on is False

    # Optimistic turn_on registers pending and resists stale coordinator update
    await sw.async_turn_on()
    assert sw.is_on is True
    coord.register_pending_update.assert_called_once_with(sw.unique_id)
    sw._handle_coordinator_update()
    assert sw.is_on is True

    # Failure rolls back state, cancels pending, and raises HomeAssistantError
    coord.api.wireless.update_network_wireless_ssid.side_effect = RuntimeError("boom")
    with pytest.raises(HomeAssistantError):
        await sw.async_turn_off()
    assert sw.is_on is True
    coord.cancel_pending_update.assert_called_once_with(sw.unique_id)


async def test_camera_analytics_switch_optimistic_and_rollback() -> None:
    """Verify camera setting switches apply optimistic UI and roll back on error."""
    coord = _make_coordinator()
    device = MerakiDevice(serial="Q2MV-1", name="Cam", model="MV12")
    coord.get_device.return_value = device
    client = MagicMock()
    client.camera.update_camera_sense_settings = AsyncMock(
        side_effect=RuntimeError("api fail")
    )

    sw = AnalyticsSwitch(coord, client, device)
    sw.async_write_ha_state = MagicMock()
    assert sw.is_on is False

    with pytest.raises(HomeAssistantError):
        await sw.async_turn_on()
    assert sw.is_on is False
    coord.register_pending_update.assert_called_once_with(sw.unique_id)
    coord.cancel_pending_update.assert_called_once_with(sw.unique_id)


async def test_network_switches_rollback_on_failure() -> None:
    """Verify firewall, traffic shaping, VLAN DHCP, and VPN switches roll back."""
    coord = _make_coordinator()
    net = MerakiNetwork(id="N_1", name="HQ")
    rule = MerakiFirewallRule(
        comment="Block", policy="deny", protocol="tcp", src_cidr="any", dest_cidr="any"
    )
    ts = MerakiTrafficShaping(enabled=False)
    vlan = MerakiVlan(id="10", name="Corp", dhcp_handling="Do not respond to DHCP requests")
    vpn = MerakiVpn(mode="none")
    coord.get_network.return_value = net
    coord.data = {
        "l3_firewall_rules": {"N_1": [rule]},
        "traffic_shaping": {"N_1": ts},
        "vlans": {"N_1": [vlan]},
        "vpn_status": {"N_1": vpn},
    }
    entry = MagicMock()
    entry.domain = "meraki_ha"
    entry.options = {}

    coord.api.appliance.update_l3_firewall_rules.side_effect = RuntimeError("fail")
    coord.api.appliance.update_traffic_shaping.side_effect = RuntimeError("fail")
    coord.api.appliance.update_network_vlan.side_effect = RuntimeError("fail")
    coord.api.appliance.update_vpn_status.side_effect = RuntimeError("fail")

    for sw in (
        MerakiFirewallRuleSwitch(coord, entry, "N_1", rule, 0),
        MerakiTrafficShapingSwitch(coord, entry, "N_1", ts),
        MerakiVLANDHCPSwitch(coord, entry, "N_1", vlan),
        MerakiVPNSwitch(coord, entry, net),
    ):
        sw.async_write_ha_state = MagicMock()
        assert sw.is_on is False
        with pytest.raises(HomeAssistantError):
            await sw.async_turn_on()
        assert sw.is_on is False


async def test_mt40_and_led_switches_rollback_and_raise() -> None:
    """Verify MT40 outlet and LED switch revert state and raise HomeAssistantError."""
    coord = _make_coordinator()
    device = MerakiDevice(serial="Q3MT-1", name="Plug", model="MT40", network_id="N_1")
    device.outlet_status = False
    coord.get_device.return_value = device
    client = MagicMock()
    client.sensor.create_device_sensor_command = AsyncMock(
        side_effect=RuntimeError("offline")
    )
    entry = MagicMock()
    entry.options = {}

    mt40 = MerakiMt40PowerOutlet(coord, device, entry, client)
    mt40._attr_is_on = False
    mt40.async_write_ha_state = MagicMock()
    with pytest.raises(HomeAssistantError):
        await mt40.async_turn_on()
    assert mt40.is_on is False

    coord.api.devices.update_device_management_interface.side_effect = RuntimeError(
        "fail"
    )
    led = MerakiDeviceLEDSwitch(coord, device, entry)
    led._attr_is_on = True
    led.async_write_ha_state = MagicMock()
    with pytest.raises(HomeAssistantError):
        await led.async_turn_off()
    assert led.is_on is True


async def test_select_and_text_entities_optimistic_and_rollback() -> None:
    """Verify all 4 select entities and SSID name text roll back on failure."""
    coord = _make_coordinator()
    net = MerakiNetwork(id="N_1", name="HQ")
    ssid = {"networkId": "N_1", "number": 0, "name": "OldSSID", "defaultPolicy": "Allowed"}
    coord.get_network.return_value = net
    coord.get_ssid.return_value = ssid
    coord.data = {
        "ssids": [ssid],
        "content_filtering": {"N_1": {"blockedUrlCategories": []}},
        "rf_profiles": {"N_1": [{"id": "rf1", "name": "Indoor"}]},
        "vpn_status": {"N_1": MerakiVpn(mode="none")},
    }
    client = MagicMock()
    client.wireless.update_network_wireless_ssid = AsyncMock(
        side_effect=RuntimeError("fail")
    )
    client.appliance.update_network_appliance_content_filtering = AsyncMock(
        side_effect=RuntimeError("fail")
    )
    client.appliance.update_vpn_status = AsyncMock(side_effect=RuntimeError("fail"))
    entry = MagicMock()
    entry.options = {}

    gp = MerakiGroupPolicySelect(coord, client, entry, ssid)
    gp.async_write_ha_state = MagicMock()
    assert gp.current_option == "Allowed"
    with pytest.raises(HomeAssistantError):
        await gp.async_select_option("Blocked")
    assert gp.current_option == "Allowed"

    cf = MerakiContentFilteringSelect(coord, client, entry, net)
    cf.async_write_ha_state = MagicMock()
    assert cf.current_option == "None"
    with pytest.raises(HomeAssistantError):
        await cf.async_select_option("None")
    assert cf.current_option == "None"

    rf = MerakiRFProfileSelect(coord, client, entry, ssid)
    rf.async_write_ha_state = MagicMock()
    assert rf.current_option == "None"
    with pytest.raises(HomeAssistantError):
        await rf.async_select_option("Indoor")
    assert rf.current_option == "None"

    vpn_sel = MerakiVpnSelect(coord, client, entry, net)
    vpn_sel.async_write_ha_state = MagicMock()
    assert vpn_sel.current_option == "none"
    with pytest.raises(HomeAssistantError):
        await vpn_sel.async_select_option("spoke")
    assert vpn_sel.current_option == "none"

    txt = MerakiSSIDNameText(coord, client, entry, ssid)
    txt.async_write_ha_state = MagicMock()
    assert txt.native_value == "OldSSID"
    with pytest.raises(HomeAssistantError):
        await txt.async_set_value("NewSSID")
    assert txt.native_value == "OldSSID"


async def test_uplink_bandwidth_number_no_in_place_mutation_and_rollback() -> None:
    """Verify uplink bandwidth number avoids in-place mutation, uses HA units, rolls back."""
    coord = _make_coordinator()
    net = MerakiNetwork(id="N_1", name="HQ")
    original_limits = {"wan1": {"limitUp": 50000}}
    coord.data = {"traffic_shaping": {"N_1": {"bandwidthLimits": original_limits}}}
    coord.api.appliance.update_traffic_shaping.side_effect = RuntimeError("fail")
    entry = MagicMock()
    entry.options = {}

    num = MerakiUplinkBandwidthNumber(coord, entry, net, "wan1", "up")
    num.async_write_ha_state = MagicMock()
    assert num.device_class == NumberDeviceClass.DATA_RATE
    assert num.native_unit_of_measurement == UnitOfDataRate.KILOBITS_PER_SECOND
    assert num.native_value == 50000.0

    with pytest.raises(HomeAssistantError):
        await num.async_set_native_value(100000.0)
    assert num.native_value == 50000.0
    assert original_limits["wan1"]["limitUp"] == 50000


async def test_buttons_raise_home_assistant_error_on_api_failure() -> None:
    """Verify snapshot and MT15 refresh buttons raise HomeAssistantError on failure."""
    coord = _make_coordinator()
    dev = MerakiDevice(serial="Q2XX-1", name="Dev", model="MT15")
    entry = MagicMock()

    cam_svc = MagicMock()
    cam_svc.generate_snapshot = AsyncMock(side_effect=RuntimeError("cam fail"))
    snap_btn = MerakiSnapshotButton(coord, dev, cam_svc, entry)
    with pytest.raises(HomeAssistantError):
        await snap_btn.async_press()

    client = MagicMock()
    client.sensor.create_device_sensor_command = AsyncMock(
        side_effect=RuntimeError("sensor fail")
    )
    mt_btn = MerakiMt15RefreshDataButton(coord, dev, entry, client)
    with pytest.raises(HomeAssistantError):
        await mt_btn.async_press()
