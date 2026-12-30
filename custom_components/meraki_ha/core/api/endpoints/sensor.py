"""Meraki API sensor endpoints."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from custom_components.meraki_ha.core.api.cache import async_timed_cache
from custom_components.meraki_ha.core.utils.api import handle_meraki_errors

if TYPE_CHECKING:
    from ..protocol import MerakiApiClientProtocol

_LOGGER = logging.getLogger(__name__)

_DEFAULT_SENSOR_METRICS: list[str] = [
    "apparentPower",
    "battery",
    "button",
    "co2",
    "current",
    "door",
    "downstreamPower",
    "frequency",
    "humidity",
    "noise",
    "pm25",
    "powerFactor",
    "realPower",
    "temperature",
    "tvoc",
    "voltage",
    "water",
]


def _is_not_found_error(err: Exception) -> bool:
    """Return True if an API error represents HTTP 404 (no MT sensors in org)."""
    return getattr(err, "status", None) == 404 or "404" in str(err)


class SensorEndpoints:
    """Sensor endpoints for the Meraki API."""

    def __init__(self, api_client: MerakiApiClientProtocol) -> None:
        """Initialize the sensor endpoints."""
        self._api_client = api_client

    @handle_meraki_errors
    async def create_device_sensor_command(
        self,
        serial: str,
        operation: str,
    ) -> dict[str, Any]:
        """Send a command to a sensor."""
        _LOGGER.debug("Sending command '%s' to sensor %s", operation, serial)
        return await self._api_client.run_async(
            self._api_client.dashboard.sensor.createDeviceSensorCommand,
            serial=serial,
            operation=operation,
        )

    @handle_meraki_errors
    @async_timed_cache(timeout=60)
    async def get_organization_sensor_readings_latest_for_serials(
        self,
        serials: list[str],
        metrics: list[str],
    ) -> list[dict[str, Any]]:
        """Return latest readings for specified metrics from a list of sensors."""
        if not serials:
            return []
        _LOGGER.debug(
            "Getting latest sensor readings for serials: %s, metrics: %s",
            serials,
            metrics,
        )
        try:
            result = await self._api_client.run_async(
                self._api_client.dashboard.sensor.getOrganizationSensorReadingsLatest,
                organizationId=self._api_client.organization_id,
                serials=serials,
                metrics=metrics,
                total_pages="all",
            )
        except Exception as err:
            if _is_not_found_error(err):
                _LOGGER.debug("No MT sensors found for organization (404)")
                return []
            raise
        return result if isinstance(result, list) else []

    @handle_meraki_errors
    @async_timed_cache(timeout=60)
    async def get_organization_sensor_readings_latest(
        self,
    ) -> list[dict[str, Any]]:
        """Return latest available readings for each metric from each sensor."""
        _LOGGER.debug(
            "Getting latest sensor readings for organization with metrics: %s",
            ", ".join(_DEFAULT_SENSOR_METRICS),
        )
        try:
            result = await self._api_client.run_async(
                self._api_client.dashboard.sensor.getOrganizationSensorReadingsLatest,
                organizationId=self._api_client.organization_id,
                metrics=_DEFAULT_SENSOR_METRICS,
                total_pages="all",
            )
        except Exception as err:
            if _is_not_found_error(err):
                _LOGGER.debug(
                    "Organization %s has no MT sensor devices (404); returning empty.",
                    self._api_client.organization_id,
                )
                return []
            raise
        return result if isinstance(result, list) else []

    @handle_meraki_errors
    async def get_device_sensor_relationships(
        self,
        serial: str,
    ) -> list[dict[str, Any]]:
        """Return the sensor relationships for a device."""
        _LOGGER.debug("Getting sensor relationships for device %s", serial)
        result = await self._api_client.run_async(
            self._api_client.dashboard.sensor.getDeviceSensorRelationships,
            serial=serial,
        )
        return result if isinstance(result, list) else []
