"""Tests for device_info_helpers."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.typing import UndefinedType

from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.helpers.device_info_helpers import (
    resolve_device_info,
    resolve_organization_device_info,
)


def test_resolve_device_info_network_virtual_controller() -> None:
    """Test resolving device info for network as Virtual Controller."""
    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"

    entity_data_1 = {"id": "net1", "name": "Site A", "productTypes": ["appliance"]}
    device_info_1 = resolve_device_info(entity_data_1, config_entry)
    assert device_info_1 is not None
    assert device_info_1.name == "Site: Site A"
    assert device_info_1.identifiers == {(DOMAIN, "network_net1")}
    assert device_info_1.model == "Network Controller Service"
    assert device_info_1.entry_type == DeviceEntryType.SERVICE

    entity_data_2 = {
        "id": "net2",
        "name": "Site: Site B",
        "productTypes": ["appliance"],
    }
    device_info_2 = resolve_device_info(entity_data_2, config_entry)
    assert device_info_2 is not None
    assert device_info_2.name == "Site: Site B"
    assert device_info_2.identifiers == {(DOMAIN, "network_net2")}


def test_resolve_device_info_ssid_virtual_controller_attachment() -> None:
    """Test resolving device info for SSID attaches to Virtual Controller."""
    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"

    ssid_data_1 = {"networkId": "net1", "number": 0, "name": "Guest WiFi"}
    device_info_1 = resolve_device_info(ssid_data_1, config_entry)
    assert device_info_1 is not None
    assert device_info_1.identifiers == {(DOMAIN, "network_net1")}
    assert isinstance(device_info_1.name, UndefinedType) or device_info_1.name is None
    assert isinstance(device_info_1.model, UndefinedType) or device_info_1.model is None


def test_resolve_device_info_device_prefix() -> None:
    """Test resolving device info with device prefix (Physical Devices)."""
    config_entry = MagicMock()
    config_entry.entry_id = "test_entry"
    config_entry.options = {}

    device_data_1 = {
        "serial": "Q234-5678-90AB",
        "name": "Core Switch",
        "productType": "switch",
        "model": "MS220-8P",
    }
    device_info_1 = resolve_device_info(device_data_1, config_entry)
    assert device_info_1 is not None
    assert device_info_1.name == "[Switch] Core Switch"

    device_data_2 = {
        "serial": "Q234-5678-90AC",
        "name": "[Camera] Front Door",
        "productType": "camera",
        "model": "MV12",
    }
    device_info_2 = resolve_device_info(device_data_2, config_entry)
    assert device_info_2 is not None
    assert device_info_2.name == "[Camera] Front Door"

    device_data_3 = {
        "serial": "Q234-5678-90AD",
        "name": "Backyard",
        "productType": "camera",
        "model": "CS-WE",
    }
    device_info_3 = resolve_device_info(device_data_3, config_entry)
    assert device_info_3 is not None
    assert device_info_3.name == "[Camera] Backyard"

    device_data_4 = {
        "serial": "Q234-5678-90AE",
        "name": None,
        "productType": "switch",
        "model": "MS220-8P",
    }
    device_info_4 = resolve_device_info(device_data_4, config_entry)
    assert device_info_4 is not None
    assert device_info_4.name == "[Switch] MS220-8P Q234-5678-90AE"


async def test_resolve_physical_dataclass_sets_via_device_id(hass) -> None:
    """Verify MerakiDevice dataclass snake_case network_id resolves via_device_id."""
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    net_device = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "network_N_999")},
        name="Site: Branch",
    )

    device = MerakiDevice(
        serial="Q2XX-0001",
        name="Branch MX",
        model="MX68",
        network_id="N_999",
        product_type="appliance",
    )
    info = resolve_device_info(device, entry, hass=hass)
    assert info is not None
    assert info.via_device_id == net_device.id


async def test_async_register_parent_devices_links_hierarchy(hass) -> None:
    """Verify pre-registration links physical devices to network device via via_device_id."""
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.meraki_ha.helpers.device_info_helpers import (
        async_register_parent_devices,
    )

    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    coordinator_data = {
        "networks": [
            {"id": "N_100", "name": "HQ", "productTypes": ["appliance", "camera"]},
        ],
        "devices": [
            MerakiDevice(
                serial="Q2CAM-0001",
                name="Backyard",
                model="MV12",
                network_id="N_100",
                product_type="camera",
            )
        ],
    }

    async_register_parent_devices(hass, entry, coordinator_data)

    dev_reg = dr.async_get(hass)
    net_dev = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "network_N_100"), entry.entry_id
    )
    cam_dev = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "Q2CAM-0001"), entry.entry_id
    )
    assert net_dev is not None
    assert cam_dev is not None
    assert cam_dev.via_device_id == net_dev.id


def test_resolve_organization_device_info_canonical() -> None:
    """Verify organization device info uses canonical org_ prefix."""
    info = resolve_organization_device_info("12345", "Acme Corp")
    assert info.identifiers == {(DOMAIN, "org_12345")}
    assert info.entry_type == DeviceEntryType.SERVICE
