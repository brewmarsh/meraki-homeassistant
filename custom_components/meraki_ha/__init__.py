"""The Meraki Home Assistant integration."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api.websocket import async_setup_websocket_api
from .const.config import CONF_MERAKI_ORG_ID
from .const.integration import DOMAIN
from .const.platform import PLATFORMS
from .coordinators import MerakiMainCoordinator
from .core.api.factory import create_meraki_client
from .core.errors import MerakiAuthenticationError, MerakiConnectionError
from .core.repositories.camera_repository import CameraRepository
from .core.repository import MerakiRepository
from .discovery.service import DeviceDiscoveryService
from .helpers.migrations import async_migrate_entities
from .helpers.migrations import async_migrate_entry as async_migrate_entry
from .services import async_setup_services
from .services.camera_service import CameraService
from .services.device_control_service import DeviceControlService
from .services.network_control_service import NetworkControlService
from .services.switch_port_service import SwitchPortService
from .setup_helpers import async_setup_frontend, async_setup_webhook_lifecycle
from .types import MerakiConfigEntry, MerakiRuntimeData
from .webhook import async_unregister_webhook

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Meraki component."""
    hass.data.setdefault(DOMAIN, {})
    async_setup_websocket_api(hass)
    await async_setup_services(hass)
    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MerakiConfigEntry) -> bool:
    """Set up Meraki from a config entry."""
    _LOGGER.debug("Setting up Meraki config entry: %s", entry.entry_id)
    hass.data.setdefault(DOMAIN, {})

    await async_migrate_entities(hass, entry.entry_id)

    api_client = create_meraki_client(hass, entry)
    try:
        await api_client.async_setup()
    except MerakiAuthenticationError as err:
        await api_client.async_close()
        _LOGGER.error("Authentication failed: %s", err)
        raise ConfigEntryAuthFailed(err) from err
    except MerakiConnectionError as err:
        await api_client.async_close()
        _LOGGER.error("Connection failed: %s", err)
        raise ConfigEntryNotReady(err) from err

    main_coordinator = MerakiMainCoordinator(hass, entry, api_client, {})
    try:
        await main_coordinator.async_config_entry_first_refresh()
    except Exception:
        await api_client.async_close()
        raise

    repository = MerakiRepository(api_client)
    camera_repository = CameraRepository(
        api_client, entry.data.get(CONF_MERAKI_ORG_ID, "")
    )
    camera_service = CameraService(camera_repository)
    control_service = DeviceControlService(repository)
    network_control_service = NetworkControlService(api_client, main_coordinator)
    switch_port_service = SwitchPortService(repository)

    discovery_service = DeviceDiscoveryService(
        main_coordinator,
        entry,
        api_client,
        camera_service,
        control_service,
        network_control_service,
    )
    await discovery_service.discover_entities()

    runtime_data = MerakiRuntimeData(
        api_client=api_client,
        coordinator=main_coordinator,
        discovery_service=discovery_service,
        camera_service=camera_service,
        control_service=control_service,
        network_control_service=network_control_service,
        switch_port_service=switch_port_service,
    )
    entry.runtime_data = runtime_data

    # Keep transitional hass.data mapping aligned until all consumers migrate
    hass.data[DOMAIN][entry.entry_id] = {
        "api_client": api_client,
        "meraki_client": api_client,
        "coordinator": main_coordinator,
        "main_coordinator": main_coordinator,
        "camera_coordinator": main_coordinator,
        "switch_coordinator": main_coordinator,
        "camera_service": camera_service,
        "discovery_service": discovery_service,
        "switch_port_service": switch_port_service,
    }

    webhook_id = await async_setup_webhook_lifecycle(
        hass, entry, api_client, main_coordinator
    )
    runtime_data.webhook_id = webhook_id

    from .helpers.device_info_helpers import async_register_parent_devices

    async_register_parent_devices(hass, entry, main_coordinator.data)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: MerakiConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Meraki config entry: %s", entry.entry_id)

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False

    entry_data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
    runtime_data: MerakiRuntimeData | None = getattr(entry, "runtime_data", None)

    webhook_id = (
        runtime_data.webhook_id if runtime_data else entry_data.get("webhook_id")
    )
    api_client = (
        runtime_data.api_client if runtime_data else entry_data.get("api_client")
    )

    if webhook_id and api_client:
        await async_unregister_webhook(hass, webhook_id, api_client, entry.entry_id)
        hass.data.get(DOMAIN, {}).pop(webhook_id, None)

    if api_client and hasattr(api_client, "async_close"):
        await api_client.async_close()

    return True


async def async_reload_entry(hass: HomeAssistant, entry: MerakiConfigEntry) -> None:
    """Reload config entry when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


update_listener = async_reload_entry
