"""Meraki API client wrapper facade."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from typing import Any, cast

import meraki
import meraki.aio
from homeassistant.core import HomeAssistant

from ...core.errors import (
    ApiClientCommunicationError,
    MerakiAuthenticationError,
    MerakiInformationalError,
    MerakiTrafficAnalysisError,
    MerakiVlansDisabledError,
)
from .endpoints.appliance import ApplianceEndpoints
from .endpoints.camera import CameraEndpoints
from .endpoints.devices import DevicesEndpoints
from .endpoints.network import NetworkEndpoints
from .endpoints.organization import OrganizationEndpoints
from .endpoints.sensor import SensorEndpoints
from .endpoints.switch import SwitchEndpoints
from .endpoints.wireless import WirelessEndpoints
from .protocol import (
    ApplianceEndpointsProtocol,
    CameraEndpointsProtocol,
    DevicesEndpointsProtocol,
    NetworkEndpointsProtocol,
    OrganizationEndpointsProtocol,
    SensorEndpointsProtocol,
    SwitchEndpointsProtocol,
    WirelessEndpointsProtocol,
)
from .shared_cache import MerakiApiCache

_LOGGER = logging.getLogger(__name__)

_MAX_CONCURRENT_REQUESTS = 5

FRIENDLY_FEATURE_NAMES = {
    "getNetworkTraffic": "Network traffic analysis",
    "getNetworkApplianceVlans": "VLAN tracking",
    "getNetworkAppliancePorts": "Appliance port tracking",
    "getNetworkApplianceTraffic": "Appliance traffic analysis",
    "getNetworkApplianceFirewallL3FirewallRules": "L3 firewall rules",
    "getNetworkApplianceL7FirewallRules": "L7 firewall rules",
    "getNetworkApplianceContentFiltering": "Content filtering",
    "getNetworkApplianceVpnSiteToSiteVpn": "Site-to-site VPN",
    "getNetworkEvents": "Network events",
    "getDeviceCameraAnalyticsRecent": "Camera analytics",
}

_DICT_ENDPOINTS = frozenset(
    {
        "getNetworkApplianceFirewallL3FirewallRules",
        "getNetworkApplianceL7FirewallRules",
        "getNetworkApplianceContentFiltering",
        "getNetworkApplianceVpnSiteToSiteVpn",
        "getNetworkApplianceSettings",
        "getNetworkApplianceTrafficShaping",
        "getNetworkEvents",
        "getDeviceCameraVideoSettings",
        "getDeviceCameraSense",
    }
)


class MerakiClient:
    """Facade for the Meraki Dashboard API client."""

    appliance: ApplianceEndpointsProtocol
    camera: CameraEndpointsProtocol
    devices: DevicesEndpointsProtocol
    network: NetworkEndpointsProtocol
    organization: OrganizationEndpointsProtocol
    switch: SwitchEndpointsProtocol
    wireless: WirelessEndpointsProtocol
    sensor: SensorEndpointsProtocol

    def __init__(
        self,
        hass: HomeAssistant,
        api_key: str,
        org_id: str | None = None,
        base_url: str = "https://api.meraki.com/api/v1",
        enabled_networks: list[str] | None = None,
    ) -> None:
        """Initialize the API client and compose endpoint handlers."""
        self._api_key = api_key
        self._org_id = org_id
        self._hass = hass
        self._base_url = base_url
        self.enabled_networks = enabled_networks or []
        self.dashboard: meraki.aio.AsyncDashboardAPI | None = None
        self._semaphore = asyncio.Semaphore(_MAX_CONCURRENT_REQUESTS)
        self.api_cache = MerakiApiCache()
        self.request_count = 0
        self._disabled_features: set[str] = set()
        self._enable_vpn_management = False

        self.organization = OrganizationEndpoints(self)
        self.appliance = ApplianceEndpoints(self, self._hass)
        self.camera = CameraEndpoints(self)
        self.devices = DevicesEndpoints(self)
        self.network = NetworkEndpoints(self)
        self.sensor = SensorEndpoints(self)
        self.switch = SwitchEndpoints(self)
        self.wireless = WirelessEndpoints(self)

    @property
    def has_dashboard(self) -> bool:
        """Check if the dashboard is initialized."""
        return self.dashboard is not None

    async def async_setup(self) -> None:
        """Perform asynchronous setup of the API client."""
        if self.dashboard is not None:
            return
        self.dashboard = meraki.aio.AsyncDashboardAPI(
            api_key=self._api_key,
            base_url=self._base_url,
            output_log=False,
            print_console=False,
            suppress_logging=True,
            maximum_retries=3,
            wait_on_rate_limit=True,
            nginx_429_retry_wait_time=2,
            smart_flow_enabled=False,
            smart_flow_cache_mode="off",
            smart_flow_cache_path=None,
            smart_flow_logging=False,
        )
        if hasattr(self.dashboard, "__aenter__"):
            await self.dashboard.__aenter__()

    async def async_close(self) -> None:
        """Close the underlying Meraki dashboard session."""
        if self.dashboard is None:
            return
        dashboard = self.dashboard
        self.dashboard = None
        if hasattr(dashboard, "__aexit__"):
            try:
                await dashboard.__aexit__(None, None, None)
            except OSError as err:
                _LOGGER.debug("Ignoring SDK cache write error on close: %s", err)

    def _extract_network_id(
        self, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> str | None:
        """Extract network_id from call arguments for feature blacklisting."""
        network_id = kwargs.get("networkId") or kwargs.get("network_id")
        if network_id:
            return str(network_id)
        if args and isinstance(args[0], str) and args[0].startswith(("N_", "L_")):
            return args[0]
        return None

    def _empty_default(self, endpoint: str) -> Any:
        """Return a safe empty container matching the endpoint response shape."""
        return {} if endpoint in _DICT_ENDPOINTS else []

    def _handle_sdk_error(
        self, err: meraki.APIError, endpoint: str, network_id: str | None
    ) -> Any:
        """Translate Meraki SDK errors into typed integration exceptions."""
        error_msg = str(err)
        status_code = getattr(err, "status", None)

        if status_code in (401, 403):
            raise MerakiAuthenticationError(
                f"Authentication failed (HTTP {status_code}): {err}"
            ) from err

        if status_code == 429:
            raise err

        if "Traffic Analysis with Hostname Visibility" in error_msg:
            _LOGGER.debug("Meraki Traffic Analysis disabled: %s", err)
            raise MerakiTrafficAnalysisError(error_msg) from err

        if "VLANs are not enabled" in error_msg:
            _LOGGER.debug("Meraki VLANs disabled: %s", err)
            raise MerakiVlansDisabledError(error_msg) from err

        if status_code == 400 and (
            "not enabled" in error_msg.lower() or "must be enabled" in error_msg.lower()
        ):
            feature_name = FRIENDLY_FEATURE_NAMES.get(endpoint, endpoint)
            _LOGGER.warning(
                "%s is not enabled for network %s and will not be checked "
                "until the integration restarts.",
                feature_name.capitalize(),
                network_id or "Unknown",
            )
            self.mark_feature_disabled(endpoint, network_id)
            return self._empty_default(endpoint)

        if status_code == 400:
            _LOGGER.debug("Meraki API informational 400 error: %s", err)
            raise MerakiInformationalError(error_msg) from err

        _LOGGER.warning("Meraki API Error encountered: %s", err)
        raise ApiClientCommunicationError(
            f"Error communicating with Meraki API: {err}"
        ) from err

    async def run_async(
        self,
        func: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Run an asynchronous API callable bounded by the client semaphore."""
        kwargs.pop("priority", None)
        network_id = self._extract_network_id(args, kwargs)
        endpoint = getattr(func, "__name__", "mocked_endpoint")

        if self.is_feature_disabled(endpoint, network_id):
            _LOGGER.debug("Skipping blacklisted endpoint: %s", endpoint)
            return self._empty_default(endpoint)

        async with self._semaphore:
            self.request_count += 1
            try:
                result = func(*args, **kwargs)
                if inspect.isawaitable(result):
                    return await result
                return result
            except (meraki.APIError, meraki.AsyncAPIError) as err:
                return self._handle_sdk_error(err, endpoint, network_id)
            except Exception as err:
                _LOGGER.warning(
                    "Unexpected Meraki API error (%s): %s", type(err).__name__, err
                )
                if "JSON" in str(err):
                    raise ApiClientCommunicationError(
                        f"Invalid JSON response from Meraki API: {err}"
                    ) from err
                raise ApiClientCommunicationError(
                    f"An unexpected error occurred: {err}"
                ) from err

    async def run_with_semaphore(self, coro: Awaitable[Any]) -> Any:
        """Await an API coroutine (concurrency is enforced inside run_async)."""
        return await coro

    async def run_with_cache(
        self, key: str, fetch_coro: Any, ttl: int | None = None
    ) -> Any:
        """Run an awaitable with the shared cache and lock."""
        return await self.api_cache.async_get_or_fetch(key, fetch_coro, ttl)

    def mark_feature_disabled(
        self, feature: str, network_id: str | None = None
    ) -> None:
        """Mark a feature as disabled for the current session."""
        key = f"{feature}_{network_id}" if network_id else feature
        self._disabled_features.add(key)
        _LOGGER.debug("Feature %s marked as disabled for the session", key)

    def is_feature_disabled(self, feature: str, network_id: str | None = None) -> bool:
        """Check if a feature is disabled for the current session."""
        key = f"{feature}_{network_id}" if network_id else feature
        return key in self._disabled_features

    @property
    def organization_id(self) -> str | None:
        """Get the organization ID."""
        return self._org_id

    async def register_webhook(
        self,
        webhook_url: str,
        secret: str,
        config_entry_id: str,
        validator: str | None = None,
    ) -> list[str]:
        """Register a webhook with the Meraki API."""
        return await self.network.register_webhook(
            webhook_url, secret, config_entry_id, validator
        )

    async def unregister_webhook(self, config_entry_id: str) -> None:
        """Unregister a webhook with the Meraki API."""
        await self.network.unregister_webhook(config_entry_id)

    async def async_reboot_device(self, serial: str) -> dict[str, Any]:
        """Reboot a device via the appliance endpoint handler."""
        return cast(dict[str, Any], await self.appliance.reboot_device(serial))

    async def get_organizations(self) -> list[dict[str, Any]]:
        """Fetch organizations using the composed handler."""
        return await self.organization.get_organizations()

    async def async_get_switch_port_statuses(
        self,
        serial: str,
    ) -> list[dict[str, Any]]:
        """Get switch port statuses via the switch endpoint handler."""
        return await self.switch.get_device_switch_ports_statuses(serial)

    async def async_cycle_switch_ports(
        self,
        serial: str,
        ports: list[str],
    ) -> dict[str, Any]:
        """Cycle switch ports via the switch endpoint handler."""
        return cast(
            dict[str, Any], await self.switch.cycle_device_switch_ports(serial, ports)
        )
