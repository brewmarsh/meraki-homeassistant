"""Sensor platform for the Meraki Home Assistant integration."""

import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_ORG_SENSORS,
    CONF_ENABLE_PORT_SENSORS,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.types import MerakiRuntimeData

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Set up Meraki sensor entities from a config entry."""
    from ..discovery.entities import MerakiSignalStrengthSensor

    runtime_data = getattr(config_entry, "runtime_data", None)
    if isinstance(runtime_data, MerakiRuntimeData):
        discovery_service = runtime_data.discovery_service
    else:
        if config_entry.entry_id not in hass.data.get(DOMAIN, {}):
            return False
        entry_data = hass.data[DOMAIN][config_entry.entry_id]
        discovery_service = entry_data["discovery_service"]
    enable_ports = config_entry.options.get(CONF_ENABLE_PORT_SENSORS, False)

    # Entities have already been discovered in __init__.py
    sensor_entities = []
    for entity in discovery_service.all_entities:
        try:
            if not isinstance(entity, SensorEntity):
                continue

            # Filter port-related sensors
            if not enable_ports:
                class_name = entity.__class__.__name__
                # Special cases for port sensors
                if (
                    "Port" in class_name
                    or "PoE" in class_name
                    or "Uplink" in class_name
                ):
                    _LOGGER.debug("Skipping port-related sensor %s", entity.name)
                    continue

            # Skip Signal Strength sensors for MT devices as they use BLE
            if isinstance(entity, MerakiSignalStrengthSensor):
                device = getattr(entity, "_device", None)
                if device and device.model and device.model.startswith("MT"):
                    _LOGGER.debug(
                        "Skipping Signal Strength sensor for BLE device %s",
                        device.serial,
                    )
                    continue

            sensor_entities.append(entity)
        except Exception as err:
            _LOGGER.error("Error processing discovered sensor entity: %s", err)

    # Filter out organization sensors if disabled
    if not config_entry.options.get(CONF_ENABLE_ORG_SENSORS, True):
        _LOGGER.debug("Organization sensors are disabled.")
        filtered_entities = []
        for entity in sensor_entities:
            try:
                if "MerakiOrganization" in entity.__class__.__name__:
                    _LOGGER.debug("Skipping organization sensor %s", entity.name)
                    continue
                filtered_entities.append(entity)
            except Exception as err:
                _LOGGER.error("Error filtering organization sensor: %s", err)
        sensor_entities = filtered_entities

    if sensor_entities:
        async_add_entities(sensor_entities)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # Assuming that discovery_service.all_entities is cleared on unload
    return True  # Entities are handled by the main __init__.py unload logic.
