"""Tests for the Meraki webhook handling."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.webhooks import EVENT_MERAKI_WEBHOOK_ALERT

# Resolved: Using the centralized coordinator path from the 2.3.0-beta.120 refactor
from custom_components.meraki_ha.coordinators import MerakiMainCoordinator
from custom_components.meraki_ha.types import MerakiDevice
from custom_components.meraki_ha.webhook import async_handle_webhook, get_webhook_url


@pytest.fixture
def mock_hass_with_webhook_data(hass: HomeAssistant) -> HomeAssistant:
    """
    Fixture for a mocked Home Assistant object with webhook data.

    Args:
    ----
        hass: The Home Assistant instance.

    Returns
    -------
        The mocked Home Assistant instance.

    """
    config_entry = MagicMock()
    api_client = MagicMock()
    coordinator = MerakiMainCoordinator(
        hass,
        entry=config_entry,
        api_client=api_client,
    )

    device = MerakiDevice(
        serial="Q234-ABCD-5678",
        status="online",
        name="Test Device",
        model="MR33",
        mac="00:11:22:33:44:55",
    )

    coordinator.data = {
        "devices": [device],
        "clients": [],
    }
    hass.data[DOMAIN] = {
        "test_webhook_id": {
            "coordinator": coordinator,
            "secret": "test_secret",
            "validator": "test_validator",
        },
    }
    return hass


@pytest.mark.asyncio
async def test_handle_webhook_device_down(
    mock_hass_with_webhook_data: HomeAssistant,
) -> None:
    """
    Test handling a device down webhook.

    Args:
    ----
        mock_hass_with_webhook_data: The mocked Home Assistant instance.

    """
    # Arrange
    webhook_id = "test_webhook_id"
    request = AsyncMock()
    request.method = "POST"
    request.json.return_value = {
        "sharedSecret": "test_secret",
        "alertType": "APs went down",
        "deviceSerial": "Q234-ABCD-5678",
    }
    coordinator = mock_hass_with_webhook_data.data[DOMAIN][webhook_id]["coordinator"]
    coordinator.async_update_listeners = MagicMock()

    # Act
    await async_handle_webhook(mock_hass_with_webhook_data, webhook_id, request)

    # Assert
    assert coordinator.data["devices"][0].status == "offline"
    coordinator.async_update_listeners.assert_called_once()


@pytest.mark.asyncio
async def test_handle_webhook_invalid_secret(
    mock_hass_with_webhook_data: HomeAssistant,
) -> None:
    """
    Test that a webhook with an invalid secret is ignored.

    Args:
    ----
        mock_hass_with_webhook_data: The mocked Home Assistant instance.

    """
    # Arrange
    webhook_id = "test_webhook_id"
    request = AsyncMock()
    request.method = "POST"
    request.json.return_value = {
        "sharedSecret": "wrong_secret",
        "alertType": "APs went down",
        "deviceSerial": "Q234-ABCD-5678",
    }
    coordinator = mock_hass_with_webhook_data.data[DOMAIN][webhook_id]["coordinator"]
    coordinator.async_update_listeners = MagicMock()

    # Act
    await async_handle_webhook(mock_hass_with_webhook_data, webhook_id, request)

    # Assert
    assert coordinator.data["devices"][0].status == "online"  # Should not change
    coordinator.async_update_listeners.assert_not_called()


@pytest.mark.asyncio
async def test_handle_webhook_unknown_alert(
    mock_hass_with_webhook_data: HomeAssistant,
) -> None:
    """
    Test that an unknown alert type is ignored.

    Args:
    ----
        mock_hass_with_webhook_data: The mocked Home Assistant instance.

    """
    # Arrange
    webhook_id = "test_webhook_id"
    request = AsyncMock()
    request.method = "POST"
    request.json.return_value = {
        "sharedSecret": "test_secret",
        "alertType": "Some other alert",
    }
    coordinator = mock_hass_with_webhook_data.data[DOMAIN][webhook_id]["coordinator"]
    coordinator.async_update_listeners = MagicMock()

    # Act
    await async_handle_webhook(mock_hass_with_webhook_data, webhook_id, request)

    # Assert
    coordinator.async_update_listeners.assert_not_called()


@pytest.mark.asyncio
async def test_handle_webhook_fires_event(
    mock_hass_with_webhook_data: HomeAssistant,
) -> None:
    """Test that a valid webhook fires an event."""
    # Arrange
    webhook_id = "test_webhook_id"
    request = AsyncMock()
    request.method = "POST"
    data = {
        "sharedSecret": "test_secret",
        "alertType": "Any alert",
        "deviceSerial": "Q234-ABCD-5678",
    }
    request.json.return_value = data

    events = []

    def event_listener(event):
        events.append(event)

    mock_hass_with_webhook_data.bus.async_listen(
        EVENT_MERAKI_WEBHOOK_ALERT, event_listener
    )

    # Act
    await async_handle_webhook(mock_hass_with_webhook_data, webhook_id, request)
    await mock_hass_with_webhook_data.async_block_till_done()

    # Assert: event is fired with secret stripped
    assert len(events) == 1
    assert "sharedSecret" not in events[0].data
    assert events[0].data == {
        "alertType": "Any alert",
        "deviceSerial": "Q234-ABCD-5678",
    }


@pytest.mark.asyncio
async def test_handle_webhook_get_validator(
    mock_hass_with_webhook_data: HomeAssistant,
) -> None:
    """Test handling a GET request for the validator challenge."""
    # Arrange
    webhook_id = "test_webhook_id"
    request = AsyncMock()
    request.method = "GET"

    # Act
    response = await async_handle_webhook(
        mock_hass_with_webhook_data, webhook_id, request
    )

    # Assert
    assert isinstance(response, web.Response)
    assert response.status == 200
    assert response.text == "test_validator"


def test_get_webhook_url_fallback(hass: HomeAssistant) -> None:
    """Test get_webhook_url fallback logic."""
    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        side_effect=[NoURLAvailableError, "https://internal-url"],
    ):
        url = get_webhook_url(hass, "test_webhook_id")
        assert url == "https://internal-url/api/webhook/test_webhook_id"

    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        side_effect=[NoURLAvailableError, NoURLAvailableError],
    ):
        url = get_webhook_url(hass, "test_webhook_id")
        assert url is None


def test_get_webhook_url_non_https_logs_warning(hass: HomeAssistant, caplog) -> None:
    """Test that a non-HTTPS URL logs a warning and returns None."""
    with patch(
        "custom_components.meraki_ha.webhook.get_url",
        return_value="http://example.com",
    ):
        url = get_webhook_url(hass, "test_webhook_id")

    assert url is None
    assert "Meraki webhooks require HTTPS" in caplog.text
