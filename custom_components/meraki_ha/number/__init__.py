"""Number platform for Meraki."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.const.platform import PLATFORM_NUMBER
from custom_components.meraki_ha.types import MerakiRuntimeData

from .setup_helpers import async_setup_numbers

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up Meraki number entities from a config entry."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        coordinator = runtime_data.coordinator
    else:
        if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
            return False
        coordinator = hass.data[DOMAIN][config_entry.entry_id]["main_coordinator"]

    try:
        number_entities = async_setup_numbers(hass, config_entry, coordinator)

        _LOGGER.debug("Found %d number entities", len(number_entities))
        if number_entities:
            async_add_entities(number_entities)
    except Exception as err:
        _LOGGER.error(
            "Failed to set up Meraki number entities: %s",
            err,
            exc_info=True,
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, [PLATFORM_NUMBER])
