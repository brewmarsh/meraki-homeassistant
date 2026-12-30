"""Switch platform for Meraki."""

from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.config import CONF_ENABLE_PORT_SENSORS
from custom_components.meraki_ha.const.integration import DOMAIN

from ..types import MerakiRuntimeData
from .setup_helpers import async_setup_switches

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up Meraki switch entities from a config entry."""
    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        coordinator = runtime_data.coordinator
        meraki_client = runtime_data.api_client
        discovery_service = runtime_data.discovery_service
    else:
        if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
            return False
        entry_data = hass.data[DOMAIN][config_entry.entry_id]
        coordinator = entry_data.get("switch_coordinator") or entry_data.get(
            "main_coordinator"
        )
        meraki_client = entry_data.get("api_client") or entry_data.get("meraki_client")
        discovery_service = entry_data["discovery_service"]

    if not meraki_client:
        _LOGGER.warning("Meraki client not available; skipping switch setup.")
        return False

    enable_ports = config_entry.options.get(CONF_ENABLE_PORT_SENSORS, False)
    seen_ids: set[str] = set()
    entities_to_add: list[SwitchEntity] = []

    def async_add_unique_entities(new_entities: list[SwitchEntity]) -> None:
        """Filter and collect unique switch entities."""
        for entity in new_entities:
            if entity.unique_id and entity.unique_id in seen_ids:
                _LOGGER.debug("Ignoring duplicate entity with ID %s", entity.unique_id)
                continue
            if entity.unique_id:
                seen_ids.add(entity.unique_id)
            entities_to_add.append(entity)

    discovery_entities = [
        entity
        for entity in discovery_service.all_entities
        if isinstance(entity, SwitchEntity)
        and (
            enable_ports
            or (
                "Port" not in entity.__class__.__name__
                and "PoE" not in entity.__class__.__name__
            )
        )
    ]

    if discovery_entities:
        async_add_unique_entities(discovery_entities)

    # Pass a copy of seen_ids to builders so pre-insertion inside builders
    # does not cause async_add_unique_entities to reject builder-created switches.
    builder_seen_ids = set(seen_ids)
    try:
        async_setup_switches(
            hass,
            config_entry,
            coordinator,
            meraki_client,
            async_add_unique_entities,
            added_entities=builder_seen_ids,
        )
    except Exception as err:
        _LOGGER.error("Failed to set up helper switch entities: %s", err, exc_info=True)

    if entities_to_add:
        async_add_entities(entities_to_add)

    return True
