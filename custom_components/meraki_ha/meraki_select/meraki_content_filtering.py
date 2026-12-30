"""Select entity for controlling Meraki Content Filtering."""

from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from ..coordinators import MerakiMainCoordinator
from ..core.api import MerakiApiClientProtocol
from ..core.models.network import MerakiNetwork
from ..core.utils.data import ensure_list_of_strings
from ..core.utils.optimistic import async_optimistic_update
from ..entity import MerakiEntity
from ..helpers.device_info_helpers import resolve_device_info

_LOGGER = logging.getLogger(__name__)

CONTENT_FILTERING_PROFILE_TARGETS: dict[str, list[str]] = {
    "None": [],
    "Security": [
        "malware sites",
        "phishing and other frauds",
        "bot nets",
        "botnets",
    ],
    "Family": [
        "adult and pornography",
        "gambling",
        "nudity",
        "malware sites",
        "phishing and other frauds",
        "bot nets",
        "botnets",
    ],
    "Strict": [
        "adult and pornography",
        "illegal",
        "gambling",
        "hate and racism",
        "weapons",
        "violence",
        "keyloggers and monitoring",
        "spam urls",
        "malware sites",
        "phishing and other frauds",
        "bot nets",
        "botnets",
    ],
}


def _match_category_ids(
    target_names: list[str], valid_categories: list[dict[str, str]]
) -> list[str]:
    """Match profile target category names against Meraki API categories."""
    name_to_id = {cat["name"].lower(): cat["id"] for cat in valid_categories}
    resolved_ids: set[str] = set()
    for target in target_names:
        compact_target = target.replace(" ", "")
        for valid_name, valid_id in name_to_id.items():
            if target == valid_name or compact_target == valid_name.replace(" ", ""):
                resolved_ids.add(valid_id)
    return list(resolved_ids)


class MerakiContentFilteringSelect(MerakiEntity[MerakiMainCoordinator], SelectEntity):
    """Representation of a Meraki Content Filtering select entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = False

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        meraki_client: MerakiApiClientProtocol,
        config_entry: ConfigEntry,
        network_data: MerakiNetwork,
    ) -> None:
        """Initialize the Meraki Content Filtering select entity."""
        super().__init__(coordinator)
        self._meraki_client = meraki_client
        self._config_entry = config_entry
        self._network_data = network_data
        self._network_id = network_data.id

        self.entity_description = SelectEntityDescription(
            key=f"content_filtering_{self._network_id}",
            name=f"{network_data.name} Content Filter",
            icon="mdi:web-filter",
        )

        self._attr_unique_id = (
            f"meraki-network-{self._network_id}-content-filtering-profile"
        )
        self._attr_options = list(CONTENT_FILTERING_PROFILE_TARGETS.keys())
        self._attr_current_option: str | None = None
        self._update_internal_state()

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return device information to link this entity to the network device."""
        return resolve_device_info(
            entity_data=self._network_data,
            config_entry=self._config_entry,
        )

    def _compute_current_option(self) -> str | None:
        """Map blocked categories from coordinator data to a profile name."""
        if not self.coordinator.data or not self.coordinator.data.get(
            "content_filtering"
        ):
            return None

        content_filtering = self.coordinator.data["content_filtering"].get(
            self._network_id
        )
        if not content_filtering or not isinstance(content_filtering, dict):
            return None

        blocked_categories = ensure_list_of_strings(
            content_filtering.get("blockedUrlCategories", []), key_to_extract="id"
        )
        count = len(blocked_categories)
        if count == 0:
            return "None"
        if count <= 4:
            return "Security"
        if count <= 8:
            return "Family"
        return "Strict"

    def _update_internal_state(self) -> None:
        """Update selected option from coordinator unless pending."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            return
        self._attr_current_option = self._compute_current_option()

    async def async_select_option(self, option: str) -> None:
        """Change the selected option with optimistic UI and rollback."""
        if option not in CONTENT_FILTERING_PROFILE_TARGETS:
            raise ValueError(f"Invalid option: {option}")

        target_names = CONTENT_FILTERING_PROFILE_TARGETS[option]

        async def _call() -> None:
            appliance = self._meraki_client.appliance
            final_blocked_ids: list[str] = []
            if target_names:
                resp = (
                    await appliance.get_network_appliance_content_filtering_categories(
                        network_id=self._network_id
                    )
                )
                valid_categories = (
                    resp if isinstance(resp, list) else resp.get("categories", [])
                )
                final_blocked_ids = _match_category_ids(target_names, valid_categories)

            await appliance.update_network_appliance_content_filtering(
                network_id=self._network_id,
                blockedUrlCategories=final_blocked_ids,
            )
            await self.coordinator.async_request_refresh()

        await async_optimistic_update(
            self,
            "_attr_current_option",
            option,
            _call,
            f"setting content filtering profile to '{option}' for {self._network_id}",
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_internal_state()
        self.async_write_ha_state()
