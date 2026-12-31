"""Unit tests for IPSKManager and Meraki HA services."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.api import DATA_CLIENT
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.services import (
    SERVICE_CREATE_GUEST_KEY,
    SERVICE_GENERATE_GUEST_ACCESS,
    async_setup_services,
)
from custom_components.meraki_ha.services.ipsk_manager import IPSKManager


async def test_ipsk_manager_full_lifecycle(hass: HomeAssistant) -> None:
    """Cover IPSKManager setup, policy lookup/creation/fallback, create/remove/reap, and unload."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    client = MagicMock()
    client.network.get_group_policies = AsyncMock(
        return_value=[{"name": "Home Assistant Guest", "groupPolicyId": "101"}]
    )
    client.network.create_group_policy = AsyncMock(return_value={"groupPolicyId": "102"})
    client.wireless.create_identity_psk = AsyncMock(
        return_value={"id": "psk_1", "passphrase": "pass"}
    )
    client.wireless.delete_identity_psk = AsyncMock()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {DATA_CLIENT: client}

    mgr = IPSKManager(hass)
    mgr.store.async_load = AsyncMock(return_value={"keys": []})  # type: ignore[method-assign]
    mgr.store.async_save = AsyncMock()  # type: ignore[method-assign]
    await mgr.async_setup()

    # Missing client
    assert await mgr.get_or_create_guest_policy("missing", "N1") is None
    # Existing policy found
    assert await mgr.get_or_create_guest_policy(entry.entry_id, "N1") == "101"

    # Policy created fresh
    client.network.get_group_policies = AsyncMock(return_value=[])
    assert await mgr.get_or_create_guest_policy(entry.entry_id, "N1") == "102"

    # Create fails, fallback lookup finds it
    client.network.get_group_policies = AsyncMock(
        side_effect=[[], [{"name": "Home Assistant Guest", "groupPolicyId": "103"}]]
    )
    client.network.create_group_policy = AsyncMock(side_effect=RuntimeError("exists"))
    assert await mgr.get_or_create_guest_policy(entry.entry_id, "N1") == "103"

    # Create fails and fallback also empty -> returns None
    client.network.get_group_policies = AsyncMock(return_value=[])
    assert await mgr.get_or_create_guest_policy(entry.entry_id, "N1") is None

    # Create key: missing client -> ValueError
    with pytest.raises(ValueError, match="client not found"):
        await mgr.create_guest_key("missing", "N1", "0", 60, "Guest")

    # Create key: empty API result -> ValueError
    client.wireless.create_identity_psk = AsyncMock(return_value={})
    with pytest.raises(ValueError, match="Failed to create"):
        await mgr.create_guest_key(entry.entry_id, "N1", "0", 60, "Guest", group_policy_id="NONE")

    # Create key success
    client.wireless.create_identity_psk = AsyncMock(
        return_value={"id": "psk_1", "passphrase": "pass"}
    )
    key = await mgr.create_guest_key(
        entry.entry_id, "N1", "0", 60, "Guest", group_policy_id="NONE"
    )
    assert key["identity_psk_id"] == "psk_1"
    assert len(mgr.get_active_keys(entry.entry_id, "N1")) == 1

    # Remove non-existent key -> True
    assert await mgr.remove_guest_key("nonexistent") is True

    # Remove fails with transient error -> False (keeps key)
    client.wireless.delete_identity_psk = AsyncMock(side_effect=RuntimeError("500"))
    assert await mgr.remove_guest_key("psk_1") is False

    # Remove fails with 404 -> True (removes key)
    client.wireless.delete_identity_psk = AsyncMock(side_effect=RuntimeError("404 not found"))
    assert await mgr.remove_guest_key("psk_1") is True

    # Remove when client missing: entry exists -> False; entry gone -> True
    mgr.active_keys.append(
        {
            "identity_psk_id": "psk_2",
            "network_id": "N1",
            "ssid_number": "0",
            "name": "Expired",
            "passphrase": "p",
            "expires_at": (dt_util.utcnow() - timedelta(minutes=1)).isoformat(),
            "config_entry_id": entry.entry_id,
        }
    )
    del hass.data[DOMAIN][entry.entry_id]
    assert await mgr.remove_guest_key("psk_2") is False

    # Reap expired key for non-existent config entry -> removed as orphan
    mgr.active_keys[0]["config_entry_id"] = "deleted_entry"
    await mgr.async_check_expirations()
    assert mgr.active_keys == []
    await mgr.async_check_expirations()  # no-op when empty

    mgr.async_unload()


async def test_services_all_handlers_and_errors(hass: HomeAssistant) -> None:
    """Cover create_guest_key, generate_guest_access, reboot_device, and cycle_port."""
    hass.data[DOMAIN] = {"not_a_dict": "ignored"}
    await async_setup_services(hass)

    # Missing ipsk_manager -> ServiceValidationError
    with pytest.raises(ServiceValidationError, match="IPSK Manager"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CREATE_GUEST_KEY,
            {"network_id": "N1", "ssid_number": 0, "duration_minutes": 60},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError, match="IPSK Manager"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_GENERATE_GUEST_ACCESS,
            {"network_id": "N1", "ssid": 0, "duration": 60},
            blocking=True,
        )

    ipsk = MagicMock()
    ipsk.get_or_create_guest_policy = AsyncMock(return_value="101")
    ipsk.create_guest_key = AsyncMock()
    hass.data[DOMAIN]["ipsk_manager"] = ipsk

    # Unknown network -> ServiceValidationError
    with pytest.raises(ServiceValidationError, match="not found"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CREATE_GUEST_KEY,
            {"network_id": "N_MISSING", "ssid_number": 0, "duration_minutes": 60},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError, match="not found"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_GENERATE_GUEST_ACCESS,
            {"network_id": "N_MISSING", "ssid": 0, "duration": 60},
            blocking=True,
        )

    # Wire valid coordinator + api_client
    api = MagicMock()
    api.async_reboot_device = AsyncMock()
    api.switch.cycle_device_switch_ports = AsyncMock()
    coord = SimpleNamespace(
        networks_by_id={"N1": MagicMock()},
        data={"devices": [SimpleNamespace(serial="SW1")]},
    )
    hass.data[DOMAIN]["entry_1"] = {"api_client": api, "main_coordinator": coord}

    # Policy creation returns None -> ServiceValidationError
    ipsk.get_or_create_guest_policy = AsyncMock(return_value=None)
    with pytest.raises(ServiceValidationError, match="Group Policy"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CREATE_GUEST_KEY,
            {"network_id": "N1", "ssid_number": 0, "duration_minutes": 60},
            blocking=True,
        )
    with pytest.raises(ServiceValidationError, match="Group Policy"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_GENERATE_GUEST_ACCESS,
            {"network_id": "N1", "ssid": 0, "duration": 60},
            blocking=True,
        )

    # Happy paths with NONE and CREATE
    ipsk.get_or_create_guest_policy = AsyncMock(return_value="101")
    await hass.services.async_call(
        DOMAIN,
        SERVICE_CREATE_GUEST_KEY,
        {
            "network_id": "N1",
            "ssid_number": 0,
            "duration_minutes": 60,
            "group_policy_id": "NONE",
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_GENERATE_GUEST_ACCESS,
        {"network_id": "N1", "ssid": 0, "duration": 60, "group_policy": "CREATE"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        SERVICE_GENERATE_GUEST_ACCESS,
        {"network_id": "N1", "ssid": 0, "duration": 60, "group_policy": "NONE"},
        blocking=True,
    )
    assert ipsk.create_guest_key.await_count == 3

    # reboot_device & cycle_port happy + missing serial
    await hass.services.async_call(DOMAIN, "reboot_device", {"serial": "SW1"}, blocking=True)
    api.async_reboot_device.assert_awaited_once_with("SW1")
    with pytest.raises(ServiceValidationError, match="not found"):
        await hass.services.async_call(DOMAIN, "reboot_device", {"serial": "NOPE"}, blocking=True)

    await hass.services.async_call(
        DOMAIN, "cycle_port", {"serial": "SW1", "port_id": "1"}, blocking=True
    )
    api.switch.cycle_device_switch_ports.assert_awaited_once_with("SW1", ["1"])
    with pytest.raises(ServiceValidationError, match="not found"):
        await hass.services.async_call(
            DOMAIN, "cycle_port", {"serial": "NOPE", "port_id": "1"}, blocking=True
        )
