"""Integration and regression tests for Phase 1 & 2 HA 2026 modernization fixes."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.api.websocket import async_setup_websocket_api
from custom_components.meraki_ha.const.config import (
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.errors import (
    MerakiAuthenticationError,
    MerakiConnectionError,
)
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.diagnostics import async_get_config_entry_diagnostics
from custom_components.meraki_ha.discovery.handlers.universal import UniversalHandler
from custom_components.meraki_ha.meraki_select.meraki_group_policy_select import (
    MerakiGroupPolicySelect,
)
from custom_components.meraki_ha.sensor.device.meraki_mt_base import MerakiMtSensor
from custom_components.meraki_ha.switch.meraki_ssid_device_switch import (
    MerakiSSIDEnabledSwitch,
)
from custom_components.meraki_ha.types import MerakiRuntimeData
from custom_components.meraki_ha.webhook import (
    _is_local_hostname,
    async_handle_webhook,
)


async def test_full_entry_setup_and_unload_lifecycle(
    hass: HomeAssistant, mock_http: None, mock_frontend: None
) -> None:
    """Verify full async_setup_entry -> runtime_data -> platforms -> async_unload_entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_MERAKI_API_KEY: "secret-api-key",
            CONF_MERAKI_ORG_ID: "org-123",
        },
        entry_id="lifecycle_entry_id",
    )
    entry.add_to_hass(hass)

    mock_api_client = MagicMock()
    mock_api_client.organization_id = "org-123"
    mock_api_client.async_setup = AsyncMock()
    mock_api_client.async_close = AsyncMock()
    mock_api_client.register_webhook = AsyncMock(return_value=[])
    mock_api_client.unregister_webhook = AsyncMock()

    mock_dfm = MagicMock()
    mock_dfm.get_sensor_data = AsyncMock(
        return_value={"networks": [], "devices": [], "ssids": [], "clients": []}
    )
    mock_dfm.get_device_data = AsyncMock(
        return_value={"networks": [], "devices": [], "ssids": [], "clients": []}
    )

    with (
        patch(
            "custom_components.meraki_ha.create_meraki_client",
            return_value=mock_api_client,
        ),
        patch(
            "custom_components.meraki_ha.coordinators.base.DataFetchManager",
            return_value=mock_dfm,
        ),
        patch(
            "custom_components.meraki_ha.setup_helpers.async_register_webhook",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.meraki_ha.webhook.webhook.async_unregister",
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED
        assert isinstance(entry.runtime_data, MerakiRuntimeData)
        assert entry.runtime_data.api_client is mock_api_client
        webhook_id = entry.runtime_data.webhook_id
        assert webhook_id is not None
        assert webhook_id in hass.data[DOMAIN]

        # Diagnostics uses runtime_data and redacts secrets
        diag = await async_get_config_entry_diagnostics(hass, entry)
        assert diag["config_entry"]["data"]["api_key"] == "**REDACTED**"
        assert diag["config_entry"]["data"]["webhook_secret"] == "**REDACTED**"
        assert diag["config_entry"]["data"]["webhook_validator"] == "**REDACTED**"

        # Unload cleans up client, webhook (using entry.entry_id!), and hass.data
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.NOT_LOADED
        mock_api_client.async_close.assert_awaited_once()
        mock_api_client.unregister_webhook.assert_awaited_once_with(entry.entry_id)
        assert webhook_id not in hass.data[DOMAIN]


async def test_setup_entry_connection_error_retries(hass: HomeAssistant) -> None:
    """Verify MerakiConnectionError raises ConfigEntryNotReady (SETUP_RETRY)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_MERAKI_API_KEY: "key", CONF_MERAKI_ORG_ID: "org"},
    )
    entry.add_to_hass(hass)

    mock_api_client = MagicMock()
    mock_api_client.async_setup = AsyncMock(side_effect=MerakiConnectionError("down"))
    mock_api_client.async_close = AsyncMock()

    with patch(
        "custom_components.meraki_ha.create_meraki_client",
        return_value=mock_api_client,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_RETRY
        mock_api_client.async_close.assert_awaited_once()


async def test_setup_entry_auth_error_triggers_reauth(hass: HomeAssistant) -> None:
    """Verify MerakiAuthenticationError raises ConfigEntryAuthFailed (SETUP_ERROR)."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_MERAKI_API_KEY: "bad", CONF_MERAKI_ORG_ID: "org"},
    )
    entry.add_to_hass(hass)

    mock_api_client = MagicMock()
    mock_api_client.async_setup = AsyncMock(
        side_effect=MerakiAuthenticationError("401")
    )
    mock_api_client.async_close = AsyncMock()

    with patch(
        "custom_components.meraki_ha.create_meraki_client",
        return_value=mock_api_client,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_ERROR
        mock_api_client.async_close.assert_awaited_once()


def test_ssid_switch_does_not_expose_psk() -> None:
    """Verify plaintext Wi-Fi PSK is never exposed in entity attributes."""
    coordinator = MagicMock()
    coordinator.data = {}
    coordinator.get_ssid.return_value = {
        "number": 0,
        "name": "CorpWiFi",
        "networkId": "N_1",
        "enabled": True,
        "psk": "super-secret-wifi-password",
        "authMode": "psk",
    }
    entry = MagicMock()
    entry.options = {}
    switch = MerakiSSIDEnabledSwitch(
        coordinator=coordinator,
        meraki_client=MagicMock(),
        config_entry=entry,
        ssid_data=coordinator.get_ssid.return_value,
    )
    attrs = switch.extra_state_attributes
    assert "psk" not in attrs
    assert "super-secret-wifi-password" not in str(attrs)


def test_webhook_local_hostname_cidr_checks() -> None:
    """Verify _is_local_hostname handles loopback/link-local/RFC1918 accurately."""
    assert _is_local_hostname("localhost") is True
    assert _is_local_hostname("LOCALHOST") is True
    assert _is_local_hostname("127.0.0.1") is True
    assert _is_local_hostname("::1") is True
    assert _is_local_hostname("169.254.169.254") is True
    assert _is_local_hostname("172.16.0.1") is True
    assert _is_local_hostname("192.168.1.10") is True
    assert _is_local_hostname("10.0.0.5") is True
    # Public 172.x outside 172.16.0.0/12 must NOT be falsely rejected
    assert _is_local_hostname("172.67.10.20") is False
    assert _is_local_hostname("example.com") is False


async def test_webhook_non_dict_json_returns_400(hass: HomeAssistant) -> None:
    """Verify valid non-object JSON payload returns HTTP 400 instead of 500."""
    request = AsyncMock()
    request.method = "POST"
    request.json = AsyncMock(return_value=["not", "a", "dict"])
    response = await async_handle_webhook(hass, "wh_id", request)
    assert response is not None
    assert response.status == 400


async def test_ws_rejects_cross_domain_entry_update(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Verify ws_update_options cannot modify another integration's ConfigEntry."""
    await async_setup_component(hass, "websocket_api", {})
    async_setup_websocket_api(hass)

    foreign_entry = MockConfigEntry(
        domain="other_integration",
        entry_id="foreign_entry_id",
        options={"untouched": True},
    )
    foreign_entry.add_to_hass(hass)

    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "meraki_ha/update_options",
            "config_entry_id": "foreign_entry_id",
            "options": {"pwned": True},
        }
    )
    resp = await client.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "not_found"
    assert foreign_entry.options == {"untouched": True}


def test_universal_handler_prefix_capability_matching() -> None:
    """Verify real Meraki models match prefix entries in DEVICE_CAPABILITIES."""
    assert "uplinks" in UniversalHandler._resolve_capabilities("MX64")
    assert "switch_ports" in UniversalHandler._resolve_capabilities("MS120-8LP")
    assert "camera_stream" in UniversalHandler._resolve_capabilities("MV12WE")
    assert MerakiGroupPolicySelect is not None


def test_mt_sensor_does_not_cross_contaminate_unrelated_metrics() -> None:
    """Verify missing MT metric returns None instead of reading door_open/energy."""
    coordinator = MagicMock()
    coordinator.data = {}
    device = MerakiDevice(serial="Q3MT-0001", model="MT20", name="Door Sensor")
    device.door_open = True  # type: ignore[attr-defined]
    device.readings = []
    sensor = MerakiMtSensor(
        coordinator=coordinator,
        device=device,
        entity_description=SensorEntityDescription(key="battery", name="Battery"),
    )
    assert sensor.native_value is None
