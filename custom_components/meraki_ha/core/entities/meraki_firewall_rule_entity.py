"""Base entity for Meraki Firewall Rules."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo

from ...coordinators import MerakiMainCoordinator
from ...core.models.network import MerakiFirewallRule
from ...core.utils.naming_utils import standardize_device_name
from . import BaseMerakiEntity


class MerakiFirewallRuleEntity(BaseMerakiEntity):
    """Representation of a Meraki Firewall Rule."""

    def __init__(
        self,
        coordinator: MerakiMainCoordinator,
        config_entry: ConfigEntry,
        network_id: str,
        rule: MerakiFirewallRule,
        rule_index: int,
    ) -> None:
        """
        Initialize the firewall rule entity.

        Args:
        ----
            coordinator: The data update coordinator.
            config_entry: The config entry.
            network_id: The ID of the network.
            rule: The firewall rule.
            rule_index: The index of the rule.

        """
        super().__init__(
            coordinator=coordinator,
            config_entry=config_entry,
            network_id=network_id,
        )
        self._config_entry = config_entry
        self._rule = rule
        self._rule_index = rule_index
        if self._network_id is None:
            raise ValueError("Network ID cannot be None for a firewall rule entity")

        from ...helpers.device_info_helpers import resolve_via_device_id

        via_device_id = resolve_via_device_id(
            getattr(coordinator, "hass", None),
            (self._config_entry.domain, f"network_{network_id}"),
        )
        device_info_kwargs: dict[str, object] = {
            "identifiers": {
                (
                    self._config_entry.domain,
                    f"firewall_rule_{network_id}_{rule_index}",
                ),
            },
            "name": standardize_device_name(rule.comment),
            "manufacturer": "Cisco Meraki",
            "model": "L3 Firewall Rule",
        }
        if via_device_id is not None:
            device_info_kwargs["via_device_id"] = via_device_id
        self._attr_device_info = DeviceInfo(**device_info_kwargs)  # type: ignore[arg-type]

    @property
    def device_info(self) -> DeviceInfo | None:
        """Return the device info."""
        return self._attr_device_info
