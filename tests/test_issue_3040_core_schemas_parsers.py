"""Regression tests for Issue #3040: schemas, MT parsers, cache, and dead code."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.meraki_ha.core.api.cache import async_timed_cache
from custom_components.meraki_ha.core.api.endpoints.sensor import SensorEndpoints
from custom_components.meraki_ha.core.api.shared_cache import MerakiApiCache
from custom_components.meraki_ha.core.coordinator_helpers.data_fetcher import (
    DataFetchManager,
)
from custom_components.meraki_ha.core.errors import MerakiInformationalError
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import (
    MerakiFirewallRule,
    MerakiNetwork,
    MerakiTrafficShaping,
)
from custom_components.meraki_ha.core.parsers.sensors import parse_sensor_data
from custom_components.meraki_ha.core.repositories.camera_repository import (
    CameraRepository,
)
from custom_components.meraki_ha.core.repository import MerakiRepository
from custom_components.meraki_ha.descriptions import MT_TEMPERATURE_DESCRIPTION
from custom_components.meraki_ha.discovery.providers.camera import CameraStreamProvider
from custom_components.meraki_ha.sensor.device.meraki_firmware_status import (
    MerakiFirmwareStatusSensor,
)
from custom_components.meraki_ha.sensor.device.meraki_mt_base import MerakiMtSensor
from custom_components.meraki_ha.sensor.network.traffic_shaping import (
    TrafficShapingSensor,
)
from custom_components.meraki_ha.switch.camera_controls import AnalyticsSwitch
from custom_components.meraki_ha.switch.firewall_rule import MerakiFirewallRuleSwitch


async def test_firewall_rule_serializes_to_camel_case() -> None:
    """MerakiFirewallRuleSwitch must send camelCase Meraki API keys."""
    rule = MerakiFirewallRule(
        comment="Allow HTTPS",
        policy="deny",
        protocol="tcp",
        src_port="Any",
        src_cidr="Any",
        dest_port="443",
        dest_cidr="10.0.0.0/8",
        syslog_enabled=True,
    )
    network = MerakiNetwork(id="N_1", name="HQ")
    coordinator = MagicMock()
    coordinator.data = {"l3_firewall_rules": {"N_1": [rule]}}
    coordinator.get_network.return_value = network
    coordinator.is_pending.return_value = False
    coordinator.api.appliance.update_l3_firewall_rules = AsyncMock()

    switch = MerakiFirewallRuleSwitch(coordinator, MagicMock(), "N_1", rule, 0)
    switch.async_write_ha_state = MagicMock()
    await switch.async_turn_on()

    call_kwargs = coordinator.api.appliance.update_l3_firewall_rules.call_args.kwargs
    sent_rule = call_kwargs["rules"][0]
    assert sent_rule["policy"] == "allow"
    assert sent_rule["destPort"] == "443"
    assert sent_rule["destCidr"] == "10.0.0.0/8"
    assert sent_rule["srcPort"] == "Any"
    assert sent_rule["srcCidr"] == "Any"
    assert sent_rule["syslogEnabled"] is True
    assert "dest_port" not in sent_rule


def test_traffic_shaping_sensor_handles_dataclass() -> None:
    """TrafficShapingSensor must work with MerakiTrafficShaping dataclass."""
    network = MerakiNetwork(id="N_1", name="HQ")
    coordinator = MagicMock()
    coordinator.data = {
        "networks": [network],
        "traffic_shaping": {"N_1": MerakiTrafficShaping(enabled=True)},
    }
    sensor = TrafficShapingSensor(coordinator, MagicMock(), "N_1")
    sensor.async_write_ha_state = MagicMock()
    sensor._handle_coordinator_update()
    assert sensor.native_value == "Enabled"


async def test_camera_repository_allows_mv22_and_blocks_mv2() -> None:
    """MV22/MV23 cameras must not be blocked by the MV2 check."""
    api = MagicMock()
    api.devices.get_device = AsyncMock(return_value={"model": "MV22X"})
    api.camera.get_device_camera_video_link = AsyncMock(
        return_value={"url": "rtsp://10.0.0.5:9000/live"}
    )
    repo = CameraRepository(api, "org_1")
    assert await repo.async_get_rtsp_stream_url("Q2MV-22") == "rtsp://10.0.0.5:9000/live"

    api.devices.get_device = AsyncMock(return_value={"model": "MV2"})
    assert await repo.async_get_rtsp_stream_url("Q2MV-2") is None


async def test_repository_update_vpn_status_uses_kwargs() -> None:
    """MerakiRepository.async_update_vpn_status must pass keyword arguments."""
    api = MagicMock()
    api.appliance.update_vpn_status = AsyncMock(return_value={"mode": "hub"})
    repo = MerakiRepository(api)
    res = await repo.async_update_vpn_status("N_1", "hub")
    assert res == {"mode": "hub"}
    api.appliance.update_vpn_status.assert_awaited_once_with(
        network_id="N_1", mode="hub"
    )


async def test_camera_stream_provider_no_status_message_and_no_duplicate_switch() -> (
    None
):
    """CameraStreamProvider must not call add_status_message or emit AnalyticsSwitch."""
    coordinator = MagicMock(spec=["api", "data", "config_entry"])
    camera_service = MagicMock()
    camera_service.async_set_rtsp_stream_enabled = AsyncMock(
        side_effect=MerakiInformationalError("Not supported")
    )
    device = MerakiDevice(serial="Q2MV-1", name="Cam", model="MV12")
    entry = MagicMock()
    entry.options = {"rtsp_stream_enabled": True, "enable_camera_entities": True}

    entities = await CameraStreamProvider.get_entities(
        coordinator, device, entry, camera_service=camera_service
    )
    assert not any(isinstance(e, AnalyticsSwitch) for e in entities)
    assert len(entities) == 4


def test_firmware_status_sensor_handles_none_nested_fields() -> None:
    """Firmware sensor must not crash when nested upgrade fields are None."""
    device = MerakiDevice(
        serial="Q2MX-1",
        name="MX",
        model="MX68",
        firmware="18.1",
        firmware_upgrades={"available": True, "latestVersion": None, "nextUpgrade": None},
    )
    coordinator = MagicMock()
    coordinator.get_device.return_value = device
    coordinator.data = {"devices": [device]}
    sensor = MerakiFirmwareStatusSensor(coordinator, device, MagicMock())
    assert sensor.native_value == "update_available"
    assert sensor.extra_state_attributes["current_firmware_version"] == "18.1"


def test_parse_sensor_data_handles_all_mt_metrics_and_mt40_energy() -> None:
    """parse_sensor_data must populate temperature, humidity, co2, tvoc, battery, power, energy."""
    mt15 = MerakiDevice(serial="MT15-1", name="MT15", model="MT15")
    mt40 = MerakiDevice(serial="MT40-1", name="MT40", model="MT40")
    readings = [
        {
            "serial": "MT15-1",
            "readings": [
                {"metric": "temperature", "temperature": {"celsius": 23.4}},
                {"metric": "humidity", "humidity": {"relativePercentage": 51.0}},
                {"metric": "co2", "co2": {"concentration": 480}},
                {"metric": "tvoc", "tvoc": {"concentration": 110}},
                {"metric": "battery", "battery": {"percentage": 92}},
            ],
        },
        {
            "serial": "MT40-1",
            "readings": [
                {"metric": "realPower", "realPower": {"draw": 45.2}},
                {"metric": "apparentPower", "apparentPower": {"draw": 48.0}},
                {"metric": "energy", "energy": {"kWh": 12.34}},
            ],
        },
    ]
    parse_sensor_data([mt15, mt40], readings, [])

    assert mt15.temperature == 23.4
    assert mt15.humidity == 51.0
    assert mt15.co2 == 480
    assert mt15.tvoc == 110
    assert mt15.battery == 92
    assert mt40.real_power == 45.2
    assert mt40.apparent_power == 48.0
    assert mt40.energy == 12.34


async def test_sensor_endpoints_uses_shared_cache_and_handles_404() -> None:
    """SensorEndpoints must use _api_client shared cache and return [] on 404 (#3021)."""

    class _Fake404(Exception):
        status = 404

    async def _run_with_cache(_k: str, fn: object, ttl: int = 60) -> object:
        assert callable(fn)
        return await fn()

    api_client = MagicMock()
    api_client.organization_id = "org_1"
    api_client.run_with_cache = AsyncMock(side_effect=_run_with_cache)
    api_client.run_async = AsyncMock(side_effect=_Fake404("Not Found"))

    endpoints = SensorEndpoints(api_client)
    result = await endpoints.get_organization_sensor_readings_latest()
    assert result == []
    api_client.run_with_cache.assert_awaited_once()
    cache_key = api_client.run_with_cache.call_args.args[0]
    assert cache_key.startswith("SensorEndpoints.get_organization_sensor_readings_latest")


async def test_mt_sensor_restore_does_not_overwrite_fresh_data() -> None:
    """MerakiMtSensor.async_added_to_hass must not overwrite fresh coordinator values."""
    device = MerakiDevice(serial="MT10-1", name="MT10", model="MT10", temperature=24.5)
    coordinator = MagicMock()
    coordinator.data = {
        "devices": [device],
        "sensor_readings": {
            "MT10-1": [{"metric": "temperature", "temperature": {"celsius": 24.5}}]
        },
    }
    coordinator.get_device.return_value = device
    sensor = MerakiMtSensor(coordinator, device, MT_TEMPERATURE_DESCRIPTION)
    assert sensor.native_value == 24.5

    stale = MagicMock()
    stale.native_value = 18.0
    sensor.async_get_last_sensor_data = AsyncMock(return_value=stale)
    sensor.async_on_remove = MagicMock()
    await sensor.async_added_to_hass()
    assert sensor.native_value == 24.5


async def test_shared_cache_eviction_and_class_qualified_keys() -> None:
    """MerakiApiCache evicts expired/excess entries and async_timed_cache qualifies keys."""
    cache = MerakiApiCache(ttl=1, max_entries=2)
    assert await cache.async_get_or_fetch("k1", AsyncMock(return_value=1)) == 1
    assert await cache.async_get_or_fetch("k2", AsyncMock(return_value=2)) == 2
    assert await cache.async_get_or_fetch("k3", AsyncMock(return_value=3)) == 3
    assert len(cache._cache) <= 2

    class _EndpointA:
        @async_timed_cache(timeout=60)
        async def fetch(self) -> str:
            return "A"

    class _EndpointB:
        @async_timed_cache(timeout=60)
        async def fetch(self) -> str:
            return "B"

    a, b = _EndpointA(), _EndpointB()
    assert await a.fetch() == "A"
    assert await b.fetch() == "B"


async def test_data_fetcher_client_error_returns_list_and_camera_poll_increments() -> (
    None
):
    """_fetch_client_data sets clients=[] on error and camera poll counter increments."""
    client = MagicMock()
    client.run_with_semaphore = MagicMock(side_effect=lambda coro: coro)
    client.camera.get_camera_video_settings = AsyncMock(return_value={})
    client.camera.get_camera_sense_settings = AsyncMock(return_value={})
    client.camera.get_device_camera_analytics_recent = AsyncMock(return_value=[])

    fetcher = DataFetchManager(client, enable_camera_sense=True)
    fetcher.client_fetcher.async_fetch_network_clients = AsyncMock(
        side_effect=TimeoutError()
    )
    data = {
        "networks": [MerakiNetwork(id="N_1", name="HQ")],
        "devices": [
            MerakiDevice(
                serial="Q2MV-1", name="Cam", model="MV12", product_type="camera"
            )
        ],
    }

    await fetcher._fetch_client_data(data)
    assert data["clients"] == []
    assert data["clients_by_serial"] == {}

    # Camera sense must poll on the very first _build_strategy_tasks call
    await fetcher._build_strategy_tasks(data)
    assert fetcher.camera_strategy._poll_count == 1
    assert fetcher.camera_strategy.should_fetch_sense is True
    client.camera.get_camera_sense_settings.assert_called_once_with("Q2MV-1")
