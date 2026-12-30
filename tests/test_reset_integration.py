"""Tests for scripts/reset_integration.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts import reset_integration


def test_build_form_payload_user_and_org(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test user and org steps resolve API key and organization ID."""
    monkeypatch.setattr(reset_integration, "MERAKI_API_KEY", "test-api-key")
    monkeypatch.setattr(reset_integration, "MERAKI_ORG_ID", "org-123")

    user_payload = reset_integration._build_form_payload(
        "user",
        {"data_schema": [{"name": "api_key", "required": True}]},
    )
    assert user_payload == {"api_key": "test-api-key"}

    org_payload = reset_integration._build_form_payload(
        "org",
        {"data_schema": [{"name": "organization_id", "required": True}]},
    )
    assert org_payload == {"organization_id": "org-123"}


def test_build_form_payload_networks_selects_all_options() -> None:
    """Test networks step extracts all network IDs from select selector options."""
    step = {
        "type": "form",
        "step_id": "networks",
        "data_schema": [
            {
                "name": "enabled_networks",
                "required": True,
                "selector": {
                    "select": {
                        "options": [
                            {"label": "Home", "value": "N_1"},
                            {"label": "Office", "value": "N_2"},
                        ],
                        "multiple": True,
                    }
                },
            }
        ],
    }

    payload = reset_integration._build_form_payload("networks", step)
    assert payload == {"enabled_networks": ["N_1", "N_2"]}


def test_extract_select_option_values_handles_strings() -> None:
    """Test select option extraction also supports plain string options."""
    field = {"selector": {"select": {"options": ["N_1", "N_2"]}}}
    assert reset_integration._extract_select_option_values(field) == ["N_1", "N_2"]


@pytest.mark.asyncio
async def test_process_flow_steps_fails_fast_on_form_errors() -> None:
    """Test form step with validation errors aborts instead of looping."""
    session = MagicMock()
    step = {
        "type": "form",
        "step_id": "networks",
        "errors": {"base": "no_networks"},
        "data_schema": [],
    }

    with patch.object(
        reset_integration, "_handle_form_step", new=AsyncMock()
    ) as mock_submit:
        result = await reset_integration._process_flow_steps(session, step, "flow-1")

    assert result is False
    mock_submit.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_with_restart_fallback_retries_after_restart() -> None:
    """Test failed initial delete restarts HA and retries deletion."""
    session = MagicMock()

    with (
        patch.object(
            reset_integration,
            "delete_existing_entries",
            new=AsyncMock(side_effect=[False, True]),
        ) as mock_delete,
        patch.object(
            reset_integration,
            "restart_homeassistant",
            new=AsyncMock(return_value=True),
        ) as mock_restart,
    ):
        result = await reset_integration._delete_with_restart_fallback(session)

    assert result is True
    assert mock_delete.await_count == 2
    mock_restart.assert_awaited_once_with(session)


@pytest.mark.asyncio
async def test_delete_with_restart_fallback_skips_restart_when_first_delete_succeeds() -> (
    None
):
    """Test successful initial delete does not trigger an extra restart."""
    session = MagicMock()

    with (
        patch.object(
            reset_integration,
            "delete_existing_entries",
            new=AsyncMock(return_value=True),
        ) as mock_delete,
        patch.object(
            reset_integration,
            "restart_homeassistant",
            new=AsyncMock(return_value=True),
        ) as mock_restart,
    ):
        result = await reset_integration._delete_with_restart_fallback(session)

    assert result is True
    mock_delete.assert_awaited_once_with(session)
    mock_restart.assert_not_awaited()


@pytest.mark.asyncio
async def test_wait_for_restart_waits_for_shutdown_then_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test restart wait does not return early while HA is still shutting down."""
    session = MagicMock()
    monkeypatch.setattr(reset_integration, "SHUTDOWN_CHECK_INTERVAL", 0)
    monkeypatch.setattr(reset_integration, "STARTUP_CHECK_INTERVAL", 0)

    # Sequence: still RUNNING before exit -> STOPPING -> offline -> STARTING -> RUNNING
    probe_results = [
        (True, "RUNNING", True),
        (True, "STOPPING", True),
        (False, None, False),
        (True, "STARTING", True),
        (True, "RUNNING", False),
        (True, "RUNNING", True),
    ]

    with (
        patch.object(
            reset_integration,
            "_probe_ha_state",
            new=AsyncMock(side_effect=probe_results),
        ) as mock_probe,
        patch.object(reset_integration.asyncio, "sleep", new=AsyncMock()),
    ):
        result = await reset_integration._wait_for_restart(session)

    assert result is True
    assert mock_probe.await_count == len(probe_results)
