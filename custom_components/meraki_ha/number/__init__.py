"""Number platform for Meraki."""

from __future__ import annotations

import logging

from homeassistant.components.number import NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.types import MerakiRuntimeData

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up Meraki number entities from a config entry."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        discovery_service = runtime_data.discovery_service
    else:
        if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
            return False
        discovery_service = hass.data[DOMAIN][config_entry.entry_id][
            "discovery_service"
        ]

    number_entities = [
        entity
        for entity in discovery_service.all_entities
        if isinstance(entity, NumberEntity)
    ]
    _LOGGER.debug("Found %d number entities", len(number_entities))
    if number_entities:
        async_add_entities(number_entities)

    return True
