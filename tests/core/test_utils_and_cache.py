"""Unit tests for network_utils, _mappers, api/formatters, cache, shared_cache, and factory."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import (
    CONF_ENABLED_NETWORKS,
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)
from custom_components.meraki_ha.const.device_types import DeviceType
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.api.cache import async_timed_cache
from custom_components.meraki_ha.core.api.factory import create_meraki_client
from custom_components.meraki_ha.core.api.shared_cache import MerakiApiCache
from custom_components.meraki_ha.core.errors import (
    MerakiConnectionError,
    MerakiInformationalError,
)
from custom_components.meraki_ha.core.models.network import MerakiVlan
from custom_components.meraki_ha.core.utils._mappers import (
    get_device_type_description,
    get_prefixes_for_device_type,
    get_supported_model_prefixes,
    map_meraki_model_to_device_type,
    validate_device_type,
    validate_model_string,
)
from custom_components.meraki_ha.core.utils.api.formatters import (
    get_safe_return_value,
    validate_response,
)
from custom_components.meraki_ha.core.utils.network_utils import (
    calculate_network_health,
    construct_rtsp_url,
    get_active_vlans,
    get_ssid_status,
    is_private_ip,
)


def test_network_utils_all_functions() -> None:
    """Cover calculate_network_health, get_active_vlans, get_ssid_status, is_private_ip, construct_rtsp_url."""
    assert calculate_network_health({}) == 100.0
    score = calculate_network_health(
        {
            "devices": [{"status": "online"}, {"status": "offline"}],
            "alerts": [
                {"severity": "critical"},
                {"severity": "warning"},
                {"severity": "info"},
            ],
            "clients": [{"status": "healthy"}, {"status": "unhealthy"}],
        }
    )
    assert 0.0 <= score <= 100.0

    vlan_obj = MerakiVlan(id=10, name="Corp", subnet="10.0.0.0/24", appliance_ip="10.0.0.1")
    active = get_active_vlans(
        {
            "vlans": [
                vlan_obj,
                {"id": 20, "name": "Guest", "enabled": True, "subnet": "10.0.20.0/24"},
                {"id": 30, "name": "Off", "enabled": False},
            ]
        }
    )
    assert len(active) == 2

    net_data = {"wireless": {"ssids": [{"number": 0, "enabled": True}, {"number": 1, "enabled": False}]}}
    assert get_ssid_status(net_data, 0) == "enabled"
    assert get_ssid_status(net_data, 1) == "disabled"
    assert get_ssid_status(net_data, 9) is None

    assert is_private_ip(None) is False
    assert is_private_ip("192.168.1.1") is True
    assert is_private_ip("http://10.0.0.1/path") is True
    assert is_private_ip("8.8.8.8") is False
    assert is_private_ip("not-an-ip") is False

    assert construct_rtsp_url("192.168.1.50") == "rtsp://192.168.1.50:9000/live"


def test_device_type_mappers() -> None:
    """Cover every function in core.utils._mappers."""
    assert map_meraki_model_to_device_type(None) == DeviceType.UNKNOWN
    assert map_meraki_model_to_device_type("") == DeviceType.UNKNOWN
    assert map_meraki_model_to_device_type("NETWORK") == DeviceType.NETWORK
    assert map_meraki_model_to_device_type("MR46") == DeviceType.WIRELESS
    assert map_meraki_model_to_device_type("ZZ999") == DeviceType.UNKNOWN

    assert validate_model_string("") is False
    assert validate_model_string("network") is True
    assert validate_model_string("MS120") is True

    assert validate_device_type(DeviceType.WIRELESS) is True
    assert validate_device_type("bogus") is False
    assert get_device_type_description(DeviceType.WIRELESS)
    assert get_device_type_description("bogus")
    assert "MR" in get_supported_model_prefixes()
    assert "MR" in get_prefixes_for_device_type(DeviceType.WIRELESS)


def test_api_formatters() -> None:
    """Cover get_safe_return_value and validate_response."""
    def fn_list() -> list[int]:
        return []

    def fn_dict() -> dict[str, int]:
        return {}

    def fn_none() -> None:
        return None

    def fn_bad_hint() -> NonExistentType:  # type: ignore[name-defined]  # noqa: F821
        raise NotImplementedError

    def fn_str_list() -> list[NonExistent]:  # type: ignore[name-defined]  # noqa: F821
        raise NotImplementedError

    def fn_str_dict() -> dict[str, NonExistent]:  # type: ignore[name-defined]  # noqa: F821
        raise NotImplementedError

    assert get_safe_return_value(fn_list) == []
    assert get_safe_return_value(fn_dict) == {}
    assert get_safe_return_value(fn_str_list) == []
    assert get_safe_return_value(fn_str_dict) == {}
    assert isinstance(
        get_safe_return_value(fn_none, error_msg="info"), MerakiInformationalError
    )
    assert get_safe_return_value(fn_bad_hint) == {}

    assert validate_response(None) == {}
    assert validate_response({}) == {}
    assert validate_response({"a": 1}) == {"a": 1}
    assert validate_response([1]) == [1]
    assert validate_response("ok") == {"value": "ok"}
    with pytest.raises(MerakiConnectionError):
        validate_response(object())


async def test_shared_cache_and_decorator_and_factory(hass: HomeAssistant) -> None:
    """Cover MerakiApiCache eviction/thundering-herd, async_timed_cache, and create_meraki_client."""
    cache = MerakiApiCache(ttl=60, max_entries=2)
    calls = 0

    async def slow_fetch() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return "val"

    # Concurrent callers -> single fetch (thundering herd prevention)
    r1, r2 = await asyncio.gather(
        cache.async_get_or_fetch("k1", slow_fetch),
        cache.async_get_or_fetch("k1", slow_fetch),
    )
    assert r1 == "val" and r2 == "val" and calls == 1
    assert await cache.async_get_or_fetch("k1", slow_fetch) == "val"

    # TTL expiration and max_entries eviction
    assert await cache.async_get_or_fetch("exp", AsyncMock(return_value="e"), ttl=0) == "e"
    assert await cache.async_get_or_fetch("k2", AsyncMock(return_value="v2")) == "v2"
    assert await cache.async_get_or_fetch("k3", AsyncMock(return_value="v3")) == "v3"
    cache.clear()

    # Decorator using both run_with_cache and fallback cache
    class _Svc:
        def __init__(self, client: Any = None) -> None:
            self._api_client = client
            self.count = 0

        @async_timed_cache(timeout=60)
        async def fetch(self, a: str, b: int = 1) -> str:
            self.count += 1
            return f"{a}-{b}"

    svc_fallback = _Svc(None)
    assert await svc_fallback.fetch("x", b=2) == "x-2"
    assert await svc_fallback.fetch("x", b=2) == "x-2"
    assert svc_fallback.count == 1

    mock_client = MagicMock()

    async def _run_cache(key: str, fn: Any, ttl: int = 60) -> Any:
        return await fn()

    mock_client.run_with_cache = AsyncMock(side_effect=_run_cache)
    svc_shared = _Svc(mock_client)
    assert await svc_shared.fetch("y") == "y-1"
    mock_client.run_with_cache.assert_awaited_once()

    # Factory
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_MERAKI_API_KEY: "k",
            CONF_MERAKI_ORG_ID: "o",
            CONF_ENABLED_NETWORKS: ["N1"],
        },
        options={CONF_ENABLED_NETWORKS: ["N2"]},
    )
    client = create_meraki_client(hass, entry)
    assert client.organization_id == "o"
