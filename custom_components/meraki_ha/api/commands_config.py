"""Configuration-related WebSocket commands for Meraki HA."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.websocket import (
    WS_CMD_GET_CONFIG,
    WS_CMD_GET_VERSION,
    WS_CMD_SUBSCRIBE_MERAKI_DATA,
    WS_CMD_UPDATE_ENABLED_NETWORKS,
    WS_CMD_UPDATE_OPTIONS,
)

from ..helpers.serialization import to_serializable
from .utils import (
    get_config_entry_data,
    get_meraki_config_entry,
    handle_ws_error,
    strip_sensitive_ws_data,
)

if TYPE_CHECKING:
    from ..coordinators.main import MerakiMainCoordinator

_LOGGER = logging.getLogger(__name__)


@callback
def async_register_config_commands(hass: HomeAssistant) -> None:
    """Register configuration commands."""
    websocket_api.async_register_command(
        hass,
        WS_CMD_GET_CONFIG,
        ws_get_config,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): WS_CMD_GET_CONFIG,
                vol.Required("config_entry_id"): str,
            }
        ),
    )
    websocket_api.async_register_command(
        hass,
        WS_CMD_SUBSCRIBE_MERAKI_DATA,
        ws_subscribe_meraki_data,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): WS_CMD_SUBSCRIBE_MERAKI_DATA,
                vol.Required("config_entry_id"): str,
            }
        ),
    )
    websocket_api.async_register_command(
        hass,
        WS_CMD_GET_VERSION,
        ws_get_version,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): vol.All(str, WS_CMD_GET_VERSION),
            }
        ),
    )
    websocket_api.async_register_command(
        hass,
        WS_CMD_UPDATE_OPTIONS,
        ws_update_options,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): WS_CMD_UPDATE_OPTIONS,
                vol.Required("config_entry_id"): str,
                vol.Required("options"): dict,
            }
        ),
    )
    websocket_api.async_register_command(
        hass,
        WS_CMD_UPDATE_ENABLED_NETWORKS,
        ws_update_enabled_networks,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): WS_CMD_UPDATE_ENABLED_NETWORKS,
                vol.Required("config_entry_id"): str,
                vol.Required("enabled_networks"): [str],
            }
        ),
    )


@websocket_api.require_admin
@websocket_api.async_response
@handle_ws_error
async def ws_get_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle get_config command."""
    coordinator: MerakiMainCoordinator | None = get_config_entry_data(
        hass, connection, msg, msg["config_entry_id"], "main_coordinator"
    )
    if coordinator is None:
        return

    data = strip_sensitive_ws_data(to_serializable(coordinator.data))
    connection.send_result(msg["id"], data)


@websocket_api.require_admin
@callback
def ws_subscribe_meraki_data(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Subscribe to Meraki data updates."""
    try:
        coordinator: MerakiMainCoordinator | None = get_config_entry_data(
            hass, connection, msg, msg["config_entry_id"], "main_coordinator"
        )
        if coordinator is None:
            return

        @callback
        def async_send_update() -> None:
            """Send sanitized update to client."""
            data = strip_sensitive_ws_data(to_serializable(coordinator.data))
            connection.send_message(websocket_api.event_message(msg["id"], data))

        cancel_subscription = coordinator.async_add_listener(async_send_update)
        connection.subscriptions[msg["id"]] = cancel_subscription

        data = strip_sensitive_ws_data(to_serializable(coordinator.data))
        connection.send_result(msg["id"], data)
    except Exception:  # pylint: disable=broad-except
        _LOGGER.exception("Error subscribing to Meraki data")
        connection.send_error(
            msg["id"], "unknown_error", "Failed to subscribe to Meraki data"
        )


@websocket_api.async_response
@handle_ws_error
async def ws_get_version(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle get_version command."""
    integration = await async_get_integration(hass, DOMAIN)
    connection.send_result(msg["id"], {"version": str(integration.version)})


@websocket_api.require_admin
@websocket_api.async_response
@handle_ws_error
async def ws_update_options(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle update_options command (admin only, Meraki entries only)."""
    entry = get_meraki_config_entry(hass, connection, msg, msg["config_entry_id"])
    if entry is None:
        return

    new_options = {**entry.options, **msg["options"]}
    hass.config_entries.async_update_entry(entry, options=new_options)
    connection.send_result(msg["id"], {"success": True})


@websocket_api.require_admin
@websocket_api.async_response
@handle_ws_error
async def ws_update_enabled_networks(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle update_enabled_networks command (admin only, Meraki entries only)."""
    entry = get_meraki_config_entry(hass, connection, msg, msg["config_entry_id"])
    if entry is None:
        return

    new_options = {**entry.options, "enabled_networks": msg["enabled_networks"]}
    hass.config_entries.async_update_entry(entry, options=new_options)
    connection.send_result(msg["id"], {"success": True})
