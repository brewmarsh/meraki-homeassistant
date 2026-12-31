"""Comprehensive unit tests for NetworkHandler and WirelessHandler discovery."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_CLIENT_STATUS_SENSORS,
    CONF_ENABLE_DEVICE_SENSORS,
    CONF_ENABLE_DEVICE_TRACKER,
    CONF_ENABLE_NETWORK_SENSORS,
    CONF_ENABLE_SSID_SENSORS,
    CONF_ENABLE_TRAFFIC_SHAPING,
    CONF_ENABLE_VLAN_SENSORS,
    CONF_ENABLE_VPN_MANAGEMENT,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork, MerakiVlan
from custom_components.meraki_ha.discovery.handlers.network import NetworkHandler
from custom_components.meraki_ha.discovery.handlers.wireless import WirelessHandler


async def _collect(agen: object) -> list[object]:
    return [item async for item in agen]  # type: ignore[union-attr]


async def test_network_handler_discovery_and_error_paths() -> None:
    """Cover NetworkHandler filtering, option toggles, all sub-generators, and error handling."""
    coord = MagicMock()
    coord.api.organization_id = "org_1"
    coord.data = {
        "networks": [
            MerakiNetwork(id="N1", name="HQ", organization_id="org_1"),
            MerakiNetwork(id="N2", name="NoOrg", organization_id=None),
            {"id": "N3", "name": "DictNoOrg"},
            {"id": "N4", "name": "DictMatch", "organizationId": "org_1"},
            {"id": "N_OTHER", "name": "Other", "organizationId": "org_2"},
        ],
        "clients": [
            {"mac": "00:11:22:33:44:55", "networkId": "N1", "status": "Online"},
            {"mac": "02:11:22:33:44:55", "networkId": "N1"},  # randomized
            {"networkId": "N1"},  # missing mac
        ],
        "vlans": {
            "N1": [
                MerakiVlan(id=10, name="Corp", subnet="10.0.0.0/24"),
                None,
            ]
        },
        "devices": [],
        "traffic_shaping": {},
        "vpn_status": {},
        "content_filtering": {},
    }

    # Disabled network sensors -> empty
    entry_off = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_ENABLE_NETWORK_SENSORS: False}
    )
    assert await _collect(NetworkHandler(coord, entry_off, MagicMock()).discover_entities()) == []

    # Empty networks -> empty
    coord_empty = MagicMock()
    coord_empty.api.organization_id = "org_1"
    coord_empty.data = {"networks": []}
    entry_on = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={
            CONF_ENABLE_NETWORK_SENSORS: True,
            CONF_ENABLE_VPN_MANAGEMENT: True,
            CONF_ENABLE_CLIENT_STATUS_SENSORS: True,
            CONF_ENABLE_DEVICE_TRACKER: True,
            CONF_ENABLE_TRAFFIC_SHAPING: True,
            CONF_ENABLE_VLAN_SENSORS: True,
        },
    )
    assert await _collect(NetworkHandler(coord_empty, entry_on, MagicMock()).discover_entities()) == []

    # Full happy discovery across all 4 matching networks
    handler = NetworkHandler(coord, entry_on, MagicMock())
    entities = await _collect(handler.discover_entities())
    assert len(entities) >= 15

    # Disabled device tracker & VLAN sensors & non-list clients/vlans
    entry_disabled_subs = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={
            CONF_ENABLE_DEVICE_TRACKER: False,
            CONF_ENABLE_VLAN_SENSORS: False,
            CONF_ENABLE_CLIENT_STATUS_SENSORS: True,
        },
    )
    coord.data["clients"] = "not-a-list"
    coord.data["vlans"] = "not-a-dict"
    await _collect(NetworkHandler(coord, entry_disabled_subs, MagicMock()).discover_entities())

    # Exception resilience in every entity constructor
    coord.data["clients"] = [{"mac": "00:11:22:33:44:55", "networkId": "N1"}]
    coord.data["vlans"] = {"N1": [{"id": 10, "name": "Corp"}]}
    coord.data["networks"] = [MerakiNetwork(id="N1", name="HQ", organization_id="org_1")]
    with (
        patch(
            "custom_components.meraki_ha.meraki_select.meraki_content_filtering.MerakiContentFilteringSelect",
            side_effect=RuntimeError("cf"),
        ),
        patch(
            "custom_components.meraki_ha.meraki_select.vpn.MerakiVpnSelect",
            side_effect=RuntimeError("vpn"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.handlers.network.MerakiNetworkClientsSensor",
            side_effect=RuntimeError("nc"),
        ),
        patch(
            "custom_components.meraki_ha.sensor.client.status.MerakiClientStatusSensor",
            side_effect=RuntimeError("cs"),
        ),
        patch(
            "custom_components.meraki_ha.device_tracker.MerakiClientTracker",
            side_effect=RuntimeError("dt"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.handlers.network.TrafficShapingSensor",
            side_effect=RuntimeError("ts"),
        ),
        patch(
            "custom_components.meraki_ha.sensor.network.vlans_list.VlansListSensor",
            side_effect=RuntimeError("vl"),
        ),
        patch(
            "custom_components.meraki_ha.sensor.network.vlan.MerakiVLANStatusSensor",
            side_effect=RuntimeError("vs"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.handlers.network.MerakiNetworkHealthSensor",
            side_effect=RuntimeError("nh"),
        ),
    ):
        assert await _collect(NetworkHandler(coord, entry_on, MagicMock()).discover_entities()) == []


async def test_wireless_handler_discovery_and_edge_cases() -> None:
    """Cover WirelessHandler device/SSID discovery, option flags, RF profile lookup, and errors."""
    coord = MagicMock()
    coord.data = None
    entry = MockConfigEntry(domain=DOMAIN, data={})
    assert await _collect(WirelessHandler(coord, entry, MagicMock()).discover_entities()) == []

    ap = MerakiDevice(
        serial="AP1",
        name="Office AP",
        model="MR46",
        product_type="wireless",
        management_interface={"wan1": {}},
    )
    coord.data = {
        "devices": [object(), ap],
        "ssids": [
            "bad",
            {"networkId": "N1"},  # missing number
            {
                "networkId": "N1",
                "number": 0,
                "name": "Corp",
                "enabled": True,
                "ipAssignmentMode": "NAT mode",
            },
        ],
        "rf_profiles": {"N1": [{"id": "rf1", "name": "Indoor"}]},
        "group_policies": {"N1": []},
    }
    coord.get_ssid.return_value = coord.data["ssids"][2]

    entities = await _collect(WirelessHandler(coord, entry, MagicMock()).discover_entities())
    assert len(entities) >= 8

    # Disabled device & SSID sensors
    entry_off = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={CONF_ENABLE_DEVICE_SENSORS: False, CONF_ENABLE_SSID_SENSORS: False},
    )
    assert await _collect(WirelessHandler(coord, entry_off, MagicMock()).discover_entities()) == []

    # Non-list devices & ssids
    coord.data["devices"] = "bad"
    coord.data["ssids"] = "bad"
    assert await _collect(WirelessHandler(coord, entry, MagicMock()).discover_entities()) == []

    # Error handling in both loops
    coord.data["devices"] = [ap]
    coord.data["ssids"] = [{"networkId": "N1", "number": 0, "name": "Corp"}]
    with (
        patch(
            "custom_components.meraki_ha.discovery.handlers.wireless.MerakiAPClientCountSensor",
            side_effect=RuntimeError("ap"),
        ),
        patch(
            "custom_components.meraki_ha.switch.meraki_ssid_device_switch.MerakiSSIDEnabledSwitch",
            side_effect=RuntimeError("ssid"),
        ),
    ):
        assert await _collect(WirelessHandler(coord, entry, MagicMock()).discover_entities()) == []
