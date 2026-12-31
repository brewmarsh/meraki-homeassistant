"""Unit tests for CameraRepository, MerakiRepository, and CameraService."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.meraki_ha.core.errors import (
    ApiClientCommunicationError,
    MerakiInformationalError,
)
from custom_components.meraki_ha.core.repositories.camera_repository import (
    CameraRepository,
)
from custom_components.meraki_ha.core.repository import MerakiRepository
from custom_components.meraki_ha.services.camera_service import CameraService


async def test_camera_repository_all_methods() -> None:
    """Cover every path of CameraRepository including MV2 skip and error branches."""
    client = MagicMock()
    client.organization.get_organization_devices = AsyncMock(
        return_value=[
            {"serial": "C1", "model": "MV12W"},
            {"serial": "C2", "model": "MV2"},
        ]
    )
    client.camera.get_device_camera_analytics_recent = AsyncMock(
        return_value=[{"entrances": 2}]
    )
    client.devices.get_device = AsyncMock(return_value={"model": "MV12W"})
    client.camera.get_device_camera_video_link = AsyncMock(
        return_value={"url": "rtsp://cam.local/live"}
    )
    client.camera.generate_device_camera_snapshot = AsyncMock(
        return_value={"url": "https://snap.example/1.jpg"}
    )
    client.camera.update_camera_video_settings = AsyncMock()

    repo = CameraRepository(client, "org_1")

    assert await repo.get_camera_features("") == []
    assert await repo.get_camera_features("MISSING") == []
    assert await repo.get_camera_features("C1") == [
        "video_stream",
        "person_detection",
        "vehicle_detection",
    ]
    assert await repo.get_camera_features("C2") == ["video_stream"]

    assert await repo.get_analytics_data("", "person") is None
    assert await repo.get_analytics_data("C1", "person") == [{"entrances": 2}]
    client.camera.get_device_camera_analytics_recent.side_effect = RuntimeError("fail")
    assert await repo.get_analytics_data("C1", "person") is None

    assert await repo.async_get_rtsp_stream_url("") is None
    assert await repo.async_get_rtsp_stream_url("C1") == "rtsp://cam.local/live"

    # Unsupported URL scheme
    client.camera.get_device_camera_video_link.return_value = {"url": "ftp://bad"}
    assert await repo.async_get_rtsp_stream_url("C1") is None
    client.camera.get_device_camera_video_link.return_value = {}
    assert await repo.async_get_rtsp_stream_url("C1") is None

    # Informational & generic video link errors
    client.camera.get_device_camera_video_link.side_effect = MerakiInformationalError(
        "no rtsp"
    )
    assert await repo.async_get_rtsp_stream_url("C1") is None
    client.camera.get_device_camera_video_link.side_effect = RuntimeError("boom")
    assert await repo.async_get_rtsp_stream_url("C1") is None

    # MV2 skip and get_device failure
    client.devices.get_device.return_value = {"model": "MV2"}
    assert await repo.async_get_rtsp_stream_url("C2") is None
    client.devices.get_device.side_effect = RuntimeError("dev fail")
    assert await repo.async_get_rtsp_stream_url("C1") is None

    assert await repo.get_analytics_history("N1", "person") == []

    assert await repo.generate_snapshot("") is None
    assert await repo.generate_snapshot("C1") == "https://snap.example/1.jpg"
    client.camera.generate_device_camera_snapshot.side_effect = RuntimeError("snap fail")
    assert await repo.generate_snapshot("C1") is None

    await repo.set_rtsp_stream_enabled("", True)
    await repo.set_rtsp_stream_enabled("C1", True)
    client.camera.update_camera_video_settings.side_effect = RuntimeError("set fail")
    await repo.set_rtsp_stream_enabled("C1", False)


async def test_camera_service_all_methods() -> None:
    """Cover every CameraService method."""
    repo = MagicMock(spec=CameraRepository)
    repo.get_camera_features = AsyncMock(
        return_value=["video_stream", "person_detection", "vehicle_detection"]
    )
    repo.get_analytics_data = AsyncMock(
        side_effect=[[{"count": 1}], [{"count": 2}]]
    )
    repo.async_get_rtsp_stream_url = AsyncMock(return_value="rtsp://x")
    repo.generate_snapshot = AsyncMock(return_value="https://snap")
    repo.set_rtsp_stream_enabled = AsyncMock()

    svc = CameraService(repo)
    assert await svc.get_supported_analytics("C1") == [
        "person_detection",
        "vehicle_detection",
    ]
    assert await svc.get_video_stream_url("C1") == "rtsp://x"
    assert await svc.get_camera_snapshot("C1") == "https://snap"
    history = await svc.get_motion_history("C1")
    assert [e["event_type"] for e in history] == ["person", "vehicle"]
    await svc.async_set_rtsp_stream_enabled("C1", True)
    repo.set_rtsp_stream_enabled.assert_awaited_once_with("C1", True)


async def test_meraki_repository_success_and_errors() -> None:
    """Cover every MerakiRepository method for success and error paths."""
    client = MagicMock()
    client.async_reboot_device = AsyncMock(return_value={"success": True})
    client.async_get_switch_port_statuses = AsyncMock(return_value=[{"portId": "1"}])
    client.async_cycle_switch_ports = AsyncMock(return_value={"ports": ["1"]})
    client.appliance.get_appliance_ports = AsyncMock(return_value=[{"number": 1}])
    client.appliance.update_vpn_status = AsyncMock(return_value={"mode": "hub"})

    repo = MerakiRepository(client)
    assert await repo.async_reboot_device("S1") == {"success": True}
    assert await repo.async_get_switch_port_statuses("S1") == [{"portId": "1"}]
    assert await repo.async_cycle_switch_ports("S1", ["1"]) == {"ports": ["1"]}
    assert await repo.async_get_appliance_ports("N1") == [{"number": 1}]
    assert await repo.async_update_vpn_status("N1", "hub") == {"mode": "hub"}

    err = ApiClientCommunicationError("down")
    client.async_reboot_device.side_effect = err
    client.async_get_switch_port_statuses.side_effect = err
    client.async_cycle_switch_ports.side_effect = RuntimeError("fail")
    client.appliance.get_appliance_ports.side_effect = err
    client.appliance.update_vpn_status.side_effect = err

    assert await repo.async_reboot_device("S1") is None
    assert await repo.async_get_switch_port_statuses("S1") is None
    assert await repo.async_cycle_switch_ports("S1", ["1"]) is None
    assert await repo.async_get_appliance_ports("N1") is None
    assert await repo.async_update_vpn_status("N1", "hub") is None
