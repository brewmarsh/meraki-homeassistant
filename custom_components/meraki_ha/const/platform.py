"""Platform constants for the Meraki Home Assistant integration."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

# Platform aliases retained for backward compatibility
PLATFORM_BINARY_SENSOR: Final = Platform.BINARY_SENSOR
PLATFORM_BUTTON: Final = Platform.BUTTON
PLATFORM_SENSOR: Final = Platform.SENSOR
PLATFORM_DEVICE_TRACKER: Final = Platform.DEVICE_TRACKER
PLATFORM_DEVICE: Final = "device"
PLATFORM_SWITCH: Final = Platform.SWITCH
PLATFORM_TEXT: Final = Platform.TEXT
PLATFORM_CAMERA: Final = Platform.CAMERA
PLATFORM_NUMBER: Final = Platform.NUMBER
PLATFORM_SELECT: Final = Platform.SELECT
PLATFORM_UPDATE: Final = Platform.UPDATE

PLATFORMS: Final[list[Platform]] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.CAMERA,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.DEVICE_TRACKER,
    Platform.UPDATE,
]
"""List of platforms supported by the integration."""
