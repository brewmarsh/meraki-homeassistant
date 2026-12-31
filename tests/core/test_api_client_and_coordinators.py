"""Unit tests for MerakiClient, SsidFirewallCoordinator, and ClientFetcher."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import meraki
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.api.client import MerakiClient
from custom_components.meraki_ha.core.coordinator_helpers.client_fetcher import (
    ClientFetcher,
)
from custom_components.meraki_ha.core.coordinators.ssid_firewall_coordinator import (
    SsidFirewallCoordinator,
)
from custom_components.meraki_ha.core.errors import (
    ApiClientCommunicationError,
    MerakiAuthenticationError,
    MerakiInformationalError,
    MerakiTrafficAnalysisError,
    MerakiVlansDisabledError,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork


def _make_api_error(status: int, message: str) -> meraki.APIError:
    """Create a real meraki.APIError instance with the given status and message."""
    resp = MagicMock()
    resp.status_code = status
    resp.reason = message
    resp.text = message
    resp.json.return_value = {"errors": [message]}
    return meraki.APIError({"tags": ["test"], "operation": "op"}, resp)


async def test_meraki_client_lifecycle_and_errors(hass: HomeAssistant) -> None:
    """Cover MerakiClient setup, close, run_async, error translation, and delegations."""
    client = MerakiClient(hass, "api_key", "org_1")
    assert client.has_dashboard is False
    assert client.organization_id == "org_1"

    fake_dash = MagicMock()
    fake_dash.__aenter__ = AsyncMock(return_value=fake_dash)
    fake_dash.__aexit__ = AsyncMock(side_effect=OSError("disk"))

    with patch("meraki.aio.AsyncDashboardAPI", return_value=fake_dash):
        await client.async_setup()
        await client.async_setup()  # idempotent when already set up
        assert client.has_dashboard is True

    # Sync and async callables + priority pop
    assert await client.run_async(lambda x: x + 1, 2, priority="high") == 3

    async def _async_fn(networkId: str) -> str:
        return networkId

    assert await client.run_async(_async_fn, networkId="N_1") == "N_1"
    assert client._extract_network_id(("L_1",), {}) == "L_1"
    assert client._extract_network_id(("other",), {}) is None

    # SDK error translations
    for status, msg, exc_cls in [
        (401, "unauthorized", MerakiAuthenticationError),
        (403, "forbidden", MerakiAuthenticationError),
        (429, "rate limit", meraki.APIError),
        (400, "Traffic Analysis with Hostname Visibility disabled", MerakiTrafficAnalysisError),
        (400, "VLANs are not enabled", MerakiVlansDisabledError),
        (400, "invalid param", MerakiInformationalError),
        (500, "server error", ApiClientCommunicationError),
    ]:
        err = _make_api_error(status, msg)
        with pytest.raises(exc_cls):
            await client.run_async(MagicMock(side_effect=err))

    # 400 "not enabled" blacklists feature and returns empty default
    not_enabled_err = _make_api_error(400, "Feature is not enabled")
    fn = MagicMock(side_effect=not_enabled_err)
    fn.__name__ = "getNetworkTraffic"
    assert await client.run_async(fn, networkId="N_1") == []
    assert client.is_feature_disabled("getNetworkTraffic", "N_1") is True
    # Subsequent call skips execution via blacklist
    assert await client.run_async(fn, networkId="N_1") == []
    assert client._empty_default("getNetworkEvents") == {}

    # Generic JSON and non-JSON errors
    with pytest.raises(ApiClientCommunicationError, match="Invalid JSON"):
        await client.run_async(MagicMock(side_effect=ValueError("bad JSON")))
    with pytest.raises(ApiClientCommunicationError, match="unexpected error"):
        await client.run_async(MagicMock(side_effect=RuntimeError("boom")))

    # Semaphore & cache & facade delegation helpers
    assert await client.run_with_semaphore(AsyncMock(return_value=7)()) == 7
    assert await client.run_with_cache("k", AsyncMock(return_value=9)) == 9

    client.network.register_webhook = AsyncMock(return_value=["w1"])
    client.network.unregister_webhook = AsyncMock()
    client.appliance.reboot_device = AsyncMock(return_value={"ok": True})
    client.organization.get_organizations = AsyncMock(return_value=[{"id": "1"}])
    client.switch.get_device_switch_ports_statuses = AsyncMock(return_value=[])
    client.switch.cycle_device_switch_ports = AsyncMock(return_value={"ports": ["1"]})

    assert await client.register_webhook("https://u", "s", "e1") == ["w1"]
    await client.unregister_webhook("e1")
    assert await client.async_reboot_device("S1") == {"ok": True}
    assert await client.get_organizations() == [{"id": "1"}]
    assert await client.async_get_switch_port_statuses("SW1") == []
    assert await client.async_cycle_switch_ports("SW1", ["1"]) == {"ports": ["1"]}

    # Close handles OSError gracefully and is idempotent
    await client.async_close()
    await client.async_close()


async def test_ssid_firewall_coordinator(hass: HomeAssistant) -> None:
    """Cover SsidFirewallCoordinator update, block, unblock, and error paths."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={"api_key": "k", "organization_id": "o"}
    )
    api = MagicMock()
    api.network.get_network_clients = AsyncMock(return_value=[{"mac": "aa:bb"}])
    api.network.update_network_client_policy = AsyncMock(return_value={})

    coord = SsidFirewallCoordinator(hass, entry, api)
    coord.networks_by_id = {"N1": MagicMock()}
    coord.async_request_refresh = AsyncMock()  # type: ignore[method-assign]

    data = await coord._async_update_data()
    assert data == {"rules": [], "clients": [{"mac": "aa:bb"}]}

    await coord.async_block_client("aa:bb", "N1")
    assert coord.is_pending("client_blocker_aa:bb") is True
    await coord.async_unblock_client("aa:bb", "N1")

    api.network.get_network_clients.side_effect = RuntimeError("fail")
    with pytest.raises(UpdateFailed):
        await coord._async_update_data()

    api.network.update_network_client_policy.side_effect = RuntimeError("err")
    with pytest.raises(RuntimeError):
        await coord.async_block_client("aa:bb", "N1")
    with pytest.raises(RuntimeError):
        await coord.async_unblock_client("aa:bb", "N1")


async def test_client_fetcher_all_methods() -> None:
    """Cover ClientFetcher network/device client fetching and derivation."""
    client = MagicMock()
    async def _run_sem(coro: object) -> object:
        return await coro  # type: ignore[misc]

    async def _run_cache(key: str, fn: object, ttl: int = 60) -> object:
        return await fn()  # type: ignore[operator]

    client.run_with_semaphore = AsyncMock(side_effect=_run_sem)
    client.run_with_cache = AsyncMock(side_effect=_run_cache)
    client.network.get_network_clients = AsyncMock(
        side_effect=[[{"mac": "11", "recentDeviceSerial": "AP1"}], RuntimeError("err")]
    )
    client.devices.get_device_clients = AsyncMock(
        side_effect=[[{"mac": "22"}], RuntimeError("err")]
    )

    fetcher = ClientFetcher(client)
    nets = [
        MerakiNetwork(id="N1", name="HQ"),
        MerakiNetwork(id="N2", name="Branch"),
    ]
    net_clients = await fetcher.async_fetch_network_clients(nets)
    assert net_clients == [{"mac": "11", "recentDeviceSerial": "AP1", "networkId": "N1"}]

    devs = [
        MerakiDevice(serial="AP1", product_type="wireless"),
        MerakiDevice(serial="SW1", product_type="switch"),
        MerakiDevice(serial="MT1", product_type="sensor"),
    ]
    dev_clients = await fetcher.async_fetch_device_clients(devs)
    assert dev_clients == {"AP1": [{"mac": "22"}]}

    derived = fetcher.derive_device_clients(net_clients, devs)
    assert derived["AP1"] == net_clients
    assert derived["SW1"] == []
