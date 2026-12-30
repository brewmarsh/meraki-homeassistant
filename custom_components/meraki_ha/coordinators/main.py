"""Main coordinator for the Meraki HA integration."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util

from ..core.api import MerakiApiClientProtocol
from ..core.errors import MerakiAuthenticationError
from ..core.models.device import MerakiDevice
from ..core.models.network import MerakiNetwork
from .base import MerakiBaseCoordinator

_LOGGER = logging.getLogger(__name__)


def _preserve_slow_poll_fields(
    devices: list[Any], previous_devices: dict[str, MerakiDevice]
) -> None:
    """Preserve slow-poll MT readings and firmware upgrades across fast polls."""
    for device in devices:
        if not isinstance(device, MerakiDevice) or not device.serial:
            continue
        prev = previous_devices.get(device.serial)
        if not prev:
            continue
        if device.readings is None and prev.readings is not None:
            device.readings = prev.readings
        if device.firmware_upgrades is None and prev.firmware_upgrades is not None:
            device.firmware_upgrades = prev.firmware_upgrades
        if device.button_press is None and prev.button_press is not None:
            device.button_press = prev.button_press


class MerakiMainCoordinator(MerakiBaseCoordinator[dict[str, Any]]):
    """A centralized coordinator for main Meraki organization and network data."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api_client: MerakiApiClientProtocol,
        static_data: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the main coordinator."""
        super().__init__(
            hass,
            entry,
            api_client,
            name="main",
            static_data=static_data,
        )
        self.last_successful_update: datetime | None = None
        self.last_successful_data: dict[str, Any] = {}

        self._last_slow_poll: float = 0.0
        self._slow_poll_interval: int = 600
        self._fast_poll_interval: timedelta = timedelta(seconds=30)
        self.update_interval = self._fast_poll_interval

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from API endpoint, apply filters, and handle exceptions."""
        try:
            data = await self._execute_update_cycle()
            updated = self.polling_manager.record_success()
            if updated and self.polling_manager.update_interval:
                self.update_interval = min(
                    self.polling_manager.update_interval, self._fast_poll_interval
                )
            return data
        except ConfigEntryAuthFailed:
            raise
        except MerakiAuthenticationError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Exception as err:
            _LOGGER.error("Error fetching Meraki main data: %s", err)
            updated = self.polling_manager.record_failure(err)
            self.apply_polling_update(updated)

            if "429" in str(err):
                raise UpdateFailed(f"Meraki API rate limit: {err}") from err
            stale_data, _ = self.update_processor.process_failure(
                err, self.last_successful_data
            )
            return stale_data

    async def _execute_update_cycle(self) -> dict[str, Any]:
        """Execute the tiered update cycle."""
        now = time.monotonic()
        is_slow_poll = (
            self._last_slow_poll == 0.0
            or (now - self._last_slow_poll) >= self._slow_poll_interval
        )

        if is_slow_poll:
            _LOGGER.debug("Executing Meraki slow poll (full refresh)")
            data = await self.data_fetch_manager.get_sensor_data(
                self.last_successful_data, timespan=self._slow_poll_interval
            )
            self._last_slow_poll = now
        else:
            _LOGGER.debug("Executing Meraki fast poll (status only)")
            data = await self.data_fetch_manager.get_device_data(
                self.last_successful_data
            )

        if not data:
            _LOGGER.warning("API call returned no data.")
            return self.last_successful_data

        if not is_slow_poll and "devices" in data:
            _preserve_slow_poll_fields(data["devices"], self.devices_by_serial)

        self._propagate_org_id(data)

        (
            self.devices_by_serial,
            self.networks_by_id,
            self.ssids_by_network_and_number,
            interval_changed,
        ) = await self.update_processor.process_success(data, self.data)

        if interval_changed and self.polling_manager.update_interval:
            self.update_interval = self.polling_manager.update_interval

        self.last_successful_update = dt_util.utcnow()
        self.last_successful_data = data
        return data

    def _propagate_org_id(self, data: dict[str, Any]) -> None:
        """Propagate organization_id to all networks and devices."""
        org_id = self.api.organization_id
        for network in data.get("networks", []):
            if isinstance(network, MerakiNetwork):
                network.organization_id = org_id
            elif isinstance(network, dict):
                network["organizationId"] = org_id

        for device in data.get("devices", []):
            if isinstance(device, MerakiDevice):
                device.organization_id = org_id
            elif isinstance(device, dict):
                device["organizationId"] = org_id
