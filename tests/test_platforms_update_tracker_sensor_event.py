"""Unit tests for update, device_tracker, sensor, and event platform setup and entities."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.device_tracker import SourceType
from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha import device_tracker, event, sensor, update
from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_ORG_SENSORS,
    CONF_ENABLE_PORT_SENSORS,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.descriptions import MT_SIGNAL_STRENGTH_DESCRIPTION
from custom_components.meraki_ha.types import MerakiRuntimeData


async def test_update_platform_and_entity(hass: HomeAssistant) -> None:
    """Cover update.async_setup_entry and MerakiUpdateEntity properties + async_install."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    added: list[object] = []

    # Without runtime_data -> no-op
    await update.async_setup_entry(hass, entry, added.extend)
    assert added == []

    dev = MerakiDevice(
        serial="AP1",
        name="AP 1",
        model="MR46",
        network_id="N1",
        product_type="wireless",
        firmware="30.1",
        firmware_upgrades={
            "availableVersions": [
                {"firmware": "30.2", "releaseNotes": "Fixes bugs"}
            ]
        },
    )
    coord = MagicMock()
    coord.devices_by_serial = {"AP1": dev}
    coord.get_device.return_value = dev
    coord.api.network.create_network_firmware_upgrades_rollout = AsyncMock()
    coord.async_request_refresh = AsyncMock()

    entry.runtime_data = MerakiRuntimeData(
        coordinator=coord,
        api_client=MagicMock(),
        discovery_service=MagicMock(),
        camera_service=MagicMock(),
        control_service=MagicMock(),
        network_control_service=MagicMock(),
        switch_port_service=MagicMock(),
    )
    await update.async_setup_entry(hass, entry, added.extend)
    assert len(added) == 1
    ent = added[0]
    assert isinstance(ent, update.MerakiUpdateEntity)
    assert ent.installed_version == "30.1"
    assert ent.latest_version == "30.2"
    assert ent.release_notes == "Fixes bugs"

    await ent.async_install(None, False)
    coord.api.network.create_network_firmware_upgrades_rollout.assert_awaited_once()
    coord.async_request_refresh.assert_awaited_once()

    # Rollout failure -> HomeAssistantError
    coord.api.network.create_network_firmware_upgrades_rollout.side_effect = RuntimeError("fail")
    with pytest.raises(HomeAssistantError):
        await ent.async_install(None, False)

    # Edge cases: non-dict latest, missing upgrades, missing device
    dev.firmware_upgrades = {"availableVersions": ["bad"]}
    assert ent.latest_version == "30.1"
    assert ent.release_notes is None

    dev.firmware_upgrades = None
    assert ent.latest_version == "30.1"
    assert ent.release_notes is None

    coord.get_device.return_value = None
    coord.data = {"devices_by_serial": {}}
    assert ent.installed_version is None
    assert ent.latest_version is None
    assert ent.release_notes is None
    with pytest.raises(HomeAssistantError):
        await ent.async_install(None, False)


async def test_device_tracker_platform_and_entity(hass: HomeAssistant) -> None:
    """Cover device_tracker.async_setup_entry and MerakiClientTracker."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    coord = MagicMock()
    coord.hass = hass
    client_data = {
        "mac": "00:11:22:33:44:55",
        "ip": "10.0.0.5",
        "description": "Laptop",
        "status": "Online",
        "recentDeviceSerial": "AP1",
    }
    coord.data = {"clients": ["bad", client_data]}

    tracker = device_tracker.MerakiClientTracker(coord, client_data, entry)
    assert tracker.source_type == SourceType.ROUTER
    assert tracker.mac_address == "00:11:22:33:44:55"
    assert tracker.ip_address == "10.0.0.5"
    assert tracker.hostname == "Laptop"
    assert tracker.is_connected is True

    tracker.async_write_ha_state = MagicMock()
    tracker._handle_coordinator_update()
    tracker.async_write_ha_state.assert_called_once()

    coord.data = {"clients": []}
    tracker._update_state()
    assert tracker.is_connected is False

    # Setup via missing hass.data, legacy hass.data, and runtime_data
    added: list[object] = []
    await device_tracker.async_setup_entry(hass, entry, added.extend)
    assert added == []

    ds = SimpleNamespace(all_entities=[tracker, object()])
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"discovery_service": ds}
    await device_tracker.async_setup_entry(hass, entry, added.extend)
    assert len(added) == 1

    added.clear()
    entry.runtime_data = MerakiRuntimeData(
        coordinator=coord,
        api_client=MagicMock(),
        discovery_service=ds,  # type: ignore[arg-type]
        camera_service=MagicMock(),
        control_service=MagicMock(),
        network_control_service=MagicMock(),
        switch_port_service=MagicMock(),
    )
    await device_tracker.async_setup_entry(hass, entry, added.extend)
    assert len(added) == 1


class _RegularSensor(SensorEntity):
    _attr_name = "Regular"


class _SwitchPortSensor(SensorEntity):
    _attr_name = "Port 1"


class _MerakiOrganizationSensor(SensorEntity):
    _attr_name = "Org"


class _MtSignalSensor(SensorEntity):
    _attr_name = "Signal"
    entity_description = MT_SIGNAL_STRENGTH_DESCRIPTION

    def __init__(self) -> None:
        self._device = MerakiDevice(serial="MT1", model="MT10")


async def test_sensor_and_event_platform_setup(hass: HomeAssistant) -> None:
    """Cover sensor.async_setup_entry filtering and event.async_setup_entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={CONF_ENABLE_PORT_SENSORS: False, CONF_ENABLE_ORG_SENSORS: False},
    )
    added: list[object] = []
    assert await sensor.async_setup_entry(hass, entry, added.extend) is False

    reg = _RegularSensor()
    port = _SwitchPortSensor()
    org = _MerakiOrganizationSensor()
    sig = _MtSignalSensor()
    ds = SimpleNamespace(all_entities=[object(), reg, port, org, sig])
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"discovery_service": ds}

    assert await sensor.async_setup_entry(hass, entry, added.extend) is True
    assert added == [reg]

    # Event platform: missing devices, camera + MT30 + error
    coord = MagicMock()
    coord.data = None
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coord,
        "camera_service": MagicMock(),
    }
    ev_added: list[object] = []
    await event.async_setup_entry(hass, entry, ev_added.extend)
    assert ev_added == []

    cam = MerakiDevice(serial="CAM1", model="MV12", product_type="camera")
    mt30 = MerakiDevice(serial="MT30_1", model="MT30", product_type="sensor")
    coord.data = {"devices": [cam, mt30]}
    await event.async_setup_entry(hass, entry, ev_added.extend)
    assert len(ev_added) == 2

    with patch(
        "custom_components.meraki_ha.event.MerakiCameraMotionEvent",
        side_effect=RuntimeError("boom"),
    ):
        ev_added.clear()
        await event.async_setup_entry(hass, entry, ev_added.extend)
        assert len(ev_added) == 1
