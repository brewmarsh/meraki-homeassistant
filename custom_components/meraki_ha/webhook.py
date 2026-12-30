"""Webhook handling for the Meraki integration."""

from __future__ import annotations

import hmac
import ipaddress
import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from aiohttp import ContentTypeError, web
from homeassistant.components import webhook
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.webhooks import EVENT_MERAKI_WEBHOOK_ALERT

from .core.errors import MerakiConnectionError

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .core.api import MerakiApiClientProtocol


_LOGGER = logging.getLogger(__name__)


def _get_base_webhook_url(
    hass: HomeAssistant,
    entry_webhook_url: str | None = None,
) -> str | None:
    """Get the base webhook URL, falling back to internal if external unavailable."""
    if entry_webhook_url:
        return entry_webhook_url

    try:
        return get_url(hass, allow_internal=False, prefer_external=True)
    except NoURLAvailableError:
        _LOGGER.warning(
            "Could not determine external URL for Meraki webhooks. "
            "Trying internal URL as a fallback."
        )
        try:
            return get_url(hass, allow_internal=True, prefer_external=False)
        except NoURLAvailableError:
            _LOGGER.warning(
                "Could not determine internal URL for Meraki webhooks. "
                "Please configure an 'external_url' in Home Assistant or "
                "provide a manual override in the integration options."
            )
            return None


def _is_local_hostname(hostname: str | None) -> bool:
    """Check if the given hostname is a local or non-public network address."""
    if not hostname:
        return False
    lowered = hostname.lower()
    if lowered == "localhost" or lowered.endswith(".local"):
        return True
    try:
        addr = ipaddress.ip_address(lowered)
    except ValueError:
        return False
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_unspecified
    )


def _validate_webhook_url(base_url: str) -> bool:
    """Validate that the webhook URL meets Meraki's requirements."""
    if not base_url.startswith("https://"):
        _LOGGER.warning(
            "Meraki webhooks require HTTPS. Webhook registration skipped. "
            "The integration will run in polling-only mode."
        )
        return False

    parsed = urlparse(base_url)
    if _is_local_hostname(parsed.hostname):
        raise MerakiConnectionError(
            "Meraki webhooks require a public URL, but the current URL "
            "appears to be a local address. Please configure a public HTTPS URL.",
        )

    return True


def get_webhook_url(
    hass: HomeAssistant,
    webhook_id: str,
    entry_webhook_url: str | None = None,
) -> str | None:
    """
    Get the URL for a webhook.

    Meraki requires HTTPS URLs that are publicly accessible.

    Args:
    ----
        hass: The Home Assistant instance.
        webhook_id: The ID of the webhook.
        entry_webhook_url: Optional base webhook URL from config entry.

    Returns
    -------
        The full webhook URL, or None if it cannot be determined.

    Raises
    ------
        MerakiConnectionError: If the URL doesn't meet Meraki's requirements.

    """
    base_url = _get_base_webhook_url(hass, entry_webhook_url)

    if not base_url or not _validate_webhook_url(base_url):
        return None

    # Remove trailing slash if present
    base_url = base_url.rstrip("/")

    return f"{base_url}/api/webhook/{webhook_id}"


def _resolve_registration_params(
    hass: HomeAssistant,
    webhook_id: str,
    entry: ConfigEntry | None = None,
    config_entry_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve webhook URL and config entry ID for registration."""
    webhook_url_from_entry = entry.data.get("webhook_url") if entry else None
    webhook_url = get_webhook_url(hass, webhook_id, webhook_url_from_entry)
    resolved_id = config_entry_id or (entry.entry_id if entry else None)
    return webhook_url, resolved_id


async def async_register_webhook(
    hass: HomeAssistant,
    webhook_id: str,
    secret: str,
    api_client: MerakiApiClientProtocol,
    validator: str | None = None,
    entry: ConfigEntry | None = None,
    config_entry_id: str | None = None,
) -> None:
    """
    Register a webhook with the Meraki API.

    Args:
    ----
        hass: The Home Assistant instance.
        webhook_id: The ID of the webhook.
        secret: The secret for the webhook.
        api_client: The Meraki API client.
        validator: The validator for the webhook.
        entry: The config entry.

    """
    try:
        webhook.async_register(
            hass,
            DOMAIN,
            "Meraki",
            webhook_id,
            async_handle_webhook,
            allowed_methods=["GET", "POST"],
        )
        webhook_url, resolved_id = _resolve_registration_params(
            hass, webhook_id, entry, config_entry_id
        )
        if webhook_url and resolved_id:
            await api_client.register_webhook(
                webhook_url, secret, resolved_id, validator
            )
    except Exception:
        _LOGGER.error("Failed to register webhook", exc_info=True)


async def async_unregister_webhook(
    hass: HomeAssistant,
    webhook_id: str,
    api_client: MerakiApiClientProtocol,
    config_entry_id: str | None = None,
) -> None:
    """Unregister a webhook locally and from the Meraki API."""
    webhook.async_unregister(hass, webhook_id)
    await api_client.unregister_webhook(config_entry_id or webhook_id)


def _handle_ap_went_down_alert(data: dict, coordinator: Any) -> None:
    """Handle the 'APs went down' alert type."""
    device_serial = data.get("deviceSerial")
    if not device_serial or not coordinator.data:
        return

    devices = coordinator.data.get("devices", [])
    if not isinstance(devices, list):
        return

    for i, device in enumerate(devices):
        if not hasattr(device, "serial"):
            continue
        if device.serial == device_serial:
            _LOGGER.info(
                "Device %s reported as down via webhook",
                device_serial,
            )
            coordinator.data["devices"][i].status = "offline"
            coordinator.async_update_listeners()
            break


def _handle_camera_motion_alert(data: dict, coordinator: Any) -> None:
    """Handle the 'Motion detected' alert type."""
    import time

    device_serial = data.get("deviceSerial")
    if not device_serial or not coordinator.data:
        return

    devices = coordinator.data.get("devices", [])
    if not isinstance(devices, list):
        return

    for _i, device in enumerate(devices):
        if not hasattr(device, "serial"):
            continue
        if device.serial == device_serial:
            _LOGGER.info("Motion detected on camera %s via webhook", device_serial)
            # Update the device object in the coordinator's data
            if hasattr(device, "last_motion_event"):
                device.last_motion_event = {
                    "timestamp": time.time(),
                    "alertData": data.get("alertData", {}),
                }
                coordinator.async_update_listeners()
            break


def _handle_camera_person_detected_alert(data: dict, coordinator: Any) -> None:
    """Handle the 'Person detected' alert type."""
    import time

    device_serial = data.get("deviceSerial")
    if not device_serial or not coordinator.data:
        return

    devices = coordinator.data.get("devices", [])
    if not isinstance(devices, list):
        return

    for _i, device in enumerate(devices):
        if not hasattr(device, "serial"):
            continue
        if device.serial == device_serial:
            _LOGGER.info("Person detected on camera %s via webhook", device_serial)
            # Update the device object in the coordinator's data
            if hasattr(device, "last_person_detected_event"):
                device.last_person_detected_event = {
                    "timestamp": time.time(),
                    "alertData": data.get("alertData", {}),
                }
                coordinator.async_update_listeners()
            break


def _handle_client_connectivity_changed_alert(data: dict, coordinator: Any) -> None:
    """Handle the 'Client connectivity changed' alert type."""
    from .core.utils.mac import is_locally_administered_mac

    alert_data = data.get("alertData", {})
    client_mac = alert_data.get("mac")
    if not client_mac or not coordinator.data:
        return

    # Skip randomized MAC addresses
    if is_locally_administered_mac(client_mac):
        return

    clients = coordinator.data.get("clients", [])
    if not isinstance(clients, list):
        return

    for i, client in enumerate(clients):
        if not isinstance(client, dict):
            continue
        if client.get("mac") == client_mac:
            _LOGGER.info(
                "Client %s connectivity changed via webhook",
                client_mac,
            )
            coordinator.data["clients"][i]["status"] = (
                "Online" if alert_data.get("connected") else "Offline"
            )

            # Add a timestamp to help with state synthesis/oscillation prevention
            import time

            coordinator.data["clients"][i]["last_webhook_update"] = time.time()

            coordinator.async_update_listeners()
            break


_SENSITIVE_WEBHOOK_KEYS = frozenset({"sharedSecret", "secret"})
_MAX_SCANNING_OBSERVATIONS = 500


def _sanitize_webhook_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of webhook payload with authentication secrets removed."""
    return {k: v for k, v in data.items() if k not in _SENSITIVE_WEBHOOK_KEYS}


async def _parse_webhook_request(
    webhook_id: str,
    request: web.Request,
) -> dict[str, Any] | None:
    """Parse the JSON payload from a webhook request."""
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError, ContentTypeError):
        _LOGGER.warning("Received invalid JSON in webhook %s", webhook_id)
        return None
    if not isinstance(data, dict):
        _LOGGER.warning("Received non-object JSON payload in webhook %s", webhook_id)
        return None
    _LOGGER.debug(
        "Webhook %s received: %s", webhook_id, _sanitize_webhook_payload(data)
    )
    return data


def _validate_webhook_payload(
    hass: HomeAssistant,
    webhook_id: str,
    data: dict[str, Any],
) -> dict[str, Any] | None:
    """Validate webhook payload and return entry data if valid."""
    entry_data = hass.data.get(DOMAIN, {}).get(webhook_id)
    if not entry_data:
        _LOGGER.warning("Received webhook for unknown config entry: %s", webhook_id)
        return None

    secret = entry_data.get("secret")
    # Alerts use 'sharedSecret', Scanning API uses 'secret'
    payload_secret = data.get("sharedSecret") or data.get("secret")

    if (
        not secret
        or not payload_secret
        or not isinstance(secret, str)
        or not isinstance(payload_secret, str)
        or not hmac.compare_digest(payload_secret, secret)
    ):
        _LOGGER.warning("Received webhook with invalid secret: %s", webhook_id)
        return None

    return entry_data


def _handle_devices_seen(data: dict[str, Any], coordinator: Any) -> None:
    """Handle Scanning API 'DevicesSeen' events."""
    from .core.utils.mac import is_locally_administered_mac

    event_data = data.get("data")
    if not isinstance(event_data, dict):
        return
    observations = event_data.get("observations")
    if not isinstance(observations, list) or not observations or not coordinator.data:
        return

    clients = coordinator.data.get("clients", [])
    if not isinstance(clients, list):
        return

    updated = False
    for observation in observations[:_MAX_SCANNING_OBSERVATIONS]:
        if not isinstance(observation, dict):
            continue
        client_mac = observation.get("clientMac")
        if not client_mac:
            continue

        # Skip randomized MAC addresses
        if is_locally_administered_mac(client_mac):
            continue

        for i, client in enumerate(clients):
            if not isinstance(client, dict):
                continue
            if client.get("mac") == client_mac:
                _LOGGER.debug(
                    "Client %s seen via Scanning API webhook",
                    client_mac,
                )
                # Update status and SSID if available
                coordinator.data["clients"][i]["status"] = "Online"
                if observation.get("ssid"):
                    coordinator.data["clients"][i]["ssid"] = observation.get("ssid")

                # Add a timestamp to help with state synthesis/oscillation prevention
                import time

                coordinator.data["clients"][i]["last_webhook_update"] = time.time()
                updated = True
                break

    if updated:
        coordinator.async_update_listeners()


def _dispatch_webhook_alert(data: dict[str, Any], coordinator: Any) -> None:
    """Dispatch webhook alert to the appropriate handler."""
    # Alerts use 'alertType', Scanning API uses 'type'
    alert_type = data.get("alertType")
    event_type = data.get("type")

    if alert_type == "APs went down":
        _handle_ap_went_down_alert(data, coordinator)
    elif alert_type == "Motion detected":
        _handle_camera_motion_alert(data, coordinator)
    elif alert_type == "Person detected":
        _handle_camera_person_detected_alert(data, coordinator)
    elif alert_type == "Client connectivity changed":
        _handle_client_connectivity_changed_alert(data, coordinator)
    elif event_type == "DevicesSeen":
        _handle_devices_seen(data, coordinator)
    else:
        _LOGGER.debug(
            "Ignoring webhook event: alertType=%s, type=%s", alert_type, event_type
        )


async def async_handle_webhook(
    hass: HomeAssistant,
    webhook_id: str,
    request: web.Request,
) -> web.Response | None:
    """
    Handle a webhook from the Meraki API.

    Args:
    ----
        hass: The Home Assistant instance.
        webhook_id: The ID of the webhook.
        request: The request object.

    """
    if request.method == "GET":
        # Handle validator challenge
        entry_data = hass.data.get(DOMAIN, {}).get(webhook_id)
        if not entry_data:
            return web.Response(status=404)

        validator = entry_data.get("validator")
        if not validator:
            _LOGGER.warning("No validator found for webhook %s", webhook_id)
            return web.Response(status=404)

        return web.Response(text=validator)

    if request.method != "POST":
        return web.Response(status=405)

    data = await _parse_webhook_request(webhook_id, request)
    if not data:
        return web.Response(status=400)

    entry_data = _validate_webhook_payload(hass, webhook_id, data)
    if not entry_data:
        return web.Response(status=401)

    sanitized_data = _sanitize_webhook_payload(data)

    # Fire event for automation triggers without leaking webhook secrets
    hass.bus.async_fire(EVENT_MERAKI_WEBHOOK_ALERT, sanitized_data)

    coordinator = entry_data.get("coordinator")
    if not coordinator:
        _LOGGER.warning("Coordinator not found for webhook: %s", webhook_id)
        return web.Response(status=200)

    _dispatch_webhook_alert(sanitized_data, coordinator)
    return web.Response(status=200)
