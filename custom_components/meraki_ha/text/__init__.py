"""Text platform for Meraki."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.integration import DOMAIN

from ..types import MerakiRuntimeData
from .meraki_ssid_name import MerakiSSIDNameText

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up Meraki text entities from a config entry."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        coordinator = runtime_data.coordinator
        meraki_client = runtime_data.api_client
    else:
        if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
            return False
        entry_data = hass.data[DOMAIN][config_entry.entry_id]
        coordinator = entry_data["main_coordinator"]
        meraki_client = entry_data.get("api_client") or entry_data["meraki_client"]

    if not coordinator.data:
        return True

    ssids = coordinator.data.get("ssids", [])
    if asyncio.iscoroutine(ssids):
        ssids = await ssids

    text_entities = []
    for ssid in ssids:
        try:
            text_entities.append(
                MerakiSSIDNameText(coordinator, meraki_client, config_entry, ssid)
            )
        except Exception as err:
            _LOGGER.error(
                "Failed to initialize text entity for SSID %s: %s",
                ssid.get("name") if isinstance(ssid, dict) else "Unknown",
                err,
                exc_info=True,
            )

    if text_entities:
        async_add_entities(text_entities)

    return True
