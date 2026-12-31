"""Unit tests for network, organization, and appliance API endpoints."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.meraki_ha.core.api.endpoints.appliance import ApplianceEndpoints
from custom_components.meraki_ha.core.api.endpoints.network import NetworkEndpoints
from custom_components.meraki_ha.core.api.endpoints.organization import (
    OrganizationEndpoints,
)
from custom_components.meraki_ha.core.errors import MerakiVlansDisabledError


def _make_client(return_value: Any = None, side_effect: Any = None) -> MagicMock:
    """Create a mock API client."""
    client = MagicMock()
    client.organization_id = "org_1"
    client.has_dashboard = True
    client.dashboard = MagicMock()
    client.organization = MagicMock()
    client.run_async = (
        AsyncMock(side_effect=side_effect)
        if side_effect is not None
        else AsyncMock(return_value=return_value)
    )
    del client.run_with_cache
    return client


async def test_network_endpoints_basic_and_events() -> None:
    """Cover NetworkEndpoints CRUD, events key mapping, and fallback types."""
    ep_list = NetworkEndpoints(_make_client([{"id": "1", "name": "wh", "url": "https://a"}]))
    assert await ep_list.get_network_clients(
        "N1", timespan=300, perPage=10, statuses=["Online"]
    ) == [{"id": "1", "name": "wh", "url": "https://a"}]
    assert await ep_list.get_network_traffic("N1", "combined") == [
        {"id": "1", "name": "wh", "url": "https://a"}
    ]
    assert await ep_list.get_webhooks("N1") == [{"id": "1", "name": "wh", "url": "https://a"}]
    assert await ep_list.find_webhook_by_name_and_url("N1", "wh", "https://a") is not None
    assert await ep_list.find_webhook_by_name_and_url("N1", "nope", "https://a") is None
    assert await ep_list.get_group_policies("N1") == [
        {"id": "1", "name": "wh", "url": "https://a"}
    ]
    await ep_list.delete_webhook("N1", "1")

    ep_dict = NetworkEndpoints(_make_client({"id": "ok"}))
    assert await ep_dict.create_group_policy("N1", "Kids") == {"id": "ok"}
    assert await ep_dict.create_network_firmware_upgrades_rollout("N1", "wireless") == {
        "id": "ok"
    }
    assert await ep_dict.update_network_client_policy("N1", "aa:bb", "Blocked") == {
        "id": "ok"
    }
    events = await ep_dict.get_network_events(
        "N1", product_type="wireless", per_page=10, ignored=None
    )
    assert events == {"id": "ok"}

    ep_bad = NetworkEndpoints(_make_client(["not-dict"]))
    assert await ep_bad.create_group_policy("N2", "Kids") == {}
    assert await ep_bad.create_network_firmware_upgrades_rollout("N2", "wireless") == {}
    assert await ep_bad.update_network_client_policy("N2", "aa", "Blocked") == {}


async def test_network_register_unregister_and_vlans() -> None:
    """Cover register_webhook cleanup/creation/alerts, unregister, and get_vlan_data."""
    client = _make_client()
    client.organization.get_organization_networks = AsyncMock(
        return_value=[{"id": "N1", "productTypes": ["appliance"]}, {"id": "N2", "productTypes": ["wireless"]}]
    )
    ep = NetworkEndpoints(client)

    # First network: 1 orphan to delete + create new + alert update succeeds
    # Second network: exact match + alert update fails gracefully
    client.run_async = AsyncMock(
        side_effect=[
            [{"id": "old", "name": "Home Assistant Webhook - e1", "url": "https://old"}],
            None,  # delete orphan
            {"id": "new_1"},  # create
            {
                "alerts": [
                    {
                        "type": "APs went down",
                        "alertDestinations": {"httpServerIds": []},
                    }
                ]
            },  # get alerts
            None,  # update alerts
            [{"id": "ex_2", "name": "Home Assistant Webhook - e1", "url": "https://u"}],
            RuntimeError("alert err"),  # get alerts fails
        ]
    )
    with patch("asyncio.sleep", new=AsyncMock()):
        ids = await ep.register_webhook("https://u", "sec", "e1", validator="val")
    assert ids == ["new_1", "ex_2"]

    # Unregister webhook
    client.run_async = AsyncMock(
        side_effect=[
            [{"id": "new_1", "name": "Home Assistant Webhook - e1"}],
            None,
            [],
        ]
    )
    await ep.unregister_webhook("e1")

    # VLAN data: non-appliance skipped
    assert await ep.get_vlan_data("N2") == []
    # VLAN list, dict-with-list, single-dict, non-list/dict, disabled error, generic error
    client.run_async = AsyncMock(return_value=[{"id": 1}])
    assert await ep.get_vlan_data("N1") == [{"id": 1}]
    client.run_async = AsyncMock(return_value={"vlans": [{"id": 2}]})
    assert await ep.get_vlan_data("N1") == [{"id": 2}]
    client.run_async = AsyncMock(return_value={"id": 3})
    assert await ep.get_vlan_data("N1") == [{"id": 3}]
    client.run_async = AsyncMock(return_value="scalar")
    assert await ep.get_vlan_data("N1") == [{"value": "scalar"}]
    client.run_async = AsyncMock(
        side_effect=MerakiVlansDisabledError("VLANs are not enabled")
    )
    assert await ep.get_vlan_data("N1") == []
    client.run_async = AsyncMock(side_effect=AttributeError("missing"))
    assert await ep.get_vlan_data("N1") == []

    # Missing SDK method
    client.dashboard.appliance = SimpleNamespace()
    assert await ep.get_vlan_data("N1") == []


async def test_organization_endpoints() -> None:
    """Cover all OrganizationEndpoints happy and type-mismatch paths."""
    ep_dict = OrganizationEndpoints(_make_client({"id": "org_1"}))
    assert await ep_dict.get_organization() == {"id": "org_1"}

    ep_list = OrganizationEndpoints(_make_client([{"id": "1"}]))
    assert await ep_list.get_organization_networks() == [{"id": "1"}]
    assert await ep_list.get_organization_firmware_upgrades() == [{"id": "1"}]
    assert await ep_list.get_organization_devices_statuses() == [{"id": "1"}]
    assert await ep_list.get_organization_devices_availabilities() == [{"id": "1"}]
    assert await ep_list.get_organization_devices() == [{"id": "1"}]
    assert await ep_list.get_organizations() == [{"id": "1"}]
    assert await ep_list.get_organization_wireless_ssids_statuses_by_device() == [
        {"id": "1"}
    ]
    assert await ep_list.get_organization_switch_ports_statuses() == [{"id": "1"}]

    no_dash = _make_client()
    no_dash.has_dashboard = False
    assert await OrganizationEndpoints(no_dash).get_organization_networks() == []

    ep_bad_dict = OrganizationEndpoints(_make_client(["not-dict"]))
    assert await ep_bad_dict.get_organization() == {}
    ep_bad_list = OrganizationEndpoints(_make_client({"not": "list"}))
    assert await ep_bad_list.get_organization_networks() == []
    assert await ep_bad_list.get_organization_firmware_upgrades() == []
    assert await ep_bad_list.get_organization_devices_statuses() == []
    assert await ep_bad_list.get_organization_devices_availabilities() == []
    assert await ep_bad_list.get_organization_devices() == []
    assert await ep_bad_list.get_organizations() == []
    assert await ep_bad_list.get_organization_wireless_ssids_statuses_by_device() == []
    assert (
        await OrganizationEndpoints(
            _make_client({})
        ).get_organization_switch_ports_statuses()
        == []
    )


async def test_appliance_endpoints_all_mixins() -> None:
    """Cover firewall, settings, traffic, uplink, and VPN appliance mixins."""
    hass_mock = MagicMock()
    ep_dict = ApplianceEndpoints(_make_client({"ok": True}), hass_mock)
    assert await ep_dict.get_l3_firewall_rules("N1") == {"ok": True}
    assert await ep_dict.update_l3_firewall_rules("N1", rules=[]) == {"ok": True}
    assert await ep_dict.get_network_appliance_l7_firewall_rules("N1") == {"ok": True}
    assert await ep_dict.update_network_appliance_l7_firewall_rules("N1", rules=[]) == {
        "ok": True
    }
    assert await ep_dict.get_network_appliance_content_filtering("N1") == {"ok": True}
    assert await ep_dict.get_network_appliance_content_filtering_categories("N1") == {
        "ok": True
    }
    assert await ep_dict.update_network_appliance_content_filtering("N1") == {"ok": True}
    assert await ep_dict.update_network_vlan("N1", "1") == {"ok": True}
    assert await ep_dict.reboot_device("S1") == {"ok": True}
    assert await ep_dict.update_network_appliance_port("N1", "1") == {"ok": True}
    assert await ep_dict.get_network_appliance_settings("N1") == {"ok": True}
    assert await ep_dict.get_traffic_shaping("N1") == {"ok": True}
    assert await ep_dict.update_traffic_shaping("N1") == {"ok": True}
    assert await ep_dict.get_device_appliance_uplinks_settings("S1") == {"ok": True}
    assert await ep_dict.get_vpn_status("N1") == {"ok": True}
    assert await ep_dict.update_vpn_status("N1", mode="hub") == {"ok": True}

    ep_list = ApplianceEndpoints(_make_client([{"id": 1}]), hass_mock)
    assert await ep_list.get_network_vlans("N1") == [{"id": 1}]
    assert await ep_list.get_appliance_ports("N1") == [{"id": 1}]
    assert await ep_list.get_network_appliance_traffic("N1") == [{"id": 1}]
    assert await ep_list.get_organization_appliance_uplink_statuses() == [{"id": 1}]
    assert await ep_list.get_network_appliance_uplinks_performance("N1") == [{"id": 1}]

    # UsageHistory fallback and missing SDK method
    c_hist = _make_client([{"sent": 1}])
    c_hist.dashboard.appliance = SimpleNamespace(
        getNetworkApplianceUplinksUsageHistory=MagicMock()
    )
    assert await ApplianceEndpoints(
        c_hist, hass_mock
    ).get_network_appliance_uplinks_performance("N1") == [{"sent": 1}]

    c_none = _make_client([])
    c_none.dashboard.appliance = SimpleNamespace()
    assert (
        await ApplianceEndpoints(
            c_none, hass_mock
        ).get_network_appliance_uplinks_performance("N1")
        == []
    )

    # Type-mismatch paths
    ep_bad_dict = ApplianceEndpoints(_make_client(["not-dict"]), hass_mock)
    ep_bad_list = ApplianceEndpoints(_make_client({"not": "list"}), hass_mock)
    assert await ep_bad_dict.get_l3_firewall_rules("N2") == {}
    assert await ep_bad_dict.update_l3_firewall_rules("N2") == {}
    assert await ep_bad_dict.get_network_appliance_l7_firewall_rules("N2") == {}
    assert await ep_bad_dict.update_network_appliance_l7_firewall_rules("N2") == {}
    assert await ep_bad_dict.get_network_appliance_content_filtering("N2") == {}
    assert (
        await ep_bad_dict.get_network_appliance_content_filtering_categories("N2") == {}
    )
    assert await ep_bad_dict.update_network_appliance_content_filtering("N2") == {}
    assert await ep_bad_list.get_network_vlans("N2") == []
    assert await ep_bad_dict.update_network_vlan("N2", "1") == {}
    assert await ep_bad_dict.reboot_device("S2") == {}
    assert await ep_bad_dict.update_network_appliance_port("N2", "1") == {}
    assert await ep_bad_list.get_appliance_ports("N2") == []
    assert await ep_bad_dict.get_network_appliance_settings("N2") == {}
    assert await ep_bad_list.get_network_appliance_traffic("N2") == []
    assert await ep_bad_dict.get_traffic_shaping("N2") == {}
    assert await ep_bad_dict.update_traffic_shaping("N2") == {}
    assert await ep_bad_dict.get_device_appliance_uplinks_settings("S2") == {}
    assert await ep_bad_list.get_network_appliance_uplinks_performance("N2") == []
    assert await ep_bad_list.get_organization_appliance_uplink_statuses() == []
    assert await ep_bad_dict.get_vpn_status("N2") == {}
    assert await ep_bad_dict.update_vpn_status("N2") == {}
