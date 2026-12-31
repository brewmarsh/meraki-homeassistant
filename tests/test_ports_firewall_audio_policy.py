"""Unit tests for switch port, appliance port, firewall rule, camera audio, and group policy entities."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiFirewallRule
from custom_components.meraki_ha.meraki_select.meraki_group_policy_select import (
    MerakiGroupPolicySelect,
)
from custom_components.meraki_ha.sensor.device.camera_audio_detection import (
    MerakiCameraAudioDetectionSensor,
)
from custom_components.meraki_ha.switch.firewall_rule import MerakiFirewallRuleSwitch
from custom_components.meraki_ha.switch.switch_port import (
    MerakiAppliancePortSwitch,
    MerakiSwitchPortToggle,
)


async def test_switch_and_appliance_port_switches() -> None:
    """Cover MerakiSwitchPortToggle and MerakiAppliancePortSwitch."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    sw_dev = MerakiDevice(
        serial="SW1",
        model="MS220",
        switch_ports=[None, {"portId": "1", "enabled": False}],
    )
    coord = MagicMock()
    coord.last_update_success = True
    coord.is_pending.return_value = False
    coord.get_device.return_value = sw_dev
    coord.data = {"devices": [sw_dev]}
    coord.api.switch.update_device_switch_port = AsyncMock()
    coord.api.appliance.update_network_appliance_port = AsyncMock()

    # Missing portId -> defaults to unknown, toggle returns early
    bad_sw = MerakiSwitchPortToggle(coord, sw_dev, {}, entry)
    await bad_sw.async_turn_on()

    sw = MerakiSwitchPortToggle(coord, sw_dev, {"portId": "1", "enabled": True}, entry)
    sw.async_write_ha_state = MagicMock()
    assert sw.available is True
    assert sw.is_on is True

    # Coordinator update branches: None, device missing, non-list ports, missing port, match
    coord.data = None
    sw._handle_coordinator_update()
    coord.data = {"devices": [sw_dev]}
    coord.get_device.return_value = None
    sw._handle_coordinator_update()
    coord.get_device.return_value = sw_dev

    sw_dev.switch_ports = "not-a-list"  # type: ignore[assignment]
    sw._handle_coordinator_update()
    sw_dev.switch_ports = [{"portId": "99"}]
    sw._handle_coordinator_update()
    sw_dev.switch_ports = [None, {"portId": "1", "enabled": False}]
    sw._handle_coordinator_update()
    assert sw.is_on is False

    # Pending update skips overwrite
    coord.is_pending.return_value = True
    sw._update_internal_state()
    coord.is_pending.return_value = False

    # Optimistic turn on & failure rollback
    await sw.async_turn_on()
    assert sw.is_on is True
    coord.api.switch.update_device_switch_port.side_effect = RuntimeError("fail")
    with pytest.raises(RuntimeError):
        await sw.async_turn_off()
    assert sw.is_on is True
    coord.cancel_pending_update.assert_called()

    # Appliance port switch (with & without network_id)
    mx = MerakiDevice(
        serial="MX1",
        network_id="N1",
        model="MX68",
        appliance_ports=[SimpleNamespace(to_dict=lambda: {"number": 2, "enabled": True})],
    )
    coord.get_device.return_value = mx
    ap_sw = MerakiAppliancePortSwitch(coord, mx, {"number": 2, "enabled": False}, entry)
    ap_sw.async_write_ha_state = MagicMock()
    ap_sw._handle_coordinator_update()
    assert ap_sw.is_on is True
    await ap_sw.async_turn_off()
    coord.api.appliance.update_network_appliance_port.assert_awaited_once()

    mx.network_id = None
    with pytest.raises(ValueError):
        await ap_sw.async_turn_on()


async def test_firewall_rule_switch_camera_audio_and_group_policy() -> None:
    """Cover MerakiFirewallRuleSwitch, MerakiCameraAudioDetectionSensor, and MerakiGroupPolicySelect."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    coord = MagicMock()
    coord.last_update_success = True
    coord.is_pending.return_value = False
    coord.async_request_refresh = AsyncMock()
    coord.api.appliance.update_l3_firewall_rules = AsyncMock()

    rule = MerakiFirewallRule(comment="Allow Web", policy="allow", protocol="tcp")
    with pytest.raises(ValueError):
        MerakiFirewallRuleSwitch(coord, entry, "", rule, 0)

    fw = MerakiFirewallRuleSwitch(coord, entry, "N1", rule, 0)
    fw.async_write_ha_state = MagicMock()
    assert fw.is_on is True

    coord.data = None
    fw._handle_coordinator_update()
    await fw.async_turn_off()  # early return inside _call when data is None

    deny_rule = MerakiFirewallRule(comment="Allow Web", policy="deny", protocol="tcp")
    coord.data = {"l3_firewall_rules": {"N1": [deny_rule]}}
    coord.is_pending.return_value = True
    fw._update_internal_state()
    coord.is_pending.return_value = False
    fw._handle_coordinator_update()
    assert fw.is_on is False

    await fw.async_turn_on()
    await fw.async_turn_off()
    assert coord.api.appliance.update_l3_firewall_rules.await_count == 2

    # Camera audio detection sensor
    cam = MerakiDevice(serial="CAM1", model="MV12", sense_settings={"audioDetection": {"enabled": True}})
    coord.get_device.return_value = cam
    audio = MerakiCameraAudioDetectionSensor(coord, cam, entry)
    audio.async_write_ha_state = MagicMock()
    assert audio.native_value == "enabled"
    assert audio.available is True

    cam.sense_settings = {"audioDetection": {"enabled": False}}
    audio._handle_coordinator_update()
    assert audio.native_value == "disabled"

    cam.sense_settings = {"audioDetection": {}}
    audio._handle_coordinator_update()
    assert audio.native_value is None and audio.available is False

    cam.sense_settings = None
    audio._handle_coordinator_update()
    assert audio.available is False

    coord.get_device.return_value = None
    audio._handle_coordinator_update()
    assert audio.available is False

    # MerakiGroupPolicySelect
    client = MagicMock()
    client.wireless.update_network_wireless_ssid = AsyncMock()
    coord.static_data = {
        "group_policies_N1": [{"groupPolicyId": "101", "name": "Kids"}]
    }
    coord.get_ssid.return_value = {
        "networkId": "N1",
        "number": 0,
        "name": "Corp",
        "defaultPolicy": "Group policy",
        "groupPolicyId": "101",
    }
    gp = MerakiGroupPolicySelect(
        coord, client, entry, {"networkId": "N1", "number": 0, "name": "Corp"}
    )
    gp.async_write_ha_state = MagicMock()
    assert gp.current_option == "Kids"
    assert gp.device_info is not None

    await gp.async_select_option("Blocked")
    await gp.async_select_option("Kids")
    with pytest.raises(ValueError):
        await gp.async_select_option("NoSuchPolicy")

    coord.get_ssid.return_value = {"defaultPolicy": "Blocked"}
    gp._handle_coordinator_update()
    assert gp.current_option == "Blocked"

    coord.get_ssid.return_value = {"defaultPolicy": "Other"}
    gp._handle_coordinator_update()
    assert gp.current_option == "Allowed"

    coord.get_ssid.return_value = None
    gp._handle_coordinator_update()
    assert gp.current_option is None

    coord.is_pending.return_value = True
    gp._update_internal_state()
