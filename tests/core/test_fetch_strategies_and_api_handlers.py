"""Unit tests for fetch strategies and API error decorator/handlers."""

from __future__ import annotations

from json import JSONDecodeError
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import meraki
import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.meraki_ha.core.errors import (
    MerakiAuthenticationError,
    MerakiConnectionError,
    MerakiDeviceError,
    MerakiInformationalError,
    MerakiNetworkError,
    MerakiTrafficAnalysisError,
    MerakiVlanError,
    MerakiVlansDisabledError,
)
from custom_components.meraki_ha.core.fetch_strategies.appliance_device import (
    ApplianceDeviceHelper,
)
from custom_components.meraki_ha.core.fetch_strategies.appliance_traffic import (
    ApplianceTrafficHelper,
)
from custom_components.meraki_ha.core.fetch_strategies.appliance_uplinks import (
    ApplianceUplinkHelper,
)
from custom_components.meraki_ha.core.fetch_strategies.sensor import SensorFetchStrategy
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.utils.api.decorator import handle_meraki_errors


def _api_err(status: int, msg: str, headers: dict[str, str] | None = None) -> meraki.APIError:
    resp = MagicMock(status_code=status, reason=msg, text=msg, headers=headers or {})
    resp.json.return_value = {"errors": [msg]}
    return meraki.APIError({"tags": ["t"], "operation": "op"}, resp)


async def test_appliance_uplink_traffic_device_and_sensor_strategies() -> None:
    """Cover ApplianceUplinkHelper, ApplianceTrafficHelper, ApplianceDeviceHelper, SensorFetchStrategy."""
    client = MagicMock()
    client.dashboard.appliance = SimpleNamespace(
        getNetworkApplianceUplinksUsageHistory=MagicMock(),
        getNetworkApplianceUplinksLossAndLatency=MagicMock(),
    )
    client.run_async = AsyncMock(
        side_effect=[
            [{"byInterface": [{"interface": "wan1", "sent": 10}]}],
            RuntimeError("fail loss"),
        ]
    )

    uplink_helper = ApplianceUplinkHelper(client)
    res = await uplink_helper.get_uplink_performance("N1")
    assert len(res) == 1

    dev = MerakiDevice(
        serial="MX1",
        network_id="N1",
        appliance_uplink_statuses=[{"interface": "wan1", "status": "active"}],
    )
    prev = MerakiDevice(serial="MX1", uplinks=[{"interface": "wan1"}])
    uplink_helper.process_uplink_performance(dev, {}, prev)
    assert dev.uplinks == prev.uplinks

    uplink_helper.process_uplink_performance(
        dev,
        {
            "uplink_performance_N1": [
                "not-dict",
                {"byInterface": [{"interface": "wan1", "sent": 5}]},
                {"serial": "MX1", "uplinks": [{"interface": "wan2", "loss": 1, "latency": 20}]},
                {"interface": "wan1", "loss": 0.5, "latency": 12},
                {"no_iface": True},
            ]
        },
        None,
    )
    assert len(dev.uplinks) == 2

    # ApplianceTrafficHelper
    disabled: set[str] = set()
    traffic_helper = ApplianceTrafficHelper(disabled)
    traffic: dict[str, object] = {}
    vlans: dict[str, object] = {}

    traffic_helper.process_network_traffic(
        "N1", {"traffic_N1": MerakiTrafficAnalysisError("off")}, {}, traffic
    )
    traffic_helper.process_network_traffic(
        "N2", {"traffic_N2": MerakiInformationalError("traffic analysis disabled")}, {}, traffic
    )
    traffic_helper.process_network_traffic("N3", {"traffic_N3": {"ok": 1}}, {}, traffic)
    traffic_helper.process_network_traffic("N4", {}, {"traffic_N4": {"prev": 1}}, traffic)
    assert "traffic_N1" in disabled and "traffic_N2" in disabled
    assert traffic["N3"] == {"ok": 1} and traffic["N4"] == {"prev": 1}

    traffic_helper.process_network_vlans("N1", {"vlans_N1": MerakiVlanError("err")}, {}, vlans)
    traffic_helper.process_network_vlans(
        "N2", {"vlans_N2": MerakiVlansDisabledError("off")}, {}, vlans
    )
    traffic_helper.process_network_vlans(
        "N3", {"vlans_N3": MerakiInformationalError("VLANs are not enabled")}, {}, vlans
    )
    traffic_helper.process_network_vlans("N4", {"vlans_N4": [{"id": 1}]}, {}, vlans)
    traffic_helper.process_network_vlans("N5", {}, {"vlans_N5": [{"id": 2}]}, vlans)
    assert vlans["N4"] == [{"id": 1}] and vlans["N5"] == [{"id": 2}]

    # ApplianceDeviceHelper
    client.appliance.get_appliance_ports = AsyncMock(
        side_effect=[
            [{"number": 1}],
            _api_err(400, "VLANs are not enabled"),
            _api_err(500, "boom"),
        ]
    )
    dev_helper = ApplianceDeviceHelper(client)
    assert await dev_helper.get_appliance_ports("N1") == [{"number": 1}]
    assert await dev_helper.get_appliance_ports("N1") == []
    with pytest.raises(meraki.APIError):
        await dev_helper.get_appliance_ports("N1")

    mx = MerakiDevice(serial="MX1", network_id="N1")
    mx_prev = MerakiDevice(
        serial="MX1",
        appliance_ports=[],
        dynamic_dns={"enabled": True},
        management_interface={"wan1": {}},
    )
    dev_helper.process_appliance_ports(mx, {"appliance_ports_N1": [{"number": 1}]}, None)
    dev_helper.process_appliance_ports(mx, {}, mx_prev)
    dev_helper.process_dynamic_dns(mx, {"appliance_settings_MX1": {"dynamicDns": {"url": "a"}}}, None)
    dev_helper.process_dynamic_dns(mx, {}, mx_prev)
    dev_helper.process_management_interface(mx, {"management_interface_MX1": {"wan1": {}}}, None)
    dev_helper.process_management_interface(mx, {}, mx_prev)

    # SensorFetchStrategy
    client.run_with_semaphore = MagicMock(side_effect=lambda coro: coro)
    client.sensor.get_device_sensor_relationships = AsyncMock(return_value=[{"id": 1}])
    s_strat = SensorFetchStrategy(client, set(), static_data={})
    tasks: dict[str, object] = {}
    mt = MerakiDevice(serial="MT1")
    s_strat.build_device_tasks(mt, tasks, ["temperature"])
    assert "sensor_relationships_MT1" in tasks
    tasks["sensor_relationships_MT1"].close()  # type: ignore[attr-defined]
    s_strat.process_device_details(mt, {"sensor_relationships_MT1": [{"a": 1}]}, None)
    assert mt.sensor_relationships == [{"a": 1}]
    s_strat.process_device_details(mt, {}, MerakiDevice(serial="MT1", sensor_relationships=[{"b": 2}]))
    assert mt.sensor_relationships == [{"b": 2}]


async def test_handle_meraki_errors_decorator_and_handlers() -> None:
    """Cover decorator and all error handlers (invalid JSON, disabled feature, rate limit, auth/device/net/conn)."""

    class _Endpoint:
        def __init__(self) -> None:
            self._api_client = MagicMock()
            self.calls = 0

        @handle_meraki_errors
        async def fetch_list(self, network_id: str, exc: Exception | None = None) -> list[dict[str, object]]:
            self.calls += 1
            if exc is not None:
                raise exc
            return [{"ok": True}]

    ep = _Endpoint()
    assert await ep.fetch_list("N_1") == [{"ok": True}]

    # JSONDecodeError / MerakiConnectionError -> safe return []
    assert await ep.fetch_list("N_1", JSONDecodeError("e", "", 0)) == []
    assert await ep.fetch_list("N_1", MerakiConnectionError("empty")) == []

    # Disabled feature -> marks disabled on client and returns safe []
    assert (
        await ep.fetch_list("N_1", _api_err(400, "Traffic Analysis with Hostname Visibility"))
        == []
    )
    ep._api_client.mark_feature_disabled.assert_called_with("fetch_list", "N_1")

    # MerakiAuthenticationError passes through
    with pytest.raises(MerakiAuthenticationError):
        await ep.fetch_list("N_1", MerakiAuthenticationError("auth"))

    # MerakiInformationalError & APIError 400 informational
    with pytest.raises(MerakiInformationalError):
        await ep.fetch_list("N_1", MerakiInformationalError("info"))
    with pytest.raises(MerakiInformationalError):
        await ep.fetch_list("N_1", _api_err(400, "historical viewing is not supported"))

    # 401/403 -> auth, 404 device -> device, 404 network -> network, 500 -> conn
    with pytest.raises(MerakiAuthenticationError):
        await ep.fetch_list("N_1", _api_err(401, "unauthorized"))
    with pytest.raises(MerakiDeviceError):
        await ep.fetch_list("N_1", _api_err(404, "device not found"))
    with pytest.raises(MerakiNetworkError):
        await ep.fetch_list("N_1", _api_err(404, "network not found"))
    with pytest.raises(MerakiConnectionError):
        await ep.fetch_list("N_1", _api_err(500, "server error"))

    # Rate limit 429 retries with Retry-After (valid & invalid) then raises UpdateFailed
    with patch("asyncio.sleep", new=AsyncMock()):
        with pytest.raises(UpdateFailed):
            await ep.fetch_list("N_1", _api_err(429, "too many", headers={"Retry-After": "0.1"}))
        with pytest.raises(UpdateFailed):
            await ep.fetch_list("N_1", _api_err(429, "too many", headers={"Retry-After": "bad"}))

    # aiohttp.ClientError, UpdateFailed passthrough, generic RuntimeError
    with pytest.raises(MerakiConnectionError):
        await ep.fetch_list("N_1", aiohttp.ClientError("net"))
    with pytest.raises(UpdateFailed):
        await ep.fetch_list("N_1", UpdateFailed("uf"))
    with pytest.raises(MerakiConnectionError):
        await ep.fetch_list("N_1", RuntimeError("unexpected"))
