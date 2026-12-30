"""Regression tests for Issue #3037: entity hierarchy, availability, and DeviceInfo."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.binary_sensor.network import MerakiNetworkStatus
from custom_components.meraki_ha.const.config import CONF_IGNORED_NETWORKS
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.coordinator_helpers.config_helper import (
    get_coordinator_config,
)
from custom_components.meraki_ha.core.coordinator_helpers.update_processor import (
    UpdateProcessor,
)
from custom_components.meraki_ha.core.entities import BaseMerakiEntity
from custom_components.meraki_ha.core.entities.meraki_vlan_entity import (
    MerakiVLANEntity,
)
from custom_components.meraki_ha.core.managers import PollingManager
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.core.models.network import MerakiNetwork, MerakiVlan
from custom_components.meraki_ha.entity import MerakiBinarySensor, MerakiEntity
from custom_components.meraki_ha.sensor.device.device_status import (
    MerakiDeviceStatusSensor,
)
from custom_components.meraki_ha.sensor.org.org_clients import (
    MerakiOrganizationSSIDClientsSensor,
)
from custom_components.meraki_ha.sensor.org.org_device_type_clients import (
    MerakiOrganizationDeviceTypeClientsSensor,
)


def test_unified_entity_hierarchy() -> None:
    """Verify BaseMerakiEntity and MerakiNetworkStatus share the MerakiEntity root."""
    assert issubclass(BaseMerakiEntity, MerakiEntity)
    assert issubclass(MerakiNetworkStatus, MerakiBinarySensor)


def test_meraki_entity_availability_and_no_log_spam(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify available checks last_update_success, no stale fallback, and no spam."""
    device = MerakiDevice(serial="Q2XX-1", name="AP1", model="MR46", status="online")
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.data = {"devices_by_serial": {"Q2XX-1": device}}
    coordinator.get_device.side_effect = (
        lambda s: coordinator.data["devices_by_serial"].get(s)
    )

    entity = MerakiEntity(coordinator)
    entity._device = device
    entity.entity_id = "sensor.ap1"
    entity.async_write_ha_state = MagicMock()

    assert entity.available is True

    # Coordinator poll failure -> unavailable without spamming on repeated property reads
    coordinator.last_update_success = False
    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            assert entity.available is False
    assert len(caplog.records) == 0

    # Transition logs exactly once at DEBUG via _handle_coordinator_update (no WARNING spam)
    with caplog.at_level(logging.DEBUG):
        entity._handle_coordinator_update()
        entity._handle_coordinator_update()
    unavailable_logs = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG and "is unavailable" in r.message
    ]
    assert len(unavailable_logs) == 1
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

    # Recovery logs once at DEBUG
    coordinator.last_update_success = True
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        entity._handle_coordinator_update()
        entity._handle_coordinator_update()
    recovery_logs = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG and "is back online" in r.message
    ]
    assert len(recovery_logs) == 1

    # Removed device does NOT fall back to stale startup _device snapshot
    coordinator.data = {"devices_by_serial": {}}
    assert entity.device_data is None
    assert entity.available is False


def test_device_status_sensor_stays_available_when_offline() -> None:
    """Verify DeviceStatus sensor reports 'offline' instead of going unavailable."""
    offline_device = MerakiDevice(
        serial="Q2XX-OFF",
        name="Offline AP",
        model="MR46",
        status="offline",
        product_type="wireless",
    )
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.data = {"devices": [offline_device]}
    coordinator.get_device.return_value = offline_device

    entry = MagicMock()
    entry.options = {}
    sensor = MerakiDeviceStatusSensor(coordinator, offline_device, entry)

    assert sensor.available is True
    assert sensor.native_value == "offline"


def test_vlan_entity_preserves_has_entity_name() -> None:
    """Verify MerakiVLANEntity keeps _attr_has_entity_name = True."""
    coordinator = MagicMock()
    network = MerakiNetwork(id="N_1", name="HQ", product_types=["appliance"])
    coordinator.get_network.return_value = network
    vlan = MerakiVlan(id="10", name="Corp")
    entry = MagicMock()
    entry.options = {}

    entity = MerakiVLANEntity(coordinator, entry, "N_1", vlan)
    assert entity.has_entity_name is True


def test_org_sensors_use_canonical_org_identifier() -> None:
    """Verify org client sensors attach to canonical (DOMAIN, 'org_{id}') device."""
    coordinator = MagicMock()
    coordinator.data = {"organization": {"name": "Acme"}, "clients": []}
    coordinator.api.organization_id = "org123"
    entry = MagicMock()

    s1 = MerakiOrganizationSSIDClientsSensor(coordinator, "org123", "Acme")
    s2 = MerakiOrganizationDeviceTypeClientsSensor(coordinator, entry, "wireless")

    assert s1.device_info is not None
    assert s1.device_info.identifiers == {(DOMAIN, "org_org123")}
    assert s2.device_info.identifiers == {(DOMAIN, "org_org123")}


def test_network_status_binary_sensor_reflects_device_state() -> None:
    """Verify MerakiNetworkStatus reports True when devices online, False when all offline."""
    network = MerakiNetwork(id="N_1", name="Branch", product_types=["wireless"])
    dev_online = MerakiDevice(
        serial="Q1", name="AP1", model="MR46", network_id="N_1", status="online"
    )
    dev_offline = MerakiDevice(
        serial="Q1", name="AP1", model="MR46", network_id="N_1", status="offline"
    )

    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.data = {"devices": [dev_online]}
    sensor = MerakiNetworkStatus(coordinator, network)
    assert sensor.is_on is True

    coordinator.data = {"devices": [dev_offline]}
    assert sensor.is_on is False


async def test_ignored_networks_not_registered_in_device_registry(
    hass: HomeAssistant, device_registry: dr.DeviceRegistry
) -> None:
    """Verify ignored networks are filtered before creating HA Device Registry entries."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "k", "organization_id": "org1"},
        options={CONF_IGNORED_NETWORKS: ["N_IGNORED"]},
    )
    entry.add_to_hass(hass)

    config = get_coordinator_config(entry)
    processor = UpdateProcessor(hass, entry, PollingManager(config.update_interval), config)
    data = {
        "networks": [
            {"id": "N_ACTIVE", "name": "Active Site", "productTypes": ["wireless"]},
            {"id": "N_IGNORED", "name": "Ignored Site", "productTypes": ["wireless"]},
        ],
        "devices": [],
        "ssids": [],
        "clients": [],
    }

    await processor.process_success(data, None)

    active_devices = device_registry.async_get_devices(
        identifiers={(DOMAIN, "network_N_ACTIVE")}
    )
    ignored_devices = device_registry.async_get_devices(
        identifiers={(DOMAIN, "network_N_IGNORED")}
    )
    assert len(active_devices) == 1
    assert active_devices[0].name == "Site: Active Site"
    assert len(ignored_devices) == 0
