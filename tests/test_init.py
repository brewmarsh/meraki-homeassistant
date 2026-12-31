"""Real Home Assistant integration lifecycle tests for Meraki HA."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha import async_reload_entry, async_unload_entry
from custom_components.meraki_ha.const.config import (
    CONF_ENABLED_NETWORKS,
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.platform import PLATFORMS
from custom_components.meraki_ha.core.errors import (
    MerakiAuthenticationError,
    MerakiConnectionError,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork
from custom_components.meraki_ha.types import MerakiRuntimeData


def _make_entry(entry_id: str = "lifecycle_entry") -> MockConfigEntry:
    """Create a standard Meraki MockConfigEntry."""
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id=entry_id,
        unique_id="org_123",
        data={
            CONF_MERAKI_API_KEY: "test-api-key",
            CONF_MERAKI_ORG_ID: "org_123",
            CONF_ENABLED_NETWORKS: ["N_1"],
        },
        options={CONF_ENABLED_NETWORKS: ["N_1"]},
        version=3,
    )


def _mock_coordinator_data() -> dict[str, Any]:
    """Return realistic coordinator data with one network and one device."""
    return {
        "org_name": "Test Org",
        "networks": [
            MerakiNetwork(
                id="N_1",
                name="HQ",
                organization_id="org_123",
                product_types=["appliance", "wireless", "switch", "camera", "sensor"],
            )
        ],
        "devices": [
            MerakiDevice(
                serial="Q2XX-0001",
                name="HQ MX",
                model="MX68",
                network_id="N_1",
                product_type="appliance",
                status="online",
            )
        ],
        "devices_by_serial": {},
        "ssids": [],
        "clients": [],
        "vlans": {},
        "sensor_readings": {},
    }


def _make_mock_client() -> MagicMock:
    """Return a mock MerakiClient."""
    client = MagicMock()
    client.organization_id = "org_123"
    client.async_setup = AsyncMock()
    client.async_close = AsyncMock()
    client.unregister_webhook = AsyncMock()
    return client


@pytest.mark.asyncio
async def test_setup_reload_and_unload_entry_full_lifecycle(
    hass: HomeAssistant,
) -> None:
    """Test real hass.config_entries setup, options reload, and clean unload."""
    entry = _make_entry()
    entry.add_to_hass(hass)
    mock_client = _make_mock_client()
    data = _mock_coordinator_data()

    with (
        patch(
            "custom_components.meraki_ha.async_setup_frontend",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.meraki_ha.async_setup_services",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.meraki_ha.create_meraki_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.meraki_ha.coordinators.main.MerakiMainCoordinator._async_update_data",
            new=AsyncMock(return_value=data),
        ),
        patch(
            "custom_components.meraki_ha.async_setup_webhook_lifecycle",
            new=AsyncMock(return_value="wh_test_id"),
        ),
        patch(
            "custom_components.meraki_ha.async_unregister_webhook",
            new=AsyncMock(),
        ) as mock_unreg_wh,
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            new=AsyncMock(return_value=True),
        ) as mock_forward,
        patch.object(
            hass.config_entries,
            "async_unload_platforms",
            new=AsyncMock(return_value=True),
        ) as mock_unload_platforms,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id) is True
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED
        assert isinstance(entry.runtime_data, MerakiRuntimeData)
        assert entry.runtime_data.webhook_id == "wh_test_id"
        assert entry.entry_id in hass.data[DOMAIN]
        mock_forward.assert_awaited_once_with(entry, PLATFORMS)

        # Reload entry cleanly
        with patch.object(
            hass.config_entries, "async_reload", new=AsyncMock()
        ) as mock_reload:
            await async_reload_entry(hass, entry)
            mock_reload.assert_awaited_once_with(entry.entry_id)

        # Unload entry cleanly
        assert await hass.config_entries.async_unload(entry.entry_id) is True
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.NOT_LOADED
        assert entry.entry_id not in hass.data[DOMAIN]
        mock_unload_platforms.assert_awaited_once_with(entry, PLATFORMS)
        mock_unreg_wh.assert_awaited_once_with(
            hass, "wh_test_id", mock_client, entry.entry_id
        )
        mock_client.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_entry_connection_error_retries(hass: HomeAssistant) -> None:
    """Test MerakiConnectionError transitions entry to SETUP_RETRY and closes client."""
    entry = _make_entry("conn_err_entry")
    entry.add_to_hass(hass)
    mock_client = _make_mock_client()
    mock_client.async_setup = AsyncMock(side_effect=MerakiConnectionError("offline"))

    with (
        patch("custom_components.meraki_ha.async_setup_frontend", new=AsyncMock()),
        patch("custom_components.meraki_ha.async_setup_services", new=AsyncMock()),
        patch(
            "custom_components.meraki_ha.create_meraki_client",
            return_value=mock_client,
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id) is False
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_client.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_entry_auth_error_triggers_reauth(hass: HomeAssistant) -> None:
    """Test MerakiAuthenticationError transitions entry to SETUP_ERROR and closes client."""
    entry = _make_entry("auth_err_entry")
    entry.add_to_hass(hass)
    mock_client = _make_mock_client()
    mock_client.async_setup = AsyncMock(side_effect=MerakiAuthenticationError("401"))

    with (
        patch("custom_components.meraki_ha.async_setup_frontend", new=AsyncMock()),
        patch("custom_components.meraki_ha.async_setup_services", new=AsyncMock()),
        patch(
            "custom_components.meraki_ha.create_meraki_client",
            return_value=mock_client,
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id) is False
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    mock_client.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_entry_first_refresh_failure_closes_client(
    hass: HomeAssistant,
) -> None:
    """Test coordinator first refresh error closes the API client."""
    entry = _make_entry("refresh_err_entry")
    entry.add_to_hass(hass)
    mock_client = _make_mock_client()

    with (
        patch("custom_components.meraki_ha.async_setup_frontend", new=AsyncMock()),
        patch("custom_components.meraki_ha.async_setup_services", new=AsyncMock()),
        patch(
            "custom_components.meraki_ha.create_meraki_client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.meraki_ha.coordinators.main.MerakiMainCoordinator.async_config_entry_first_refresh",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id) is False
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    mock_client.async_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_unload_entry_returns_false_when_platforms_fail(
    hass: HomeAssistant,
) -> None:
    """Test async_unload_entry returns False without tearing down data if platform unload fails."""
    entry = _make_entry("unload_fail_entry")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"api_client": MagicMock()}

    with patch.object(
        hass.config_entries,
        "async_unload_platforms",
        new=AsyncMock(return_value=False),
    ):
        assert await async_unload_entry(hass, entry) is False

    assert entry.entry_id in hass.data[DOMAIN]
