"""Unit tests for CameraAnalyticsProvider, CameraStreamProvider, and DeviceDiscoveryService."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from pytest_homeassistant.common import MockConfigEntry

from custom_components.meraki_ha.const.config import (
    CONF_ENABLE_CAMERA_ENTITIES,
    CONF_ENABLE_NETWORK_SENSORS,
    CONF_RTSP_STREAM_ENABLED,
)
from custom_components.meraki_ha.const.integration import DOMAIN
from custom_components.meraki_ha.core.errors import MerakiInformationalError
from custom_components.meraki_ha.core.models.device import MerakiDevice
from custom_components.meraki_ha.discovery.providers.camera import (
    CameraAnalyticsProvider,
    CameraStreamProvider,
)
from custom_components.meraki_ha.discovery.service import DeviceDiscoveryService


async def test_camera_providers_all_paths() -> None:
    """Cover CameraAnalyticsProvider and CameraStreamProvider happy, disabled, and error paths."""
    coord = MagicMock()
    dev = MerakiDevice(serial="CAM1", name="Front", model="MV12")
    no_serial = MerakiDevice(serial="", name="Bad", model="MV12")
    cam_svc = MagicMock()
    cam_svc.get_supported_analytics = AsyncMock(
        return_value=["person_detection", "vehicle_detection"]
    )
    cam_svc.async_set_rtsp_stream_enabled = AsyncMock()

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={CONF_RTSP_STREAM_ENABLED: True, CONF_ENABLE_CAMERA_ENTITIES: True},
    )

    assert await CameraAnalyticsProvider.get_entities(coord, no_serial, entry) == []
    ents = await CameraAnalyticsProvider.get_entities(
        coord, dev, entry, camera_service=cam_svc
    )
    assert len(ents) == 2

    cam_svc.get_supported_analytics.side_effect = RuntimeError("fail")
    assert (
        await CameraAnalyticsProvider.get_entities(
            coord, dev, entry, camera_service=cam_svc
        )
        == []
    )

    assert await CameraStreamProvider.get_entities(coord, no_serial, entry) == []
    stream_ents = await CameraStreamProvider.get_entities(
        coord, dev, entry, camera_service=cam_svc
    )
    assert len(stream_ents) == 4
    cam_svc.async_set_rtsp_stream_enabled.assert_awaited_once_with("CAM1", True)

    cam_svc.async_set_rtsp_stream_enabled.side_effect = MerakiInformationalError("mv2")
    entry_disabled = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={CONF_RTSP_STREAM_ENABLED: True, CONF_ENABLE_CAMERA_ENTITIES: False},
    )
    assert (
        await CameraStreamProvider.get_entities(
            coord, dev, entry_disabled, camera_service=cam_svc
        )
        == []
    )


async def test_device_discovery_service_all_paths() -> None:
    """Cover DeviceDiscoveryService coordinator routing, disabled networks, and handler errors."""
    coord = MagicMock()
    coord.data = {
        "devices": [
            {"serial": "SW1", "model": "MS220", "productType": "switch"},
            MerakiDevice(serial="CAM1", model="MV12", product_type="camera"),
            MerakiDevice(serial="MT1", model="MT10", product_type="sensor"),
            MerakiDevice(serial="MX1", model="MX68", product_type="appliance"),
            MerakiDevice(serial="AP1", model="MR46", product_type="wireless"),
            MerakiDevice(serial="OTH1", model="Z3", product_type="other"),
            MerakiDevice(serial="NOMODEL", model=None),
        ],
        "networks": [],
        "ssids": [],
    }
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_ENABLE_NETWORK_SENSORS: False}
    )

    svc = DeviceDiscoveryService(
        coord, entry, MagicMock(), MagicMock(), MagicMock(), MagicMock()
    )
    for d in svc._devices:
        assert svc._get_coordinator_for_device(d) is coord

    async def _empty_gen(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if False:
            yield None

    with (
        patch(
            "custom_components.meraki_ha.discovery.service.UniversalHandler.discover_entities",
            side_effect=RuntimeError("dev err"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.service.WirelessHandler.discover_entities",
            side_effect=RuntimeError("wifi err"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.service.SwitchHandler.discover_entities",
            side_effect=RuntimeError("sw err"),
        ),
    ):
        assert await svc.discover_entities() == []

    # Network handler error caught cleanly when enabled
    entry_net = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_ENABLE_NETWORK_SENSORS: True}
    )
    svc2 = DeviceDiscoveryService(
        coord, entry_net, MagicMock(), MagicMock(), MagicMock(), MagicMock()
    )
    with (
        patch(
            "custom_components.meraki_ha.discovery.service.NetworkHandler.discover_entities",
            side_effect=RuntimeError("net err"),
        ),
        patch(
            "custom_components.meraki_ha.discovery.service.UniversalHandler.discover_entities",
            new=_empty_gen,
        ),
        patch(
            "custom_components.meraki_ha.discovery.service.WirelessHandler.discover_entities",
            new=_empty_gen,
        ),
        patch(
            "custom_components.meraki_ha.discovery.service.SwitchHandler.discover_entities",
            new=_empty_gen,
        ),
    ):
        assert await svc2.discover_entities() == []
