"""Unit tests for migrations, authentication, SSID status calculator, and DeviceInfo helpers."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from meraki.exceptions import APIError as MerakiSDKAPIError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.authentication import (
    MerakiAuthentication,
    validate_meraki_credentials,
)
from custom_components.meraki_ha.const.config import CONF_MERAKI_API_KEY
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.errors import (
    InvalidOrgID,
    MerakiAuthenticationError,
    MerakiConnectionError,
)
from custom_components.meraki_ha.helpers.device_info_helpers import (
    async_register_parent_devices,
    resolve_device_info,
    resolve_organization_device_info,
    resolve_via_device_id,
)
from custom_components.meraki_ha.helpers.migrations import (
    _get_new_unique_id,
    async_cleanup_ghost_devices,
    async_migrate_entities,
    async_migrate_entry,
)
from custom_components.meraki_ha.helpers.ssid_status_calculator import (
    SsidStatusCalculator,
)


def test_unique_id_migration_patterns() -> None:
    """Test all legacy unique_id regex patterns."""
    assert _get_new_unique_id("ssid-N_1-0-enabled-switch") == "N_1ssid0_enabled_switch"
    assert _get_new_unique_id("meraki-ssid-N_1-0-rf-profile") == "N_1ssid0_rf_profile"
    assert _get_new_unique_id("ssid-N_1-0_name_text") == "N_1ssid0_name_text"
    assert (
        _get_new_unique_id("meraki-adult-content-filtering-N_1-0")
        == "N_1ssid0_adult_content_filtering"
    )
    assert _get_new_unique_id("ssid-N_1-0-clients") == "N_1ssid0_clients"
    assert _get_new_unique_id("N_123_0_walled_garden") == "N_123ssid0_walled_garden"
    assert _get_new_unique_id("unrelated_id") is None


async def test_migrate_entry_entities_and_ghost_devices(hass: HomeAssistant) -> None:
    """Test entry version migration, entity unique_id migration, and ghost device cleanup."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        data={"meraki_api_key": "k1"},
    )
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry) is True
    assert entry.version == 3
    assert entry.data[CONF_MERAKI_API_KEY] == "k1"

    ent_reg = er.async_get(hass)
    e1 = ent_reg.async_get_or_create(
        "switch", DOMAIN, "ssid-N_1-0-enabled-switch", config_entry=entry
    )
    # Pre-create collision to exercise ValueError path
    ent_reg.async_get_or_create(
        "sensor", DOMAIN, "N_1ssid0_clients", config_entry=entry
    )
    ent_reg.async_get_or_create(
        "sensor", DOMAIN, "ssid-N_1-0-clients", config_entry=entry
    )

    await async_migrate_entities(hass, entry.entry_id)
    migrated = ent_reg.async_get(e1.entity_id)
    assert migrated is not None and migrated.unique_id == "N_1ssid0_enabled_switch"

    dev_reg = dr.async_get(hass)
    ghost = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "N_1:ssid:0")},
        name="Old SSID",
    )
    keep = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "network_N_1")},
        name="Site: HQ",
    )
    await async_cleanup_ghost_devices(hass, entry.entry_id)
    assert dev_reg.async_get(ghost.id) is None
    assert dev_reg.async_get(keep.id) is not None


async def test_authentication_all_paths(hass: HomeAssistant) -> None:
    """Cover MerakiAuthentication happy paths, SDK error mapping, and exceptions."""
    client = MagicMock()
    client.dashboard = MagicMock()
    client.async_setup = AsyncMock()
    client.async_close = AsyncMock()
    client.organization.get_organizations = AsyncMock(return_value=[{"id": "1"}])
    client.organization.get_organization = AsyncMock(return_value={"name": "Acme"})

    with patch(
        "custom_components.meraki_ha.core.api.create_api_client", return_value=client
    ):
        res_orgs = await validate_meraki_credentials(hass, "key")
        assert res_orgs == {"valid": True, "organizations": [{"id": "1"}]}

        res_org = await validate_meraki_credentials(hass, "key", "org_1")
        assert res_org == {"valid": True, "org_name": "Acme"}

        # Empty org list -> ConfigEntryAuthFailed
        client.organization.get_organizations = AsyncMock(return_value=[])
        with pytest.raises(ConfigEntryAuthFailed):
            await validate_meraki_credentials(hass, "key")

        # Missing org name -> InvalidOrgID
        client.organization.get_organization = AsyncMock(return_value={})
        with pytest.raises(InvalidOrgID):
            await validate_meraki_credentials(hass, "key", "org_1")

        # Dashboard None -> MerakiConnectionError
        client.dashboard = None
        with pytest.raises(MerakiConnectionError):
            await validate_meraki_credentials(hass, "key", "org_1")
        client.dashboard = MagicMock()

        # MerakiAuthenticationError, MerakiConnectionError (404 & generic), ValueError, generic
        client.organization.get_organization = AsyncMock(
            side_effect=MerakiAuthenticationError("bad")
        )
        with pytest.raises(ConfigEntryAuthFailed):
            await validate_meraki_credentials(hass, "key", "org_1")

        client.organization.get_organization = AsyncMock(
            side_effect=MerakiConnectionError("404 not found")
        )
        with pytest.raises(InvalidOrgID):
            await validate_meraki_credentials(hass, "key", "org_1")

        client.organization.get_organization = AsyncMock(
            side_effect=MerakiConnectionError("timeout")
        )
        with pytest.raises(MerakiConnectionError):
            await validate_meraki_credentials(hass, "key", "org_1")

        client.organization.get_organization = AsyncMock(side_effect=ValueError("bad"))
        with pytest.raises(ValueError):
            await validate_meraki_credentials(hass, "key", "org_1")

        client.organization.get_organization = AsyncMock(
            side_effect=RuntimeError("boom")
        )
        with pytest.raises(ConfigEntryAuthFailed):
            await validate_meraki_credentials(hass, "key", "org_1")

    # _handle_sdk_error status codes 401, 403, 404, 500
    auth = MerakiAuthentication(hass, "key", "org_1")
    for status, exc_cls in [
        (401, ConfigEntryAuthFailed),
        (403, ConfigEntryAuthFailed),
        (404, InvalidOrgID),
        (500, ConfigEntryAuthFailed),
    ]:
        resp = MagicMock(status_code=status, reason="err", text="err")
        resp.json.return_value = {"errors": ["err"]}
        sdk_err = MerakiSDKAPIError({"tags": ["t"], "operation": "op"}, resp)
        with pytest.raises(exc_cls):
            auth._handle_sdk_error(sdk_err)


def test_ssid_status_calculator() -> None:
    """Cover every branch of SsidStatusCalculator."""
    assert SsidStatusCalculator.calculate_ssid_status([], []) == []
    missing_devs = SsidStatusCalculator.calculate_ssid_status([{"name": "A"}, "bad"], None)  # type: ignore[list-item]
    assert missing_devs[0]["status"] == "unknown_device_data_missing"

    devices = [
        "bad",
        {"model": "MS220", "status": "online"},
        {"model": "MR46", "status": "online", "tags": ["Office"]},
        {"model": "MR46", "status": "offline", "tags": ["Office", "Guest"]},
        {"model": "MR46", "status": 123, "tags": []},
    ]
    ssids = [
        "bad",
        {"name": "Off", "enabled": False, "networkId": "N1"},
        {"name": "NoNet", "enabled": True},
        {"name": "NoMatch", "enabled": True, "networkId": "N1", "tags": ["Warehouse"]},
        {"name": "Partial", "enabled": True, "networkId": "N1", "tags": ["office"]},
        {"name": "Offline", "enabled": True, "networkId": "N1", "tags": ["guest"]},
        {"name": "All", "enabled": True, "networkId": "N1"},
    ]
    res = SsidStatusCalculator.calculate_ssid_status(ssids, devices)  # type: ignore[arg-type]
    statuses = {s["name"]: s["status"] for s in res}
    assert statuses == {
        "Off": "disabled",
        "NoNet": "unknown",
        "NoMatch": "no_matching_devices",
        "Partial": "partially_online",
        "Offline": "offline",
        "All": "partially_online",
    }

    # All online case
    res2 = SsidStatusCalculator.calculate_ssid_status(
        [{"name": "Up", "enabled": True, "networkId": "N1"}],
        [{"model": "MR46", "status": "online"}],
    )
    assert res2[0]["status"] == "online"


@dataclass
class _DummySsid:
    number: int
    networkId: str


async def test_device_info_helpers(hass: HomeAssistant) -> None:
    """Cover resolve_organization_device_info, via_device_id, parent pre-registration, and resolve_device_info."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    org_info = resolve_organization_device_info("1", "Acme")
    assert org_info.identifiers is not None and (DOMAIN, "org_1") in org_info.identifiers

    assert resolve_via_device_id(None, (DOMAIN, "x")) is None
    assert resolve_via_device_id(hass, None) is None

    # Pre-register parent network & physical device
    async_register_parent_devices(hass, entry, None)
    async_register_parent_devices(
        hass,
        entry,
        {
            "networks": [
                {"id": "N1", "name": "Site: HQ", "productTypes": ["wireless"]},
                {"id": "N2", "name": "Branch", "productTypes": ["appliance"]},
            ],
            "devices": [
                {
                    "serial": "AP1",
                    "name": "AP 1",
                    "model": "MR46",
                    "networkId": "N1",
                    "firmware": "30.1",
                }
            ],
        },
    )

    # Resolve with config_entry_id and without
    net_dev_id = resolve_via_device_id(hass, (DOMAIN, "network_N1"), entry.entry_id)
    assert net_dev_id is not None
    assert resolve_via_device_id(hass, (DOMAIN, "AP1")) is not None

    # Fallback branches in resolve_via_device_id
    with patch(
        "custom_components.meraki_ha.helpers.device_info_helpers.dr.async_get",
        side_effect=RuntimeError("no reg"),
    ):
        assert resolve_via_device_id(hass, (DOMAIN, "AP1")) is None

    legacy_reg = SimpleNamespace(
        async_get_device=MagicMock(return_value=SimpleNamespace(id="legacy_id"))
    )
    with patch(
        "custom_components.meraki_ha.helpers.device_info_helpers.dr.async_get",
        return_value=legacy_reg,
    ):
        assert resolve_via_device_id(hass, (DOMAIN, "AP1")) == "legacy_id"

    # resolve_device_info: SSID dataclass, ssid_data override, client, network, physical, unknown
    assert resolve_device_info(_DummySsid(0, "N1"), entry) is not None  # type: ignore[arg-type]
    assert resolve_device_info({}, entry, ssid_data={"number": 1}) is None
    client_info = resolve_device_info(
        {"mac": "aa:bb:cc:dd:ee:ff", "recentDeviceSerial": "AP1", "description": "Phone"},
        entry,
        hass=hass,
    )
    assert client_info is not None and client_info.via_device_id is not None
    assert resolve_device_info({"unknown": True}, entry) is None
