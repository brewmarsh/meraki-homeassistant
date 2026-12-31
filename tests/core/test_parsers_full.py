"""Unit tests for sensor, wireless, network, switch, and appliance parsers."""

from __future__ import annotations

from custom_components.meraki_ha.core.errors import (
    MerakiInformationalError,
    MerakiTrafficAnalysisError,
    MerakiVlansDisabledError,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork
from custom_components.meraki_ha.core.parsers.appliance import (
    parse_appliance_data,
    parse_appliance_ports,
)
from custom_components.meraki_ha.core.parsers.network import parse_network_data
from custom_components.meraki_ha.core.parsers.sensors import parse_sensor_data
from custom_components.meraki_ha.core.parsers.switch import parse_switch_data
from custom_components.meraki_ha.core.parsers.wireless import (
    parse_wireless_data,
    update_processed_wireless_data,
)


def test_parse_sensor_data_all_metrics() -> None:
    """Cover every metric handler, numeric variants, and battery merge."""
    dev = MerakiDevice(serial="MT1")
    dev_no_serial = MerakiDevice(serial="")
    dev_empty = MerakiDevice(serial="MT2")

    readings = [
        {
            "serial": "MT1",
            "readings": [
                {"metric": "temperature", "temperature": {"celsius": 21.5}},
                {"metric": "humidity", "humidity": {"relativePercentage": 45}},
                {"metric": "co2", "co2": {"concentration": 420}},
                {"metric": "tvoc", "tvoc": {"concentration": 15}},
                {"metric": "noise", "noise": {"ambient": {"level": 35}}},
                {"metric": "pm25", "pm25": {"concentration": 5}},
                {"metric": "realPower", "realPower": {"draw": 12.5}},
                {"metric": "apparentPower", "apparentPower": {"apparentPower": 14.0}},
                {"metric": "powerFactor", "powerFactor": {"percentage": 95}},
                {"metric": "frequency", "frequency": {"level": 60.0}},
                {"metric": "energy", "energy": {"kWh": 1.2}},
                {"metric": "current", "current": {"draw": 0.5}},
                {"metric": "voltage", "voltage": {"level": 120.1}},
                {"metric": "door", "door": {"open": True}},
                {"metric": "water", "water": {"present": False}},
                {"metric": "button", "button": {"pressType": "short"}},
                {"metric": "downstreamPower", "downstreamPower": {"enabled": True}},
            ],
        }
    ]
    battery = [
        {"serial": "MT1", "readings": [{"metric": "battery", "battery": {"percentage": 99}}]}
    ]
    res = parse_sensor_data([dev, dev_no_serial, dev_empty], readings, battery)
    assert "MT1" in res["sensor_readings"]
    assert dev.temperature == 21.5 and dev.battery == 99 and dev.door_open is True
    assert dev.outlet_status is True and dev.energy == 1.2

    # Numeric scalar variants and downstream_power value fallback
    dev2 = MerakiDevice(serial="MT3")
    parse_sensor_data(
        [dev2],
        [
            {
                "serial": "MT3",
                "readings": [
                    {"metric": "power", "power": 10},
                    {"metric": "apparentPower", "apparentPower": 11},
                    {"metric": "frequency", "frequency": 50},
                    {"metric": "energy", "energy": 2.5},
                    {"metric": "downstream_power", "value": False},
                ],
            }
        ],
        None,
    )
    assert dev2.real_power == 10.0 and dev2.apparent_power == 11.0
    assert dev2.frequency == 50 and dev2.energy == 2.5 and dev2.outlet_status is False


def test_parse_wireless_data_and_updates() -> None:
    """Cover update_processed_wireless_data, parse_wireless_data, and previous_data fallbacks."""
    processed: dict[str, object] = {}
    update_processed_wireless_data(processed, {})
    update_processed_wireless_data(
        processed,
        {
            "ssids": [{"networkId": "N1", "number": 0, "name": "Corp"}],
            "wireless_settings": {"N1": []},
            "rf_profiles": {"N1": [{"id": "rf1"}]},
            "group_policies": {"N1": [{"id": "gp1"}]},
        },
    )
    # Duplicate SSID skipped
    update_processed_wireless_data(
        processed,
        {"ssids": [{"networkId": "N1", "number": 0, "name": "Corp"}]},
    )
    assert len(processed["ssids"]) == 1  # type: ignore[arg-type]

    nets = [MerakiNetwork(id="N1"), MerakiNetwork(id="N2"), MerakiNetwork(id="")]
    detail = {
        "ssids_N1": [
            "bad",
            {"number": 0, "name": "Corp"},
            {"number": 1, "name": "Unconfigured SSID 2"},
            {"number": 2},
        ],
        "rf_profiles_N1": [{"id": "rf1"}],
        "group_policies_N1": [{"id": "gp1"}],
    }
    clients = [
        {"networkId": "N1", "ssid": "Corp", "status": "Online"},
        {"networkId": "N1", "ssid": "Corp", "status": "Offline"},
    ]
    prev_nested = {
        "wireless_settings": {"N2": [{"networkId": "N2", "number": 0, "name": "Prev"}]},
        "rf_profiles": {"N2": [{"id": "rf_prev"}]},
        "group_policies": {"N2": [{"id": "gp_prev"}]},
    }
    parsed = parse_wireless_data(detail, nets, prev_nested, clients)
    assert parsed["wireless_settings"]["N1"][0]["clientCount"] == 1
    assert parsed["wireless_settings"]["N2"][0]["name"] == "Prev"

    # Flat key fallbacks and empty previous_data
    prev_flat = {
        "ssids_N2": [{"name": "Flat"}],
        "rf_profiles_N2": [{"id": "rf_flat"}],
        "group_policies_N2": [{"id": "gp_flat"}],
    }
    parsed_flat = parse_wireless_data({}, [MerakiNetwork(id="N2")], prev_flat, None)
    assert parsed_flat["wireless_settings"]["N2"] == [{"name": "Flat"}]
    assert parsed_flat["rf_profiles"]["N2"] == [{"id": "rf_flat"}]
    assert parsed_flat["group_policies"]["N2"] == [{"id": "gp_flat"}]

    parsed_empty = parse_wireless_data({}, [MerakiNetwork(id="N2")], {}, None)
    assert parsed_empty["ssids"] == []


def test_parse_network_switch_and_appliance_data() -> None:
    """Cover parse_network_data, parse_switch_data, and parse_appliance_data."""
    disabled: set[str] = set()
    nets = [MerakiNetwork(id="N1"), MerakiNetwork(id="N2"), MerakiNetwork(id="N3")]
    detail = {
        "traffic_N1": MerakiTrafficAnalysisError("off"),
        "vlans_N1": MerakiVlansDisabledError("disabled"),
        "l3_firewall_rules_N1": {"rules": [{"comment": "r1"}]},
        "traffic_shaping_N1": {"globalBandwidthLimits": {}},
        "vpn_status_N1": {"mode": "hub"},
        "rf_profiles_N1": [{"id": "rf1"}],
        "content_filtering_N1": {"blockedUrlCategories": []},
        "traffic_N2": {"sent": 1},
        "vlans_N2": MerakiInformationalError("VLANs are not enabled"),
        "vlans_N3": {"items": [{"id": 1, "name": "Default"}]},
    }
    prev = {
        "appliance_traffic": {"N3": {"sent": 5}},
        "vlans": {"N3": []},
        "l3_firewall_rules": {"N2": []},
        "traffic_shaping": {"N2": None},
        "vpn_status": {"N2": None},
        "rf_profiles": {"N2": [{"id": "p"}]},
        "content_filtering": {"N2": {"ok": True}},
        "traffic_N3": {"sent": 9},
        "rf_profiles_N3": [{"id": "flat"}],
        "content_filtering_N3": {"flat": True},
    }
    res = parse_network_data(detail, nets, prev, disabled)
    assert "traffic_N1" in disabled and "vlans_N1" in disabled and "vlans_N2" in disabled
    assert res["appliance_traffic"]["N2"] == {"sent": 1}
    assert res["rf_profiles"]["N3"] == [{"id": "flat"}]
    assert res["content_filtering"]["N3"] == {"flat": True}
    assert len(res["vlans"]["N3"]) == 1

    # Switch parser
    sw = MerakiDevice(serial="SW1", product_type="switch")
    ap = MerakiDevice(serial="AP1", product_type="wireless")
    parse_switch_data([sw, ap], {"switch_ports_SW1": [{"portId": "1"}]})
    assert sw.switch_ports == [{"portId": "1"}]

    # Appliance parser
    mx = MerakiDevice(serial="MX1", network_id="N1", uplinks=[{"interface": "wan1", "latencyMs": 10}])
    assert parse_appliance_data([mx], {"appliance_uplink_statuses": RuntimeError("e")}) == {}
    assert parse_appliance_data([mx], {}) == {}

    parse_appliance_data(
        [mx],
        {
            "appliance_uplink_statuses": [
                {"serial": ""},
                {"serial": "MX1", "uplinks": [{"interface": "wan1", "status": "active"}]},
            ],
            "appliance_ports_N1": [{"interface": "1", "enabled": True}],
        },
    )
    assert mx.uplinks[0]["latencyMs"] == 10 and mx.uplinks[0]["status"] == "active"
    assert "1" in mx.ports

    # Previous data fallback for ports + empty/bad port handling
    mx2 = MerakiDevice(serial="MX1", network_id="N1")
    parse_appliance_data(
        [mx2],
        {},
        {
            "appliance_uplink_statuses": [{"serial": "MX1", "uplinks": [{"interface": "wan1"}]}],
            "devices_by_serial": {"MX1": mx},
        },
    )
    assert mx2.ports == mx.ports
    from unittest.mock import patch

    parse_appliance_ports([mx2], {})
    with patch(
        "custom_components.meraki_ha.core.parsers.appliance.MerakiAppliancePort.from_dict",
        side_effect=ValueError("bad port"),
    ):
        parse_appliance_ports([mx2], {"MX1": [{"number": "1"}]})
