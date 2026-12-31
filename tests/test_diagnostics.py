"""Tests for Meraki HA diagnostics support and secret redaction."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import (
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork
from custom_components.meraki_ha.diagnostics import async_get_config_entry_diagnostics
from custom_components.meraki_ha.types import MerakiRuntimeData


def _sample_coordinator_data() -> dict[str, object]:
    """Build coordinator data containing every sensitive field to verify redaction."""
    return {
        "api_key": "raw-api-key",
        "webhook_secret": "wh-secret-val",
        "webhook_validator": "wh-validator-val",
        "webhook_url": "https://example.com/api/webhook/123",
        "ssids": [
            {
                "name": "Guest",
                "psk": "super-secret-psk",
                "passphrase": "secret-passphrase",
                "radiusServers": [{"host": "10.0.0.5", "secret": "rad-secret"}],
            }
        ],
        "networks": [
            MerakiNetwork(
                id="N_123",
                name="HQ",
                organization_id="ORG_999",
                product_types=["wireless"],
            )
        ],
        "devices": [
            MerakiDevice(
                serial="Q2XX-SECRET-SERIAL",
                mac="aa:bb:cc:dd:ee:ff",
                name="Office MX",
                model="MX68",
                network_id="N_123",
                lan_ip="192.168.1.1",
                public_ip="203.0.113.10",
                wan1_ip="203.0.113.10",
                wan2_ip="198.51.100.2",
                rtsp_url="rtsp://user:pass@192.168.1.50:9000/live",
            )
        ],
        "raw_payload": {
            "sharedSecret": "shared-sec",
            "shared_secret": "shared-sec-2",
            "ip": "10.1.2.3",
            "latitude": 42.123,
            "longitude": -88.456,
        },
    }


@pytest.mark.asyncio
async def test_diagnostics_via_runtime_data_redacts_all_secrets(
    hass: HomeAssistant,
) -> None:
    """Verify diagnostics uses entry.runtime_data and redacts all sensitive fields."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="diag_entry_1",
        data={
            CONF_MERAKI_API_KEY: "top-secret-api-key",
            CONF_MERAKI_ORG_ID: "ORG_999",
            "webhook_secret": "entry-wh-secret",
        },
    )
    entry.add_to_hass(hass)

    coordinator = MagicMock()
    coordinator.data = _sample_coordinator_data()
    entry.runtime_data = MerakiRuntimeData(
        api_client=MagicMock(),
        coordinator=coordinator,
        discovery_service=MagicMock(),
        camera_service=MagicMock(),
        control_service=MagicMock(),
        network_control_service=MagicMock(),
        switch_port_service=MagicMock(),
    )

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["config_entry"]["data"][CONF_MERAKI_API_KEY] == REDACTED
    assert result["config_entry"]["data"][CONF_MERAKI_ORG_ID] == REDACTED
    assert result["config_entry"]["data"]["webhook_secret"] == REDACTED

    coord_out = result["coordinator_data"]
    assert coord_out["api_key"] == REDACTED
    assert coord_out["webhook_secret"] == REDACTED
    assert coord_out["webhook_validator"] == REDACTED
    assert coord_out["webhook_url"] == REDACTED
    assert coord_out["ssids"][0]["psk"] == REDACTED
    assert coord_out["ssids"][0]["passphrase"] == REDACTED
    assert coord_out["ssids"][0]["radiusServers"] == REDACTED

    device_out = coord_out["devices"][0]
    assert device_out["serial"] == REDACTED
    assert device_out["mac"] == REDACTED
    assert device_out["lanIp"] == REDACTED
    assert device_out["publicIp"] == REDACTED
    assert device_out["wan1Ip"] == REDACTED
    assert device_out["wan2Ip"] == REDACTED
    assert device_out["rtspUrl"] == REDACTED

    raw = coord_out["raw_payload"]
    assert raw["sharedSecret"] == REDACTED
    assert raw["shared_secret"] == REDACTED
    assert raw["ip"] == REDACTED
    assert raw["latitude"] == REDACTED
    assert raw["longitude"] == REDACTED


@pytest.mark.asyncio
async def test_diagnostics_hass_data_fallback(hass: HomeAssistant) -> None:
    """Verify diagnostics falls back to hass.data when runtime_data is absent."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="diag_entry_legacy",
        data={CONF_MERAKI_API_KEY: "secret-key", CONF_MERAKI_ORG_ID: "ORG_1"},
    )
    entry.add_to_hass(hass)

    coordinator = MagicMock()
    coordinator.data = {"org_name": "Legacy Org", "psk": "hidden"}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"coordinator": coordinator}

    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["config_entry"]["data"][CONF_MERAKI_API_KEY] == REDACTED
    assert result["coordinator_data"]["org_name"] == "Legacy Org"
    assert result["coordinator_data"]["psk"] == REDACTED
