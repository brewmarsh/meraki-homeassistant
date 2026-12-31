"""Comprehensive tests for Meraki webhook registration and handling."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ContentTypeError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.webhooks import EVENT_MERAKI_WEBHOOK_ALERT
from custom_components.meraki_ha.core.errors import MerakiConnectionError
from custom_components.meraki_ha.webhook import (
    _dispatch_webhook_alert,
    _handle_ap_went_down_alert,
    _handle_camera_motion_alert,
    _handle_camera_person_detected_alert,
    _handle_client_connectivity_changed_alert,
    _handle_devices_seen,
    _is_local_hostname,
    async_handle_webhook,
    async_register_webhook,
    async_unregister_webhook,
    get_webhook_url,
)


def _make_request(
    method: str = "POST",
    payload: Any = None,
    json_error: Exception | None = None,
) -> MagicMock:
    """Create a mock aiohttp web.Request."""
    req = MagicMock()
    req.method = method
    if json_error is not None:
        req.json = AsyncMock(side_effect=json_error)
    else:
        req.json = AsyncMock(return_value=payload)
    return req


def test_is_local_hostname() -> None:
    """Test local/non-public hostname detection."""
    assert _is_local_hostname(None) is False
    assert _is_local_hostname("localhost") is True
    assert _is_local_hostname("homeassistant.local") is True
    assert _is_local_hostname("127.0.0.1") is True
    assert _is_local_hostname("192.168.1.10") is True
    assert _is_local_hostname("169.254.1.1") is True
    assert _is_local_hostname("example.com") is False
    assert _is_local_hostname("8.8.8.8") is False


async def test_get_webhook_url_paths(hass: HomeAssistant) -> None:
    """Test URL resolution, fallbacks, HTTP rejection, and local rejection."""
    assert (
        get_webhook_url(hass, "wh1", "https://example.com/")
        == "https://example.com/api/webhook/wh1"
    )
    assert get_webhook_url(hass, "wh1", "http://example.com") is None

    with pytest.raises(MerakiConnectionError):
        get_webhook_url(hass, "wh1", "https://192.168.1.10")

    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        return_value="https://ext.example.com",
    ):
        assert (
            get_webhook_url(hass, "wh1") == "https://ext.example.com/api/webhook/wh1"
        )

    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        side_effect=[NoURLAvailableError, "https://fallback.example.com"],
    ):
        assert (
            get_webhook_url(hass, "wh1")
            == "https://fallback.example.com/api/webhook/wh1"
        )

    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        side_effect=[NoURLAvailableError, NoURLAvailableError],
    ):
        assert get_webhook_url(hass, "wh1") is None


async def test_register_and_unregister_webhook(hass: HomeAssistant) -> None:
    """Test webhook registration, error handling, and unregistration."""
    api = MagicMock()
    api.register_webhook = AsyncMock()
    api.unregister_webhook = AsyncMock()
    entry = SimpleNamespace(
        entry_id="entry_1", data={"webhook_url": "https://example.com"}
    )

    with (
        patch("custom_components.meraki_ha.webhook.webhook.async_register") as reg,
        patch("custom_components.meraki_ha.webhook.webhook.async_unregister") as unreg,
    ):
        await async_register_webhook(
            hass, "wh_1", "sec", api, validator="val", entry=entry  # type: ignore[arg-type]
        )
        reg.assert_called_once()
        api.register_webhook.assert_awaited_once_with(
            "https://example.com/api/webhook/wh_1", "sec", "entry_1", "val"
        )

        # Registration exception is caught and logged
        api.register_webhook.side_effect = RuntimeError("boom")
        await async_register_webhook(
            hass, "wh_1", "sec", api, entry=entry  # type: ignore[arg-type]
        )

        await async_unregister_webhook(hass, "wh_1", api, config_entry_id="entry_1")
        unreg.assert_called_once_with(hass, "wh_1")
        api.unregister_webhook.assert_awaited_once_with("entry_1")


async def test_handle_webhook_get_and_method_errors(hass: HomeAssistant) -> None:
    """Test GET validator responses and non-POST rejection."""
    resp = await async_handle_webhook(hass, "missing", _make_request("GET"))
    assert resp is not None and resp.status == 404

    hass.data.setdefault(DOMAIN, {})["wh1"] = {"secret": "s1"}
    resp = await async_handle_webhook(hass, "wh1", _make_request("GET"))
    assert resp is not None and resp.status == 404

    hass.data[DOMAIN]["wh1"]["validator"] = "val123"
    resp = await async_handle_webhook(hass, "wh1", _make_request("GET"))
    assert resp is not None and resp.status == 200 and resp.text == "val123"

    resp = await async_handle_webhook(hass, "wh1", _make_request("DELETE"))
    assert resp is not None and resp.status == 405


async def test_handle_webhook_post_validation_and_dispatch(
    hass: HomeAssistant,
) -> None:
    """Test POST JSON validation, secret checks, sanitization, and dispatch."""
    # Invalid JSON / ContentTypeError / non-dict
    r1 = await async_handle_webhook(hass, "wh1", _make_request("POST", json_error=ValueError("bad")))
    assert r1 is not None and r1.status == 400
    r2 = await async_handle_webhook(
        hass,
        "wh1",
        _make_request("POST", json_error=ContentTypeError(MagicMock(), ())),
    )
    assert r2 is not None and r2.status == 400
    r3 = await async_handle_webhook(hass, "wh1", _make_request("POST", payload=[1, 2]))
    assert r3 is not None and r3.status == 400

    # Unknown entry -> 401
    r4 = await async_handle_webhook(
        hass, "unknown", _make_request("POST", payload={"sharedSecret": "x"})
    )
    assert r4 is not None and r4.status == 401

    # Invalid / non-string secret -> 401
    hass.data.setdefault(DOMAIN, {})["wh1"] = {"secret": "topsecret"}
    r5 = await async_handle_webhook(
        hass, "wh1", _make_request("POST", payload={"sharedSecret": "wrong"})
    )
    assert r5 is not None and r5.status == 401
    r6 = await async_handle_webhook(
        hass, "wh1", _make_request("POST", payload={"sharedSecret": 123})
    )
    assert r6 is not None and r6.status == 401

    # Missing coordinator -> fires sanitized event and returns 200
    events: list[Any] = []
    hass.bus.async_listen(EVENT_MERAKI_WEBHOOK_ALERT, lambda e: events.append(e.data))
    r7 = await async_handle_webhook(
        hass,
        "wh1",
        _make_request(
            "POST",
            payload={"sharedSecret": "topsecret", "secret": "s2", "alertType": "Other"},
        ),
    )
    await hass.async_block_till_done()
    assert r7 is not None and r7.status == 200
    assert events and "sharedSecret" not in events[0] and "secret" not in events[0]

    # With coordinator -> dispatches
    coord = MagicMock()
    coord.data = {"devices": [], "clients": []}
    hass.data[DOMAIN]["wh1"]["coordinator"] = coord
    r8 = await async_handle_webhook(
        hass,
        "wh1",
        _make_request("POST", payload={"secret": "topsecret", "type": "Unknown"}),
    )
    assert r8 is not None and r8.status == 200


def test_webhook_alert_handlers_and_edge_cases() -> None:
    """Test all alert handlers including guard branches and randomized MAC skipping."""
    coord = MagicMock()
    coord.data = None
    _handle_ap_went_down_alert({"deviceSerial": "Q1"}, coord)
    _handle_camera_motion_alert({"deviceSerial": "Q1"}, coord)
    _handle_camera_person_detected_alert({"deviceSerial": "Q1"}, coord)
    _handle_client_connectivity_changed_alert({"alertData": {"mac": "00:11:22:33:44:55"}}, coord)
    _handle_devices_seen({"data": "not-a-dict"}, coord)
    _handle_devices_seen({"data": {"observations": []}}, coord)

    # Non-list devices/clients
    coord.data = {"devices": "bad", "clients": "bad"}
    _handle_ap_went_down_alert({"deviceSerial": "Q1"}, coord)
    _handle_camera_motion_alert({"deviceSerial": "Q1"}, coord)
    _handle_camera_person_detected_alert({"deviceSerial": "Q1"}, coord)
    _handle_client_connectivity_changed_alert({"alertData": {"mac": "00:11:22:33:44:55"}}, coord)
    _handle_devices_seen(
        {"data": {"observations": [{"clientMac": "00:11:22:33:44:55"}]}}, coord
    )

    ap = SimpleNamespace(serial="AP-1", status="online")
    cam = SimpleNamespace(
        serial="CAM-1", last_motion_event=None, last_person_detected_event=None
    )
    client = {"mac": "00:11:22:33:44:55", "status": "Offline"}
    coord.data = {
        "devices": [object(), ap, cam],
        "clients": ["bad", client],
    }

    _dispatch_webhook_alert({"alertType": "APs went down", "deviceSerial": "AP-1"}, coord)
    assert ap.status == "offline"

    _dispatch_webhook_alert(
        {"alertType": "Motion detected", "deviceSerial": "CAM-1", "alertData": {"k": 1}},
        coord,
    )
    assert cam.last_motion_event is not None

    _dispatch_webhook_alert(
        {
            "alertType": "Person detected",
            "deviceSerial": "CAM-1",
            "alertData": {"k": 2},
        },
        coord,
    )
    assert cam.last_person_detected_event is not None

    # Randomized MAC (02:...) is skipped
    _dispatch_webhook_alert(
        {
            "alertType": "Client connectivity changed",
            "alertData": {"mac": "02:11:22:33:44:55", "connected": True},
        },
        coord,
    )
    assert client["status"] == "Offline"

    _dispatch_webhook_alert(
        {
            "alertType": "Client connectivity changed",
            "alertData": {"mac": "00:11:22:33:44:55", "connected": True},
        },
        coord,
    )
    assert client["status"] == "Online"
    assert "last_webhook_update" in client

    # Scanning API DevicesSeen
    client["status"] = "Offline"
    _dispatch_webhook_alert(
        {
            "type": "DevicesSeen",
            "data": {
                "observations": [
                    "not-dict",
                    {"clientMac": None},
                    {"clientMac": "02:aa:bb:cc:dd:ee"},
                    {"clientMac": "00:11:22:33:44:55", "ssid": "Office"},
                ]
            },
        },
        coord,
    )
    assert client["status"] == "Online"
    assert client["ssid"] == "Office"
    assert coord.async_update_listeners.call_count == 5
