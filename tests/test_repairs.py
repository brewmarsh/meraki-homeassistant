"""Tests for Meraki HA repairs issue creation."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.repairs import async_create_api_key_issue


@pytest.mark.asyncio
async def test_async_create_api_key_issue_registers_repair(
    hass: HomeAssistant,
) -> None:
    """Verify async_create_api_key_issue creates a fixable persistent ERROR issue."""
    await async_create_api_key_issue(hass, "entry_abc")

    issue_reg = ir.async_get(hass)
    issue = issue_reg.async_get_issue(DOMAIN, "invalid_api_key")
    assert issue is not None
    assert issue.is_fixable is True
    assert issue.is_persistent is True
    assert issue.severity == ir.IssueSeverity.ERROR
    assert issue.translation_key == "invalid_api_key"
    assert issue.data == {"entry_id": "entry_abc"}
