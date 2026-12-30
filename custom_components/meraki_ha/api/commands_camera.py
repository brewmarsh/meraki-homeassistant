"""Camera-related WebSocket commands for Meraki HA."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from custom_components.meraki_ha.const.websocket import (
    WS_CMD_GET_CAMERA_SNAPSHOT,
    WS_CMD_GET_CAMERA_STREAM_URL,
)

from .utils import get_config_entry_data, handle_ws_error

if TYPE_CHECKING:
    from ..services.camera_service import CameraService


@callback
def async_register_camera_commands(hass: HomeAssistant) -> None:
    """Register camera commands."""
    websocket_api.async_register_command(
        hass,
        WS_CMD_GET_CAMERA_STREAM_URL,
        ws_get_camera_stream_url,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): vol.All(str, WS_CMD_GET_CAMERA_STREAM_URL),
                vol.Required("config_entry_id"): str,
                vol.Required("serial"): str,
            }
        ),
    )
    websocket_api.async_register_command(
        hass,
        WS_CMD_GET_CAMERA_SNAPSHOT,
        ws_get_camera_snapshot,
        vol.Schema(
            {
                vol.Required("id"): int,
                vol.Required("type"): vol.All(str, WS_CMD_GET_CAMERA_SNAPSHOT),
                vol.Required("config_entry_id"): str,
                vol.Required("serial"): str,
            }
        ),
    )


@websocket_api.require_admin
@websocket_api.async_response
@handle_ws_error
async def ws_get_camera_stream_url(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle get_camera_stream_url command (admin only)."""
    camera_service: CameraService | None = get_config_entry_data(
        hass, connection, msg, msg["config_entry_id"], "camera_service"
    )
    if camera_service is None:
        return

    stream_url = await camera_service.get_video_stream_url(msg["serial"])
    connection.send_result(msg["id"], {"url": stream_url})


@websocket_api.require_admin
@websocket_api.async_response
@handle_ws_error
async def ws_get_camera_snapshot(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle get_camera_snapshot command (admin only)."""
    camera_service: CameraService | None = get_config_entry_data(
        hass, connection, msg, msg["config_entry_id"], "camera_service"
    )
    if camera_service is None:
        return

    snapshot_url = await camera_service.get_camera_snapshot(msg["serial"])
    connection.send_result(msg["id"], {"url": snapshot_url})
