"""Utilities for Meraki HA WebSocket API."""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.meraki_ha.const.integration import DOMAIN

_LOGGER = logging.getLogger(__name__)

_SENSITIVE_WS_KEYS = frozenset(
    {
        "api_key",
        "meraki_api_key",
        "psk",
        "passphrase",
        "password",
        "secret",
        "sharedSecret",
        "shared_secret",
        "webhook_secret",
        "webhook_validator",
        "radiusServers",
        "rtspUrl",
        "rtsp_url",
    }
)


def strip_sensitive_ws_data(data: Any) -> Any:
    """Recursively strip secrets from data sent over WebSocket."""
    if isinstance(data, dict):
        return {
            k: strip_sensitive_ws_data(v)
            for k, v in data.items()
            if k not in _SENSITIVE_WS_KEYS
        }
    if isinstance(data, list):
        return [strip_sensitive_ws_data(item) for item in data]
    return data


def get_meraki_config_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    config_entry_id: str,
) -> ConfigEntry | None:
    """Validate that a config_entry_id belongs to this integration."""
    entry = hass.config_entries.async_get_entry(config_entry_id)
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Config entry not found")
        return None
    return entry


def get_config_entry_data(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    config_entry_id: str,
    key: str,
) -> Any | None:
    """Get runtime/hass.data item for a validated Meraki config entry."""
    entry = hass.config_entries.async_get_entry(config_entry_id)
    if entry is not None and entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Config entry not found")
        return None

    domain_data = hass.data.get(DOMAIN, {})
    if config_entry_id not in domain_data or not isinstance(
        domain_data[config_entry_id], dict
    ):
        connection.send_error(msg["id"], "not_found", "Config entry not found")
        return None

    data = domain_data[config_entry_id].get(key)
    if data is None and key == "meraki_client":
        data = domain_data[config_entry_id].get("api_client")
    if data is None:
        connection.send_error(msg["id"], "not_found", f"{key} not found for entry")
        return None

    return data


def handle_ws_error(
    func: Callable[
        [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any]],
        Coroutine[Any, Any, None],
    ],
) -> Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any]],
    Coroutine[Any, Any, None],
]:
    """Handle exceptions in async WebSocket commands without leaking internals."""

    async def wrapper(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        try:
            await func(hass, connection, msg)
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Error handling WebSocket command %s", msg.get("type"))
            connection.send_error(
                msg["id"],
                "unknown_error",
                "An internal error occurred while processing the request",
            )

    return wrapper
