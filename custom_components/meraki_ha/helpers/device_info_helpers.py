"""Helper functions for creating Home Assistant DeviceInfo objects."""

import logging
from dataclasses import asdict, is_dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from custom_components.meraki_ha.const.integration import DOMAIN

from ..core.models.device import MerakiDevice
from ..core.models.network import MerakiNetwork
from ..core.utils.naming_utils import format_device_name, standardize_device_name

_LOGGER = logging.getLogger(__name__)

DEVICE_TYPE_MAPPING = {
    "sensor": "Sensor",
    "camera": "Camera",
    "switch": "Switch",
    "wireless": "Wireless",
    "appliance": "Appliance",
    "security": "Appliance",
    "cellularGateway": "Gateway",
}


def resolve_organization_device_info(org_id: str, org_name: str) -> DeviceInfo:
    """Resolve canonical DeviceInfo for a Meraki Organization."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"org_{org_id}")},
        name=standardize_device_name(org_name),
        manufacturer="Cisco Meraki",
        model="Organization",
        entry_type=DeviceEntryType.SERVICE,
    )


def _resolve_ssid_info(data: dict[str, Any]) -> DeviceInfo | None:
    """Resolve DeviceInfo for an SSID (Virtual Controller)."""
    network_id = data.get("networkId") or data.get("network_id")
    if network_id:
        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{network_id}")},
        )
    return None


def resolve_via_device_id(
    hass: HomeAssistant | None,
    identifier: tuple[str, str] | None,
    config_entry_id: str | None = None,
) -> str | None:
    """Resolve a parent device identifier tuple to its HA device registry ID."""
    if hass is None or identifier is None:
        return None
    try:
        dev_reg = dr.async_get(hass)
    except Exception:
        return None
    parent: Any = None
    if config_entry_id and hasattr(dev_reg, "async_get_device_by_identifier"):
        parent = dev_reg.async_get_device_by_identifier(identifier, config_entry_id)
    elif hasattr(dev_reg, "async_get_devices"):
        matches = dev_reg.async_get_devices(identifiers={identifier})
        parent = matches[0] if matches else None
    else:
        parent = dev_reg.async_get_device(identifiers={identifier})
    parent_id = getattr(parent, "id", None)
    return parent_id if isinstance(parent_id, str) else None


def _make_device_info(
    via_device_id: str | None = None,
    **kwargs: Any,
) -> DeviceInfo:
    """Construct DeviceInfo, attaching via_device_id only when resolved."""
    if via_device_id is not None:
        kwargs["via_device_id"] = via_device_id
    return DeviceInfo(**kwargs)


def _to_mapping(item: Any) -> dict[str, Any]:
    """Convert a dataclass instance or mapping to a plain dictionary."""
    if is_dataclass(item) and not isinstance(item, type):
        return asdict(item)
    return item if isinstance(item, dict) else {}


def _register_device_info(
    dev_reg: dr.DeviceRegistry,
    entry_id: str,
    info: DeviceInfo,
) -> None:
    """Register a resolved DeviceInfo object in the HA device registry."""
    if not info.identifiers:
        return
    kwargs: dict[str, Any] = {
        "config_entry_id": entry_id,
        "identifiers": info.identifiers,
        "name": info.name,
        "manufacturer": info.manufacturer,
        "model": info.model,
    }
    if isinstance(info.entry_type, DeviceEntryType):
        kwargs["entry_type"] = info.entry_type
    if isinstance(info.configuration_url, str):
        kwargs["configuration_url"] = info.configuration_url
    if isinstance(info.sw_version, str):
        kwargs["sw_version"] = info.sw_version
    if isinstance(info.via_device_id, str):
        kwargs["via_device_id"] = info.via_device_id
    dev_reg.async_get_or_create(**kwargs)


def async_register_parent_devices(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator_data: dict[str, Any] | None,
) -> None:
    """Pre-register network and physical devices so via_device_id resolves cleanly."""
    if not isinstance(coordinator_data, dict):
        return
    dev_reg = dr.async_get(hass)

    for network in coordinator_data.get("networks", []):
        if info := _resolve_network_info(_to_mapping(network)):
            _register_device_info(dev_reg, entry.entry_id, info)

    for device in coordinator_data.get("devices", []):
        if info := _resolve_physical_device_info(_to_mapping(device), entry, hass=hass):
            _register_device_info(dev_reg, entry.entry_id, info)


def _resolve_client_info(
    data: dict[str, Any], hass: HomeAssistant | None = None
) -> DeviceInfo | None:
    """Resolve DeviceInfo for a client device."""
    client_mac = data.get("mac")
    parent_serial = data.get("recentDeviceSerial") or data.get("recent_device_serial")
    if client_mac and parent_serial:
        via_device_id = resolve_via_device_id(hass, (DOMAIN, str(parent_serial)))
        return _make_device_info(
            via_device_id=via_device_id,
            identifiers={(DOMAIN, client_mac)},
            name=standardize_device_name(str(data.get("description") or client_mac)),
            manufacturer="Cisco Meraki",
        )
    return None


def _resolve_network_info(data: dict[str, Any]) -> DeviceInfo | None:
    """Resolve DeviceInfo for a network device (Virtual Controller)."""
    network_id = data.get("id")
    is_network = ("productTypes" in data or "product_types" in data) and not data.get(
        "serial"
    )
    if is_network and network_id:
        # Special case: if model is already "Network", return it (tests rely on this)
        model = data.get("model") or "Network Controller Service"

        # Refactor: Virtual Controller Pattern
        raw_net_name = data.get("name") or "Unknown Network"

        # Design Doc: Name format "Site: {name}"
        # Check if already prefixed to avoid double prefix
        if str(raw_net_name).startswith("Site: "):
            name = raw_net_name
        else:
            name = f"Site: {raw_net_name}"

        return DeviceInfo(
            identifiers={(DOMAIN, f"network_{network_id}")},
            name=standardize_device_name(name),
            manufacturer="Cisco Meraki",
            model=model,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"https://dashboard.meraki.com/gen/n/{network_id}/manage/nodes",
        )
    return None


def _resolve_physical_device_info(
    data: dict[str, Any],
    config_entry: ConfigEntry,
    hass: HomeAssistant | None = None,
) -> DeviceInfo | None:
    """Resolve DeviceInfo for a physical device."""
    device_serial = data.get("serial")
    network_id = data.get("networkId") or data.get("network_id")
    if device_serial:
        model = str(data.get("model") or "Unknown")

        # Optimization: Use the centralized format_device_name.
        name = format_device_name(data, config_entry.options)
        via_device_id = (
            resolve_via_device_id(hass, (DOMAIN, f"network_{network_id}"))
            if network_id
            else None
        )

        return _make_device_info(
            via_device_id=via_device_id,
            identifiers={(DOMAIN, device_serial)},
            name=name,
            manufacturer="Cisco Meraki",
            model=model,
            sw_version=str(data.get("firmware") or ""),
        )
    return None


def resolve_device_info(
    entity_data: MerakiDevice | MerakiNetwork | dict[str, Any],
    config_entry: ConfigEntry,
    ssid_data: dict[str, Any] | None = None,
    hass: HomeAssistant | None = None,
) -> DeviceInfo | None:
    """
    Resolve the DeviceInfo for a Meraki entity.

    This function contains the logic to determine whether an entity should be
    linked to a physical device or a logical SSID "device" in the Home
    Assistant device registry.
    """
    # Determine the effective data to use for device resolution.
    effective_data = entity_data
    is_ssid = False

    if is_dataclass(effective_data):
        is_ssid = hasattr(effective_data, "number") and hasattr(
            effective_data, "networkId"
        )
    else:
        is_ssid = "number" in effective_data and "networkId" in effective_data

    if ssid_data:
        is_ssid = True
        effective_data = ssid_data

    # Convert dataclasses to dicts for consistent access below
    if is_dataclass(entity_data) and not isinstance(entity_data, type):
        entity_data = asdict(entity_data)
    if is_dataclass(effective_data) and not isinstance(effective_data, type):
        effective_data = asdict(effective_data)

    # Resolve using specialized helpers
    if is_ssid:
        return _resolve_ssid_info(effective_data)

    if info := _resolve_client_info(entity_data, hass=hass):
        return info

    if info := _resolve_network_info(entity_data):
        return info

    if info := _resolve_physical_device_info(entity_data, config_entry, hass=hass):
        return info

    # This may happen temporarily during startup or if a device type is unknown
    _LOGGER.debug("Could not resolve device info for entity data: %s", entity_data)
    return None
