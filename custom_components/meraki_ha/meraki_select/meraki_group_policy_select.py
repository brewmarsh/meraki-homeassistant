"""Select entity for controlling Meraki Group Policies."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiSelect

if TYPE_CHECKING:
    from ..coordinators import MerakiMainCoordinator
    from ..core.api import MerakiApiClientProtocol

_LOGGER = logging.getLogger(__name__)


class MerakiGroupPolicySelect(MerakiSelect):
    """Representation of a Meraki Group Policy select entity for an SSID."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        meraki_client: MerakiApiClientProtocol,
        config_entry: ConfigEntry,
        ssid_data: dict[str, Any],
    ) -> None:
        """Initialize the Meraki Group Policy select entity."""
        super().__init__(coordinator)
        self._meraki_client = meraki_client
        self._config_entry = config_entry
        self._network_id = ssid_data.get("networkId")
        self._ssid_number = ssid_data.get("number")
        self._ssid_name = ssid_data.get("name")

        self.entity_description = SelectEntityDescription(
            key=f"group_policy_{self._network_id}_{self._ssid_number}",
            name=f"SSID {self._ssid_name} Group Policy",
            icon="mdi:account-group",
        )

        self._attr_unique_id = (
            f"meraki-ssid-{self._network_id}-{self._ssid_number}-group-policy"
        )
        self._attr_current_option: str | None = None
        self._update_internal_state()

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return device information to link this entity to the network device."""
        from ..const.integration import DOMAIN

        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{self._network_id}")},
        )

    def _get_group_policies(self) -> list[dict[str, Any]]:
        """Get group policies for this network from static data."""
        return self.coordinator.static_data.get(
            f"group_policies_{self._network_id}", []
        )

    def _update_options(self) -> None:
        """Update available options from group policies."""
        policies = self._get_group_policies()
        options = ["Allowed", "Blocked"]
        for policy in policies:
            if name := policy.get("name"):
                options.append(name)
        self._attr_options = options

    def _resolve_current_option(self) -> str | None:
        """Compute current option from coordinator SSID data."""
        if not self._network_id or self._ssid_number is None:
            return None
        ssid_data = self.coordinator.get_ssid(self._network_id, self._ssid_number)
        if not ssid_data:
            return None

        default_policy = ssid_data.get("defaultPolicy")
        if default_policy in ("Allowed", "Blocked"):
            return default_policy

        if default_policy == "Group policy":
            group_policy_id = ssid_data.get("groupPolicyId")
            for policy in self._get_group_policies():
                if str(policy.get("groupPolicyId")) == str(group_policy_id):
                    return policy.get("name")

        return "Allowed"

    def _update_internal_state(self) -> None:
        """Update options and selected value unless a pending update is active."""
        self._update_options()
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return
        self._attr_current_option = self._resolve_current_option()

    async def async_select_option(self, option: str) -> None:
        """Change the selected option with optimistic UI and rollback."""
        payload: dict[str, Any] = {}

        if option in ("Allowed", "Blocked"):
            payload["defaultPolicy"] = option
        else:
            selected_policy = next(
                (p for p in self._get_group_policies() if p.get("name") == option),
                None,
            )
            if not selected_policy:
                raise ValueError(f"Invalid option: {option}")
            payload["defaultPolicy"] = "Group policy"
            payload["groupPolicyId"] = selected_policy["groupPolicyId"]

        async def _call() -> None:
            await self._meraki_client.wireless.update_network_wireless_ssid(
                network_id=str(self._network_id),
                number=str(self._ssid_number),
                **payload,
            )
            await self.coordinator.async_request_refresh()

        await async_optimistic_update(
            self,
            "_attr_current_option",
            option,
            _call,
            f"setting group policy to '{option}' for SSID {self._ssid_name}",
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_internal_state()
        self.async_write_ha_state()
