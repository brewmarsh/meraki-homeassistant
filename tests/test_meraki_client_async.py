"""Test the MerakiClient async implementation."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.meraki_ha.core.api.client import MerakiClient


@pytest.mark.asyncio
async def test_meraki_client_async_setup_and_close(hass: HomeAssistant) -> None:
    """Test AsyncDashboardAPI initialization without invalid kwargs and clean close."""
    api_key = "test-api-key"
    client = MerakiClient(hass, api_key)

    with patch("meraki.aio.AsyncDashboardAPI") as mock_async_api:
        mock_dashboard = mock_async_api.return_value
        mock_dashboard.__aenter__ = AsyncMock(return_value=mock_dashboard)
        mock_dashboard.__aexit__ = AsyncMock(return_value=None)

        await client.async_setup()

        mock_async_api.assert_called_once()
        _, kwargs = mock_async_api.call_args
        assert kwargs["api_key"] == api_key
        assert "aiohttp_session" not in kwargs
        assert kwargs["smart_flow_cache_mode"] == "off"
        assert client.dashboard is not None

        await client.async_close()
        mock_dashboard.__aexit__.assert_awaited_once_with(None, None, None)
        assert client.dashboard is None


@pytest.mark.asyncio
async def test_meraki_client_run_async_concurrent(hass: HomeAssistant) -> None:
    """Test concurrent run_async & run_with_semaphore calls do not deadlock or crash."""
    client = MerakiClient(hass, "test-api-key")
    client.dashboard = AsyncMock()

    async def inner_endpoint(idx: int) -> dict[str, int]:
        await asyncio.sleep(0)
        return {"idx": idx}

    async def outer_endpoint(idx: int) -> dict[str, int]:
        return await client.run_async(inner_endpoint, idx)

    results = await asyncio.wait_for(
        asyncio.gather(
            *(client.run_with_semaphore(outer_endpoint(i)) for i in range(10))
        ),
        timeout=5.0,
    )

    assert results == [{"idx": i} for i in range(10)]
    assert client.request_count == 10
