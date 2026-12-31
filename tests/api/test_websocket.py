"""Tests for the Meraki HA WebSocket API (with verify_cleanup active)."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.meraki_ha.api.websocket import async_setup_websocket_api
from custom_components.meraki_ha.const.api import DATA_CLIENT
from custom_components.meraki_ha.const.integration import DOMAIN

MOCK_DATA = {
    "org_name": "Test Org",
    "networks": [{"id": "N_123", "name": "Test Network"}],
    "devices": [],
    "psk": "should-be-stripped",
    "api_key": "should-also-be-stripped",
}


@pytest.fixture
async def ws_client(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> Any:
    """Set up Meraki WebSocket commands and return an authenticated admin WS client."""
    async_setup_websocket_api(hass)
    return await hass_ws_client(hass)


@pytest.mark.asyncio
async def test_get_config_strips_secrets_and_handles_missing_entry(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test meraki_ha/get_config strips secrets and rejects missing entries."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="test_entry")
    entry.add_to_hass(hass)
    mock_coordinator = MagicMock()
    mock_coordinator.data = MOCK_DATA
    hass.data.setdefault(DOMAIN, {})["test_entry"] = {
        "main_coordinator": mock_coordinator
    }

    await ws_client.send_json(
        {"id": 1, "type": "meraki_ha/get_config", "config_entry_id": "test_entry"}
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is True
    assert resp["result"]["org_name"] == "Test Org"
    assert "psk" not in resp["result"]
    assert "api_key" not in resp["result"]

    await ws_client.send_json(
        {"id": 2, "type": "meraki_ha/get_config", "config_entry_id": "missing_entry"}
    )
    err_resp = await ws_client.receive_json()
    assert err_resp["success"] is False
    assert err_resp["error"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_subscribe_meraki_data_pushes_updates_and_handles_errors(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test subscribing pushes sanitized updates and handles missing/broken coordinator."""
    entry_id = "test_entry"
    captured_cb: list[Any] = []
    mock_coordinator = MagicMock()
    mock_coordinator.data = MOCK_DATA
    mock_coordinator.async_add_listener = MagicMock(
        side_effect=lambda cb: (captured_cb.append(cb) or (lambda: None))
    )
    hass.data.setdefault(DOMAIN, {})[entry_id] = {"main_coordinator": mock_coordinator}

    await ws_client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/subscribe_meraki_data",
            "config_entry_id": entry_id,
        }
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is True
    assert resp["result"]["org_name"] == "Test Org"
    assert "psk" not in resp["result"]

    # Trigger listener callback to verify event push
    captured_cb[0]()
    event = await ws_client.receive_json()
    assert event["type"] == "event"
    assert event["event"]["org_name"] == "Test Org"
    assert "psk" not in event["event"]

    # Missing entry path
    await ws_client.send_json(
        {"id": 2, "type": "meraki_ha/subscribe_meraki_data", "config_entry_id": "nope"}
    )
    err = await ws_client.receive_json()
    assert err["success"] is False

    # Exception during subscribe
    mock_coordinator.async_add_listener.side_effect = RuntimeError("broken")
    await ws_client.send_json(
        {
            "id": 3,
            "type": "meraki_ha/subscribe_meraki_data",
            "config_entry_id": entry_id,
        }
    )
    err2 = await ws_client.receive_json()
    assert err2["success"] is False
    assert err2["error"]["code"] == "unknown_error"


@pytest.mark.asyncio
async def test_get_version(ws_client: Any) -> None:
    """Test getting the integration version."""
    await ws_client.send_json({"id": 1, "type": "meraki_ha/get_version"})
    response = await ws_client.receive_json()
    assert response["success"] is True
    assert "version" in response["result"]


@pytest.mark.asyncio
async def test_camera_commands_stream_and_snapshot(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test camera stream URL and snapshot WS commands plus missing entry."""
    mock_cam = MagicMock()
    mock_cam.get_video_stream_url = AsyncMock(return_value="rtsp://cam/live")
    mock_cam.get_camera_snapshot = AsyncMock(return_value="https://cam/snap.jpg")
    hass.data.setdefault(DOMAIN, {})["cam_entry"] = {"camera_service": mock_cam}

    await ws_client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/get_camera_stream_url",
            "config_entry_id": "cam_entry",
            "serial": "Q2CAM-1",
        }
    )
    resp1 = await ws_client.receive_json()
    assert resp1["success"] is True
    assert resp1["result"] == {"url": "rtsp://cam/live"}

    await ws_client.send_json(
        {
            "id": 2,
            "type": "meraki_ha/get_camera_snapshot",
            "config_entry_id": "cam_entry",
            "serial": "Q2CAM-1",
        }
    )
    resp2 = await ws_client.receive_json()
    assert resp2["success"] is True
    assert resp2["result"] == {"url": "https://cam/snap.jpg"}

    # Missing entry for both
    await ws_client.send_json(
        {
            "id": 3,
            "type": "meraki_ha/get_camera_stream_url",
            "config_entry_id": "missing",
            "serial": "Q2CAM-1",
        }
    )
    assert (await ws_client.receive_json())["success"] is False

    await ws_client.send_json(
        {
            "id": 4,
            "type": "meraki_ha/get_camera_snapshot",
            "config_entry_id": "missing",
            "serial": "Q2CAM-1",
        }
    )
    assert (await ws_client.receive_json())["success"] is False


@pytest.mark.asyncio
async def test_network_commands_events_and_policies(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test network events (including product_type, missing network_id, api_client fallback) and policies."""
    mock_client = MagicMock()
    mock_client.network.get_network_events = AsyncMock(return_value=[{"id": "event1"}])
    mock_client.network.get_group_policies = AsyncMock(return_value=[{"id": "gp1"}])

    # Put under api_client (not DATA_CLIENT) to exercise fallback in utils.py
    hass.data.setdefault(DOMAIN, {})["test_entry"] = {"api_client": mock_client}

    await ws_client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/get_network_events",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
            "per_page": 10,
            "product_type": "wireless",
        }
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is True
    assert resp["result"] == [{"id": "event1"}]
    mock_client.network.get_network_events.assert_awaited_once_with(
        "N_123", per_page=10, product_type="wireless"
    )

    # Missing network_id
    await ws_client.send_json(
        {
            "id": 2,
            "type": "meraki_ha/get_network_events",
            "config_entry_id": "test_entry",
        }
    )
    err = await ws_client.receive_json()
    assert err["success"] is False
    assert err["error"]["code"] == "invalid_payload"

    # Missing entry on events
    await ws_client.send_json(
        {
            "id": 3,
            "type": "meraki_ha/get_network_events",
            "config_entry_id": "missing",
            "network_id": "N_123",
        }
    )
    assert (await ws_client.receive_json())["success"] is False

    # Policies happy path + missing entry + exception via handle_ws_error
    await ws_client.send_json(
        {
            "id": 4,
            "type": "meraki_ha/timed_access/get_policies",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
        }
    )
    resp4 = await ws_client.receive_json()
    assert resp4["success"] is True
    assert resp4["result"] == [{"id": "gp1"}]

    await ws_client.send_json(
        {
            "id": 5,
            "type": "meraki_ha/timed_access/get_policies",
            "config_entry_id": "missing",
            "network_id": "N_123",
        }
    )
    assert (await ws_client.receive_json())["success"] is False

    mock_client.network.get_group_policies = AsyncMock(side_effect=RuntimeError("boom"))
    await ws_client.send_json(
        {
            "id": 6,
            "type": "meraki_ha/timed_access/get_policies",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
        }
    )
    err6 = await ws_client.receive_json()
    assert err6["success"] is False
    assert err6["error"]["code"] == "unknown_error"


@pytest.mark.asyncio
async def test_update_options_and_enabled_networks_and_cross_domain_block(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test updating options/networks and blocking cross-domain entry mutation."""
    meraki_entry = MockConfigEntry(
        domain=DOMAIN, entry_id="test_entry", options={"existing": "option"}
    )
    meraki_entry.add_to_hass(hass)

    other_entry = MockConfigEntry(
        domain="other_integration", entry_id="foreign_entry", options={"safe": True}
    )
    other_entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {})["foreign_entry"] = {"main_coordinator": MagicMock()}

    await ws_client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/update_options",
            "config_entry_id": meraki_entry.entry_id,
            "options": {"enable_device_status": True},
        }
    )
    assert (await ws_client.receive_json())["success"] is True
    assert meraki_entry.options["enable_device_status"] is True

    await ws_client.send_json(
        {
            "id": 2,
            "type": "meraki_ha/update_enabled_networks",
            "config_entry_id": meraki_entry.entry_id,
            "enabled_networks": ["N_123"],
        }
    )
    assert (await ws_client.receive_json())["success"] is True
    assert meraki_entry.options["enabled_networks"] == ["N_123"]
    assert meraki_entry.options["existing"] == "option"

    # Cross-domain entry mutation must be blocked
    for req_id, payload in [
        (
            3,
            {
                "type": "meraki_ha/update_options",
                "config_entry_id": "foreign_entry",
                "options": {"pwned": True},
            },
        ),
        (
            4,
            {
                "type": "meraki_ha/update_enabled_networks",
                "config_entry_id": "foreign_entry",
                "enabled_networks": ["N_999"],
            },
        ),
        (
            5,
            {
                "type": "meraki_ha/get_config",
                "config_entry_id": "foreign_entry",
            },
        ),
    ]:
        await ws_client.send_json({"id": req_id, **payload})
        res = await ws_client.receive_json()
        assert res["success"] is False
        assert res["error"]["code"] == "not_found"

    assert other_entry.options == {"safe": True}


@pytest.mark.asyncio
async def test_ipsk_commands_happy_and_error_paths(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test IPSK get, create, and revoke happy and error paths."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="test_entry")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {})

    # Before ipsk_manager is initialized
    await ws_client.send_json({"id": 1, "type": "meraki_ha/ipsk/get"})
    assert (await ws_client.receive_json())["error"]["code"] == "not_initialized"

    await ws_client.send_json(
        {
            "id": 2,
            "type": "meraki_ha/ipsk/create",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
            "ssid_number": "0",
            "duration_minutes": 60,
        }
    )
    assert (await ws_client.receive_json())["error"]["code"] == "not_initialized"

    await ws_client.send_json(
        {"id": 3, "type": "meraki_ha/ipsk/revoke", "identity_psk_id": "psk1"}
    )
    assert (await ws_client.receive_json())["error"]["code"] == "not_initialized"

    # Missing config entry on create
    await ws_client.send_json(
        {
            "id": 4,
            "type": "meraki_ha/ipsk/create",
            "config_entry_id": "missing",
            "network_id": "N_123",
            "ssid_number": "0",
            "duration_minutes": 60,
        }
    )
    assert (await ws_client.receive_json())["error"]["code"] == "not_found"

    # With ipsk_manager initialized
    mock_manager = MagicMock()
    mock_manager.get_active_keys.return_value = [{"id": "key1"}]
    mock_manager.create_guest_key = AsyncMock(return_value={"id": "new_key"})
    mock_manager.remove_guest_key = AsyncMock(return_value=True)
    hass.data[DOMAIN]["ipsk_manager"] = mock_manager

    await ws_client.send_json(
        {"id": 5, "type": "meraki_ha/ipsk/get", "config_entry_id": "test_entry"}
    )
    resp5 = await ws_client.receive_json()
    assert resp5["success"] is True
    assert resp5["result"] == [{"id": "key1"}]

    await ws_client.send_json(
        {
            "id": 6,
            "type": "meraki_ha/ipsk/create",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
            "ssid_number": "0",
            "duration_minutes": 60,
            "name": "Guest",
        }
    )
    resp6 = await ws_client.receive_json()
    assert resp6["success"] is True
    assert resp6["result"] == {"id": "new_key"}

    mock_manager.create_guest_key = AsyncMock(side_effect=RuntimeError("api fail"))
    await ws_client.send_json(
        {
            "id": 7,
            "type": "meraki_ha/ipsk/create",
            "config_entry_id": "test_entry",
            "network_id": "N_123",
            "ssid_number": "0",
            "duration_minutes": 60,
        }
    )
    assert (await ws_client.receive_json())["error"]["code"] == "creation_failed"

    await ws_client.send_json(
        {"id": 8, "type": "meraki_ha/ipsk/revoke", "identity_psk_id": "psk1"}
    )
    assert (await ws_client.receive_json())["success"] is True

    mock_manager.remove_guest_key = AsyncMock(return_value=False)
    await ws_client.send_json(
        {"id": 9, "type": "meraki_ha/ipsk/revoke", "identity_psk_id": "psk2"}
    )
    assert (await ws_client.receive_json())["error"]["code"] == "revocation_failed"


@pytest.mark.asyncio
async def test_non_admin_rejected_on_admin_ws_commands(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Test non-admin users are rejected with unauthorized on all admin WS commands."""
    async_setup_websocket_api(hass)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    admin_payloads = [
        {"type": "meraki_ha/get_config", "config_entry_id": "e1"},
        {"type": "meraki_ha/subscribe_meraki_data", "config_entry_id": "e1"},
        {"type": "meraki_ha/update_options", "config_entry_id": "e1", "options": {}},
        {
            "type": "meraki_ha/update_enabled_networks",
            "config_entry_id": "e1",
            "enabled_networks": [],
        },
        {
            "type": "meraki_ha/get_camera_stream_url",
            "config_entry_id": "e1",
            "serial": "S1",
        },
        {
            "type": "meraki_ha/get_camera_snapshot",
            "config_entry_id": "e1",
            "serial": "S1",
        },
        {
            "type": "meraki_ha/get_network_events",
            "config_entry_id": "e1",
            "network_id": "N_1",
        },
        {
            "type": "meraki_ha/timed_access/get_policies",
            "config_entry_id": "e1",
            "network_id": "N_1",
        },
        {"type": "meraki_ha/ipsk/get"},
        {
            "type": "meraki_ha/ipsk/create",
            "config_entry_id": "e1",
            "network_id": "N_1",
            "ssid_number": "0",
            "duration_minutes": 60,
        },
        {"type": "meraki_ha/ipsk/revoke", "identity_psk_id": "p1"},
    ]

    for idx, payload in enumerate(admin_payloads, start=1):
        await client.send_json({"id": idx, **payload})
        resp = await client.receive_json()
        assert resp["success"] is False, f"Expected failure for {payload['type']}"
        assert resp["error"]["code"] == "unauthorized"


@pytest.mark.asyncio
async def test_missing_data_key_returns_not_found(
    hass: HomeAssistant,
    ws_client: Any,
) -> None:
    """Test missing specific key inside entry data dict returns not_found."""
    hass.data.setdefault(DOMAIN, {})["partial_entry"] = {DATA_CLIENT: None}
    await ws_client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/get_camera_stream_url",
            "config_entry_id": "partial_entry",
            "serial": "S1",
        }
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_async_setup_registers_websocket_commands(
    hass: HomeAssistant,
) -> None:
    """Verify integration async_setup registers Meraki WebSocket commands."""
    from custom_components.meraki_ha import async_setup

    with (
        patch("custom_components.meraki_ha.async_setup_services", new=AsyncMock()),
        patch("custom_components.meraki_ha.async_setup_frontend", new=AsyncMock()),
    ):
        assert await async_setup(hass, {}) is True

    handlers = hass.data.get("websocket_api", {})
    assert "meraki_ha/get_config" in handlers
    assert "meraki_ha/subscribe_meraki_data" in handlers
    assert "meraki_ha/get_version" in handlers
