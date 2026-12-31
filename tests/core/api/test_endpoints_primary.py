"""Unit tests for camera, wireless, devices, sensor, and switch API endpoints."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.meraki_ha.core.api.endpoints.camera import CameraEndpoints
from custom_components.meraki_ha.core.api.endpoints.devices import DevicesEndpoints
from custom_components.meraki_ha.core.api.endpoints.sensor import SensorEndpoints
from custom_components.meraki_ha.core.api.endpoints.switch import SwitchEndpoints
from custom_components.meraki_ha.core.api.endpoints.wireless import WirelessEndpoints


def _make_client(return_value: Any = None, side_effect: Any = None) -> MagicMock:
    """Build a mock API client whose run_async returns/raises the configured result."""
    client = MagicMock()
    client.organization_id = "org_1"
    client.has_dashboard = True
    client.dashboard = MagicMock()
    if side_effect is not None:
        client.run_async = AsyncMock(side_effect=side_effect)
    else:
        client.run_async = AsyncMock(return_value=return_value)
    client.run_with_semaphore = MagicMock(side_effect=lambda coro: coro)
    del client.run_with_cache
    return client


async def test_camera_endpoints_happy_and_guard_paths() -> None:
    """Cover all CameraEndpoints methods, snake_case mapping, empty serial, and non-expected types."""
    ep = CameraEndpoints(_make_client({"ok": True}))
    assert await ep.get_camera_sense_settings("") == {}
    assert await ep.get_camera_video_settings("") == {}
    assert await ep.get_device_camera_video_link("") == {}
    assert await ep.update_camera_video_settings("") == {}
    assert await ep.update_camera_sense_settings("") == {}
    assert await ep.get_device_camera_analytics_recent("") == []
    assert await ep.get_device_camera_analytics_zones("") == []
    assert await ep.generate_device_camera_snapshot("") == {}

    assert await ep.get_camera_sense_settings("C1") == {"ok": True}
    assert await ep.get_camera_video_settings("C1") == {"ok": True}
    assert await ep.get_device_camera_video_link("C1") == {"ok": True}
    assert await ep.update_camera_video_settings(
        "C1", external_rtsp_enabled=True, customKey=1
    ) == {"ok": True}
    assert await ep.update_camera_sense_settings(
        "C1", sense_enabled=True, other=2
    ) == {"ok": True}
    assert await ep.generate_device_camera_snapshot("C1") == {"ok": True}

    ep_list = CameraEndpoints(_make_client([{"id": 1}]))
    assert await ep_list.get_device_camera_analytics_recent("C1") == [{"id": 1}]
    assert await ep_list.get_device_camera_analytics_zones("C1") == [{"id": 1}]

    # Type-mismatch branches
    ep_bad_dict = CameraEndpoints(_make_client(["not-dict"]))
    assert await ep_bad_dict.get_camera_sense_settings("C2") == {}
    assert await ep_bad_dict.get_camera_video_settings("C2") == {}
    assert await ep_bad_dict.get_device_camera_video_link("C2") == {}
    assert await ep_bad_dict.update_camera_video_settings("C2") == {}
    assert await ep_bad_dict.update_camera_sense_settings("C2") == {}
    assert await ep_bad_dict.generate_device_camera_snapshot("C2") == {}

    ep_bad_list = CameraEndpoints(_make_client({"not": "list"}))
    assert await ep_bad_list.get_device_camera_analytics_recent("C2") == []
    assert await ep_bad_list.get_device_camera_analytics_zones("C2") == []


async def test_wireless_endpoints_full() -> None:
    """Cover all WirelessEndpoints methods, task helpers, and edge cases."""
    ep_list = WirelessEndpoints(_make_client([{"number": 0, "name": "Corp"}]))
    assert await ep_list.get_network_ssids("N1") == [{"number": 0, "name": "Corp"}]
    assert await ep_list.get_network_wireless_rf_profiles("N1") == [
        {"number": 0, "name": "Corp"}
    ]

    ep_dict = WirelessEndpoints(_make_client({"id": "1"}))
    assert await ep_dict.get_wireless_settings("AP1") == {"id": "1"}
    assert await ep_dict.get_network_wireless_ssid("N1", "0") == {"id": "1"}
    assert await ep_dict.update_network_wireless_ssid("N1", "0", enabled=True) == {
        "id": "1"
    }
    assert await ep_dict.get_network_wireless_ssid_l7_firewall_rules("N1", "0") == {
        "id": "1"
    }
    assert await ep_dict.update_network_wireless_ssid_l7_firewall_rules(
        "N1", "0", rules=[]
    ) == {"id": "1"}
    assert await ep_dict.create_identity_psk(
        "N1", "0", "Guest", group_policy_id="100", passphrase="secret"
    ) == {"id": "1"}
    await ep_dict.delete_identity_psk("N1", "0", "psk1")

    # Dashboard is None guards
    no_dash = _make_client()
    no_dash.dashboard = None
    ep_no_dash = WirelessEndpoints(no_dash)
    assert await ep_no_dash.create_identity_psk("N1", "0", "G") == {}
    await ep_no_dash.delete_identity_psk("N1", "0", "psk1")

    # Type mismatches
    ep_bad_list = WirelessEndpoints(_make_client({"not": "list"}))
    assert await ep_bad_list.get_network_ssids("N2") == []
    assert await ep_bad_list.get_network_wireless_rf_profiles("N2") == []
    ep_bad_dict = WirelessEndpoints(_make_client(["not-dict"]))
    assert await ep_bad_dict.get_wireless_settings("AP2") == {}
    assert await ep_bad_dict.get_network_wireless_ssid("N2", "0") == {}
    assert await ep_bad_dict.update_network_wireless_ssid("N2", "0") == {}
    assert await ep_bad_dict.get_network_wireless_ssid_l7_firewall_rules("N2", "0") == {}
    assert (
        await ep_bad_dict.update_network_wireless_ssid_l7_firewall_rules("N2", "0") == {}
    )
    assert await ep_bad_dict.create_identity_psk("N2", "0", "G") == {}

    # Task builders and detail processing
    tasks = ep_list.get_network_detail_tasks("N1", ["wireless"])
    assert set(tasks.keys()) == {"ssids_N1", "rf_profiles_N1"}
    for coro in tasks.values():
        coro.close()
    tasks_cached = ep_list.get_network_detail_tasks(
        "N1", ["wireless"], static_data={"rf_profiles_N1": []}
    )
    assert set(tasks_cached.keys()) == {"ssids_N1"}
    for coro in tasks_cached.values():
        coro.close()

    processed = ep_list.process_network_detail_data(
        {
            "ssids_N1": [{"name": "Corp"}, {"name": "Unconfigured SSID 2"}],
            "rf_profiles_N1": [{"id": "rf1"}],
        },
        "N1",
        None,
    )
    assert len(processed["ssids"]) == 1 and processed["ssids"][0]["networkId"] == "N1"
    assert processed["rf_profiles"]["N1"] == [{"id": "rf1"}]

    fallback = ep_list.process_network_detail_data(
        {},
        "N1",
        {"ssids_N1": [{"name": "Old"}], "rf_profiles_N1": [{"id": "old"}]},
    )
    assert fallback["ssids"] == [{"name": "Old"}]
    assert fallback["rf_profiles"]["N1"] == [{"id": "old"}]


async def test_devices_sensor_and_switch_endpoints() -> None:
    """Cover DevicesEndpoints, SensorEndpoints, and SwitchEndpoints."""
    dev_ok = DevicesEndpoints(_make_client({"serial": "S1"}))
    assert await dev_ok.get_device("S1") == {"serial": "S1"}
    assert await dev_ok.update_device("S1", name="New") == {"serial": "S1"}
    assert await dev_ok.get_device_management_interface("S1") == {"serial": "S1"}
    assert await dev_ok.update_device_management_interface("S1", wan1={}) == {
        "serial": "S1"
    }
    assert await dev_ok.get_device_clients("S1") == []

    dev_list = DevicesEndpoints(_make_client([{"mac": "aa"}]))
    assert await dev_list.get_device_clients("S1") == [{"mac": "aa"}]
    assert await dev_list.get_device("S1") == {}
    assert await dev_list.update_device("S1") == {}
    assert await dev_list.get_device_management_interface("S1") == {}
    assert await dev_list.update_device_management_interface("S1") == {}

    # SensorEndpoints
    sen_ok = SensorEndpoints(_make_client([{"serial": "MT1"}]))
    assert await sen_ok.get_organization_sensor_readings_latest_for_serials([], ["co2"]) == []
    assert await sen_ok.get_organization_sensor_readings_latest_for_serials(
        ["MT1"], ["co2"]
    ) == [{"serial": "MT1"}]
    assert await sen_ok.get_organization_sensor_readings_latest() == [{"serial": "MT1"}]
    assert await sen_ok.get_device_sensor_relationships("MT1") == [{"serial": "MT1"}]

    sen_cmd = SensorEndpoints(_make_client({"commandId": "1"}))
    assert await sen_cmd.create_device_sensor_command("MT1", "refreshData") == {
        "commandId": "1"
    }

    err404 = RuntimeError("404 Not Found")
    sen_404 = SensorEndpoints(_make_client(side_effect=err404))
    assert await sen_404.get_organization_sensor_readings_latest_for_serials(
        ["MT2"], ["co2"]
    ) == []
    assert await sen_404.get_organization_sensor_readings_latest() == []

    from custom_components.meraki_ha.core.errors import MerakiConnectionError

    sen_500 = SensorEndpoints(_make_client(side_effect=RuntimeError("500 boom")))
    with pytest.raises(MerakiConnectionError):
        await sen_500.get_organization_sensor_readings_latest_for_serials(
            ["MT3"], ["co2"]
        )
    with pytest.raises(MerakiConnectionError):
        await sen_500.get_organization_sensor_readings_latest()

    # SwitchEndpoints
    sw_ok = SwitchEndpoints(_make_client([{"portId": "1"}]))
    assert await sw_ok.get_device_switch_ports_statuses("SW1") == [{"portId": "1"}]
    assert await sw_ok.get_switch_ports("SW1") == [{"portId": "1"}]
    assert await sw_ok.cycle_device_switch_ports("SW1", ["1"]) == [{"portId": "1"}]
    assert await sw_ok.update_device_switch_port("SW1", "1", enabled=True) == [
        {"portId": "1"}
    ]
    sw_empty = SwitchEndpoints(_make_client({}))
    assert await sw_empty.get_device_switch_ports_statuses("SW2") == []
    assert await sw_empty.get_switch_ports("SW2") == []
