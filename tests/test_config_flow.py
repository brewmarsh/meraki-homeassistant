"""Test the Meraki HA config flow and options flow (100% coverage)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries, setup
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_CAMERA_ENTITIES,
    CONF_ENABLE_DEVICE_STATUS,
    CONF_ENABLE_VPN_MANAGEMENT,
    CONF_ENABLED_NETWORKS,
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.errors import (
    MerakiAuthenticationError,
    MerakiConnectionError,
)


async def test_form(hass: HomeAssistant) -> None:
    """Test the complete multi-step config flow happy path."""
    await setup.async_setup_component(hass, "persistent_notification", {})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    with (
        patch("custom_components.meraki_ha.core.api.create_api_client") as mock_create,
        patch(
            "custom_components.meraki_ha.async_setup_entry",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_setup_entry,
    ):
        mock_client = AsyncMock()
        mock_create.return_value = mock_client
        mock_client.get_organizations = AsyncMock(
            return_value=[{"id": "test-org-id", "name": "Test Org"}]
        )
        mock_client.organization.get_organization_networks = AsyncMock(
            return_value=[{"id": "test-net-id", "name": "Test Network"}]
        )

        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MERAKI_API_KEY: "test-api-key"}
        )
        await hass.async_block_till_done()
        assert result2["type"] == FlowResultType.FORM
        assert result2["step_id"] == "org"

        result3 = await hass.config_entries.flow.async_configure(
            result2["flow_id"], {CONF_MERAKI_ORG_ID: "test-org-id"}
        )
        await hass.async_block_till_done()
        assert result3["type"] == FlowResultType.FORM
        assert result3["step_id"] == "networks"

        result4 = await hass.config_entries.flow.async_configure(
            result3["flow_id"], {CONF_ENABLED_NETWORKS: ["test-net-id"]}
        )
        await hass.async_block_till_done()

    assert result4["type"] == FlowResultType.CREATE_ENTRY
    assert result4["title"] == "Cisco Meraki"
    assert result4["data"] == {
        CONF_MERAKI_API_KEY: "test-api-key",
        CONF_MERAKI_ORG_ID: "test-org-id",
        CONF_ENABLED_NETWORKS: ["test-net-id"],
    }
    assert len(mock_setup_entry.mock_calls) == 1
    assert mock_client.async_close.await_count == 2


@pytest.mark.parametrize(
    ("side_effect", "orgs_return", "expected_error"),
    [
        (MerakiAuthenticationError("bad key"), None, "invalid_auth"),
        (MerakiConnectionError("timeout"), None, "cannot_connect"),
        (RuntimeError("unexpected"), None, "cannot_connect"),
        (None, [], "no_orgs"),
    ],
)
async def test_user_step_errors(
    hass: HomeAssistant,
    side_effect: Exception | None,
    orgs_return: list[dict[str, str]] | None,
    expected_error: str,
) -> None:
    """Test all error branches in async_step_user."""
    await setup.async_setup_component(hass, "persistent_notification", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    mock_client = AsyncMock()
    if side_effect is not None:
        mock_client.get_organizations = AsyncMock(side_effect=side_effect)
    else:
        mock_client.get_organizations = AsyncMock(return_value=orgs_return)

    with patch(
        "custom_components.meraki_ha.core.api.create_api_client",
        return_value=mock_client,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MERAKI_API_KEY: "test-api-key"}
        )

    assert result2["type"] == FlowResultType.FORM
    assert result2["step_id"] == "user"
    assert result2["errors"] == {"base": expected_error}
    mock_client.async_close.assert_awaited_once()


async def test_org_step_aborts_when_already_configured(hass: HomeAssistant) -> None:
    """Test org step aborts if unique_id is already configured."""
    existing = MockConfigEntry(
        domain=DOMAIN,
        unique_id="test-org-id",
        data={CONF_MERAKI_API_KEY: "key", CONF_MERAKI_ORG_ID: "test-org-id"},
    )
    existing.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    mock_client = AsyncMock()
    mock_client.get_organizations = AsyncMock(
        return_value=[{"id": "test-org-id", "name": "Test Org"}]
    )

    with patch(
        "custom_components.meraki_ha.core.api.create_api_client",
        return_value=mock_client,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MERAKI_API_KEY: "test-api-key"}
        )
        result3 = await hass.config_entries.flow.async_configure(
            result2["flow_id"], {CONF_MERAKI_ORG_ID: "test-org-id"}
        )

    assert result3["type"] == FlowResultType.ABORT
    assert result3["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("side_effect", "networks_return", "expected_error"),
    [
        (None, [], "no_networks"),
        (MerakiAuthenticationError("bad"), None, "invalid_auth"),
        (MerakiConnectionError("down"), None, "cannot_connect"),
        (RuntimeError("boom"), None, "cannot_connect"),
    ],
)
async def test_networks_step_errors(
    hass: HomeAssistant,
    side_effect: Exception | None,
    networks_return: list[dict[str, str]] | None,
    expected_error: str,
) -> None:
    """Test all error branches in async_step_networks."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    mock_client = AsyncMock()
    mock_client.get_organizations = AsyncMock(
        return_value=[{"id": "org-1", "name": "Org 1"}]
    )
    if side_effect is not None:
        mock_client.organization.get_organization_networks = AsyncMock(
            side_effect=side_effect
        )
    else:
        mock_client.organization.get_organization_networks = AsyncMock(
            return_value=networks_return
        )

    with patch(
        "custom_components.meraki_ha.core.api.create_api_client",
        return_value=mock_client,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MERAKI_API_KEY: "test-api-key"}
        )
        result3 = await hass.config_entries.flow.async_configure(
            result2["flow_id"], {CONF_MERAKI_ORG_ID: "org-1"}
        )

    assert result3["type"] == FlowResultType.FORM
    assert result3["step_id"] == "networks"
    assert result3["errors"] == {"base": expected_error}


async def test_options_flow_all_menu_steps(hass: HomeAssistant) -> None:
    """Test all four options flow menu branches preserve and merge options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_MERAKI_API_KEY: "test-api-key"},
        options={},
        entry_id="test_entry_id",
    )
    entry.add_to_hass(hass)

    steps_and_inputs = [
        ("general", {"scan_interval": "300", "enable_device_tracker": True}),
        ("sensors", {CONF_ENABLE_DEVICE_STATUS: False}),
        ("cameras", {CONF_ENABLE_CAMERA_ENTITIES: False}),
        ("advanced", {CONF_ENABLE_VPN_MANAGEMENT: True}),
    ]

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload",
        new_callable=AsyncMock,
        return_value=None,
    ):
        for step_id, user_input in steps_and_inputs:
            init_res = await hass.config_entries.options.async_init(entry.entry_id)
            assert init_res["type"] == FlowResultType.MENU
            assert init_res["step_id"] == "init"

            form_res = await hass.config_entries.options.async_configure(
                init_res["flow_id"], user_input={"next_step_id": step_id}
            )
            assert form_res["type"] == FlowResultType.FORM
            assert form_res["step_id"] == step_id

            save_res = await hass.config_entries.options.async_configure(
                form_res["flow_id"], user_input=user_input
            )
            await hass.async_block_till_done()
            assert save_res["type"] == FlowResultType.CREATE_ENTRY

    assert entry.options["scan_interval"] == "300"
    assert entry.options[CONF_ENABLE_DEVICE_STATUS] is False
    assert entry.options[CONF_ENABLE_CAMERA_ENTITIES] is False
    assert entry.options[CONF_ENABLE_VPN_MANAGEMENT] is True


async def test_update_listener(hass: HomeAssistant) -> None:
    """Test the update listener triggers reload."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="test_entry_id")
    entry.add_to_hass(hass)
    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload",
        new_callable=AsyncMock,
        return_value=None,
    ) as mock_reload:
        from custom_components.meraki_ha import update_listener

        await update_listener(hass, entry)

    mock_reload.assert_called_once_with(entry.entry_id)
