"""Switch for a Meraki L3 Firewall Rule."""

from __future__ import annotations

import logging
from typing import Any, cast

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback

from ..coordinators import MerakiSwitchCoordinator
from ..core.entities.meraki_firewall_rule_entity import MerakiFirewallRuleEntity
from ..core.models.network import MerakiFirewallRule
from ..core.utils.entity_id_utils import get_firewall_rule_entity_id
from ..core.utils.optimistic import async_optimistic_update

_LOGGER = logging.getLogger(__name__)


class MerakiFirewallRuleSwitch(MerakiFirewallRuleEntity, SwitchEntity):
    """Representation of a Meraki L3 Firewall Rule switch."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: MerakiSwitchCoordinator,
        config_entry: ConfigEntry,
        network_id: str,
        rule: MerakiFirewallRule,
        rule_index: int,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, config_entry, network_id, rule, rule_index)
        if not self._network_id:
            raise ValueError("Network ID cannot be None for a firewall rule entity")
        self._attr_unique_id = get_firewall_rule_entity_id(
            self._network_id,
            self._rule_index,
        )
        self._attr_name = self._rule.comment or f"Rule {self._rule_index + 1}"
        self._update_internal_state()

    def _update_internal_state(self) -> None:
        """Update the internal state of the switch."""
        if self.unique_id and self.coordinator.is_pending(self.unique_id):
            _LOGGER.debug(
                "Not updating state for %s because a pending update is registered",
                self.unique_id,
            )
            return
        self._attr_is_on = self._rule.policy == "allow"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if not self.coordinator.data:
            return
        if self._network_id in self.coordinator.data.get("l3_firewall_rules", {}):
            rules = self.coordinator.data["l3_firewall_rules"][self._network_id]
            if isinstance(rules, list) and len(rules) > self._rule_index:
                self._rule = cast(MerakiFirewallRule, rules[self._rule_index])
                self._update_internal_state()
                self.async_write_ha_state()

    async def _async_set_policy(self, allow: bool) -> None:
        """Update firewall rule policy with optimistic UI and rollback."""
        policy = "allow" if allow else "deny"

        async def _call() -> None:
            if not self.coordinator.data or not self._network_id:
                return
            rules_by_net = self.coordinator.data.get("l3_firewall_rules", {})
            rules_objects = rules_by_net.get(self._network_id)
            if (
                not isinstance(rules_objects, list)
                or len(rules_objects) <= self._rule_index
            ):
                return
            rules_dicts = [
                r.to_api_dict() if hasattr(r, "to_api_dict") else dict(r)
                for r in rules_objects
            ]
            rules_dicts[self._rule_index]["policy"] = policy
            await self.coordinator.api.appliance.update_l3_firewall_rules(
                network_id=self._network_id,
                rules=rules_dicts,
            )

        await async_optimistic_update(
            self,
            "_attr_is_on",
            allow,
            _call,
            f"setting firewall rule {self._rule_index} policy to {policy}",
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on (allow)."""
        await self._async_set_policy(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off (deny)."""
        await self._async_set_policy(False)
