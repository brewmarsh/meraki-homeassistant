"""Entity descriptions for data-driven Meraki SSID sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfDataRate


@dataclass(frozen=True, kw_only=True)
class MerakiSsidSensorEntityDescription(SensorEntityDescription):
    """Describe a data-driven Meraki SSID sensor entity."""

    value_fn: Callable[[dict[str, Any], dict[str, Any] | None], Any]
    extra_attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _rf_min_bitrate(rf_profile: dict[str, Any] | None, band_key: str) -> Any:
    """Extract minimum bitrate from an RF profile band section."""
    if not rf_profile:
        return None
    band = rf_profile.get(band_key)
    return band.get("minBitrate") if isinstance(band, dict) else None


SSID_SENSOR_DESCRIPTIONS: tuple[MerakiSsidSensorEntityDescription, ...] = (
    MerakiSsidSensorEntityDescription(
        key="auth_mode",
        name="Auth Mode",
        icon="mdi:lock",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("authMode"),
    ),
    MerakiSsidSensorEntityDescription(
        key="band_selection",
        name="Band Selection",
        icon="mdi:wifi-arrow-up-down",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("bandSelection"),
    ),
    MerakiSsidSensorEntityDescription(
        key="encryption_mode",
        name="Encryption Mode",
        translation_key="encryption_mode",
        icon="mdi:shield-key",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("encryptionMode"),
    ),
    MerakiSsidSensorEntityDescription(
        key="ip_assignment_mode",
        name="IP Assignment Mode",
        icon="mdi:ip-network",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("ipAssignmentMode"),
    ),
    MerakiSsidSensorEntityDescription(
        key="splash_page",
        name="Splash Page",
        icon="mdi:page-next",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("splashPage"),
    ),
    MerakiSsidSensorEntityDescription(
        key="visible",
        name="Visible",
        icon="mdi:eye",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("visible"),
    ),
    MerakiSsidSensorEntityDescription(
        key="wpa_encryption_mode",
        name="WPA Encryption Mode",
        translation_key="wpa_encryption_mode",
        icon="mdi:shield-key-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("wpaEncryptionMode"),
    ),
    MerakiSsidSensorEntityDescription(
        key="per_client_bandwidth_limit_up",
        name="Per-Client Bandwidth Limit Up",
        icon="mdi:upload-network",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("perClientBandwidthLimitUp"),
    ),
    MerakiSsidSensorEntityDescription(
        key="per_client_bandwidth_limit_down",
        name="Per-Client Bandwidth Limit Down",
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("perClientBandwidthLimitDown"),
    ),
    MerakiSsidSensorEntityDescription(
        key="total_upload_limit",
        name="Total Upload Limit",
        icon="mdi:upload-network-outline",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("perSsidBandwidthLimitUp"),
    ),
    MerakiSsidSensorEntityDescription(
        key="total_download_limit",
        name="Total Download Limit",
        icon="mdi:download-network-outline",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: ssid.get("perSsidBandwidthLimitDown"),
    ),
    MerakiSsidSensorEntityDescription(
        key="walled_garden",
        name="Walled Garden",
        icon="mdi:wall",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: (
            "enabled" if ssid.get("walledGardenEnabled") else "disabled"
        ),
        extra_attrs_fn=lambda ssid: {"ranges": ssid.get("walledGardenRanges", [])},
    ),
    MerakiSsidSensorEntityDescription(
        key="mandatory_dhcp",
        name="Mandatory DHCP",
        icon="mdi:ip-network",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda ssid, _rf: (
            "enabled" if ssid.get("mandatoryDhcpEnabled") else "disabled"
        ),
    ),
    MerakiSsidSensorEntityDescription(
        key="min_bitrate_24",
        name="Minimum Bitrate 2.4GHz",
        icon="mdi:speedometer-slow",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _ssid, rf: _rf_min_bitrate(rf, "twoFourGhzSettings"),
    ),
    MerakiSsidSensorEntityDescription(
        key="min_bitrate_5",
        name="Minimum Bitrate 5GHz",
        icon="mdi:speedometer",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _ssid, rf: _rf_min_bitrate(rf, "fiveGhzSettings"),
    ),
)

SSID_SENSOR_DESCRIPTIONS_BY_KEY: dict[str, MerakiSsidSensorEntityDescription] = {
    desc.key: desc for desc in SSID_SENSOR_DESCRIPTIONS
}

SSID_CLIENT_COUNT_DESCRIPTION = MerakiSsidSensorEntityDescription(
    key="client_count",
    name="Client Count",
    icon="mdi:account-multiple",
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement="clients",
    value_fn=lambda ssid, _rf: ssid.get("clientCount"),
)
