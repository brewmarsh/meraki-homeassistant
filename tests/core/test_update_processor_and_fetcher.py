"""Unit tests for UpdateProcessor and DataFetchManager."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import CONF_IGNORED_NETWORKS
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.coordinator_helpers.config_helper import (
    get_coordinator_config,
)
from custom_components.meraki_ha.core.coordinator_helpers.data_fetcher import (
    DataFetchManager,
)
from custom_components.meraki_ha.core.coordinator_helpers.update_processor import (
    UpdateProcessor,
    _get_network_id,
    _get_primary_entity_id,
    cleanup_whitespace,
    filter_ignored_networks,
    update_device_registry_info,
)
from custom_components.meraki_ha.core.managers import PollingManager
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork


async def test_update_processor_helpers_and_full_pipeline(hass: HomeAssistant) -> None:
    """Cover UpdateProcessor helper functions, async_process, synthesis, and failure handling."""
    cleanup_whitespace({})
    ws = {"a": "  hi  ", "b": 1}
    cleanup_whitespace(ws)
    assert ws["a"] == "hi"

    assert _get_network_id(SimpleNamespace(id="N1")) == "N1"
    assert _get_network_id({"id": "N2"}) == "N2"
    assert _get_network_id(123) is None

    fdata = {"networks": [{"id": "N1"}, {"id": "N2"}]}
    filter_ignored_networks(fdata, ["N2"])
    assert len(fdata["networks"]) == 1
    filter_ignored_networks({}, ["N1"])

    assert _get_primary_entity_id([]) is None
    e_sensor = SimpleNamespace(domain="sensor", entity_id="sensor.a")
    e_switch = SimpleNamespace(domain="switch", entity_id="switch.a")
    e_cam = SimpleNamespace(domain="camera", entity_id="camera.a")
    assert _get_primary_entity_id([e_sensor, e_switch]) == "switch.a"  # type: ignore[list-item]
    assert _get_primary_entity_id([e_sensor, e_switch, e_cam]) == "camera.a"  # type: ignore[list-item]

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "k", "organization_id": "o"},
        options={CONF_IGNORED_NETWORKS: ["N_IGN"]},
    )
    entry.add_to_hass(hass)

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    ha_dev = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "MX1")},
        name="MX1",
    )
    ent_reg.async_get_or_create("switch", DOMAIN, "mx1_sw", config_entry=entry, device_id=ha_dev.id)

    update_device_registry_info(hass, [])
    d_no_serial = MerakiDevice(serial="")
    d_unknown = MerakiDevice(serial="NO_HA_DEV")
    update_device_registry_info(hass, [d_no_serial, d_unknown])

    pm = PollingManager(default_interval=60)
    proc = UpdateProcessor(hass, entry, pm, get_coordinator_config(entry))

    async def _coro_devs() -> list[dict[str, object]]:
        return [
            {
                "serial": "MX1",
                "name": "MX",
                "model": "MX68",
                "networkId": "N1",
                "appliancePorts": [{"number": 1, "enabled": True}],
                "portsStatuses": [{"portId": "1"}],
            }
        ]

    async def _coro_ssids() -> list[dict[str, object]]:
        return [{"networkId": "N1", "number": 0, "name": "Corp"}]

    raw = {
        "networks": [
            {"id": "N1", "name": "HQ", "productTypes": ["appliance"]},
            {"id": "N_IGN", "name": "Skip", "productTypes": ["wireless"]},
        ],
        "devices": _coro_devs(),
        "ssids": _coro_ssids(),
        "clients": [
            "bad",
            {"status": "Offline"},  # missing mac
            {"mac": "02:11:22:33:44:55", "status": "Offline"},  # randomized
            {"mac": "00:11:22:33:44:55", "status": "Offline"},
        ],
    }
    prev = {
        "org_name": " Acme ",
        "clients": [
            {
                "mac": "00:11:22:33:44:55",
                "status": "Online",
                "last_webhook_update": time.time(),
            }
        ],
    }

    devs_map, nets_map, ssids_map, changed = await proc.process_success(raw, prev)
    assert "MX1" in devs_map and devs_map["MX1"].entity_id is not None
    assert "N1" in nets_map and "N_IGN" not in nets_map
    assert ("N1", 0) in ssids_map
    assert changed is False
    assert raw["clients"][0]["status"] == "Online"

    # Non-list clients guard
    proc._synthesize_client_state({"clients": "not-a-list"}, None)

    # Failure handling
    stale = {"devices": []}
    assert proc.process_failure(RuntimeError("boom"), stale) == (stale, False)
    with pytest.raises(UpdateFailed, match="API Timeout"):
        proc.process_failure(TimeoutError(), {})
    with pytest.raises(UpdateFailed, match="API Timeout"):
        proc.process_failure(UpdateFailed("API Timeout"), {})
    with pytest.raises(UpdateFailed, match="Error communicating"):
        proc.process_failure(RuntimeError("fail"), {})


async def test_data_fetch_manager_full() -> None:
    """Cover DataFetchManager initialize, fast/slow polls, filtering, and error handling."""
    client = MagicMock()
    client.has_dashboard = False
    client.async_setup = AsyncMock()
    client.enabled_networks = ["N1"]
    async def _run_sem(coro: object) -> object:
        return await coro  # type: ignore[misc]

    async def _run_cache(key: str, fn: object, ttl: int = 30) -> object:
        return await fn()  # type: ignore[operator]

    client.run_with_semaphore = AsyncMock(side_effect=_run_sem)
    client.run_with_cache = AsyncMock(side_effect=_run_cache)

    client.organization.get_organization = AsyncMock(return_value={"id": "O1", "name": "Acme"})
    client.organization.get_organization_networks = AsyncMock(
        return_value=[
            {"id": "N1", "name": "HQ", "productTypes": ["wireless", "appliance"]},
            {"id": "N2", "name": "FilteredOut", "productTypes": ["wireless"]},
        ]
    )
    client.organization.get_organization_devices = AsyncMock(
        return_value=[
            {"serial": "AP1", "model": "MR46", "networkId": "N1", "productType": "wireless"},
            {"serial": "AP2", "model": "MR46", "networkId": "N2", "productType": "wireless"},
        ]
    )
    client.organization.get_organization_devices_statuses = AsyncMock(
        return_value=[{"serial": "AP1", "status": "online"}]
    )
    client.organization.get_organization_switch_ports_statuses = AsyncMock(
        return_value=[{"serial": "SW1", "ports": [{"portId": "1"}]}]
    )
    client.appliance.get_organization_appliance_uplink_statuses = AsyncMock(return_value=[])
    client.sensor.get_organization_sensor_readings_latest = AsyncMock(return_value=[])
    client.organization.get_organization_firmware_upgrades = AsyncMock(
        return_value=[
            {"networkId": "N1", "productType": "wireless", "status": "available"},
            {"networkId": "", "productType": "wireless"},
        ]
    )
    client.network.get_group_policies = AsyncMock(return_value=[{"groupPolicyId": "1"}])
    client.wireless.get_network_wireless_rf_profiles = AsyncMock(return_value=[{"id": "rf1"}])
    client.sensor.get_device_sensor_relationships = AsyncMock(return_value=[])
    client.network.get_network_clients = AsyncMock(return_value=[{"mac": "aa:bb", "recentDeviceSerial": "AP1"}])

    mgr = DataFetchManager(client)
    assert mgr._get_device_capabilities(None)
    assert mgr._get_device_capabilities("MX68")
    assert mgr._get_device_capabilities("UNKNOWN_MODEL")

    # Static initialization
    await mgr.async_initialize(
        {"MT1": MerakiDevice(serial="MT1", product_type="sensor")},
        {"N1": MerakiNetwork(id="N1", product_types=["wireless"])},
    )
    assert "rf_profiles_N1" in mgr.static_data
    assert "sensor_relationships_MT1" in mgr.static_data

    # Fast poll
    fast = await mgr.get_device_data()
    assert len(fast["networks"]) == 1
    assert len(fast["devices"]) == 1

    # Slow poll / get_all_data including sensor parse error branch
    with (
        patch.object(mgr, "_build_strategy_tasks", new=AsyncMock()),
        patch(
            "custom_components.meraki_ha.core.coordinator_helpers.data_fetcher.parse_sensor_data",
            side_effect=RuntimeError("parse fail"),
        ),
    ):
        slow = await mgr.get_all_data(current_data=fast)
        assert slow["devices"][0].firmware_upgrades is not None

    # Client fetch empty-networks and exception paths
    empty_data: dict[str, object] = {"networks": [], "devices": []}
    await mgr._fetch_client_data(empty_data)
    assert empty_data["clients"] == []

    mgr.client_fetcher.async_fetch_network_clients = AsyncMock(side_effect=RuntimeError("net err"))  # type: ignore[method-assign]
    err_data: dict[str, object] = {
        "networks": [MerakiNetwork(id="N1")],
        "devices": [],
    }
    await mgr._fetch_client_data(err_data)
    assert err_data["clients"] == []

    # Non-list return from client fetcher
    mgr.client_fetcher.async_fetch_network_clients = AsyncMock(return_value="bad")  # type: ignore[method-assign]
    await mgr._fetch_client_data(err_data)
    assert err_data["clients"] == []
