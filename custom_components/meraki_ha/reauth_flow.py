"""Reauthentication flow for the Meraki Home Assistant integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.meraki_ha.const.config import (
    CONF_MERAKI_API_KEY,
    CONF_MERAKI_ORG_ID,
)

from .authentication import validate_meraki_credentials
from .core.errors import InvalidOrgID, MerakiConnectionError

if TYPE_CHECKING:
    from .config_flow import MerakiConfigFlow

_LOGGER = logging.getLogger(__name__)


async def async_step_reauth(
    self: MerakiConfigFlow,
    entry_data: Mapping[str, Any],
) -> config_entries.ConfigFlowResult:
    """Handle initiation of reauthentication."""
    return await self.async_step_reauth_confirm()


async def async_step_reauth_confirm(
    self: MerakiConfigFlow,
    user_input: dict[str, Any] | None = None,
) -> config_entries.ConfigFlowResult:
    """Handle reauthentication credential submission."""
    errors: dict[str, str] = {}
    reauth_entry = self._get_reauth_entry()

    if user_input is not None:
        try:
            await validate_meraki_credentials(
                self.hass,
                user_input[CONF_MERAKI_API_KEY],
                user_input[CONF_MERAKI_ORG_ID],
            )
            _LOGGER.info("Meraki reauthentication successful.")
            return self.async_update_reload_and_abort(
                reauth_entry,
                data_updates={
                    CONF_MERAKI_API_KEY: user_input[CONF_MERAKI_API_KEY],
                    CONF_MERAKI_ORG_ID: user_input[CONF_MERAKI_ORG_ID],
                },
            )
        except ConfigEntryAuthFailed:
            _LOGGER.warning("Reauthentication failed: Invalid credentials.")
            errors["base"] = "invalid_auth"
        except (InvalidOrgID, ValueError):
            _LOGGER.warning("Reauthentication failed: Invalid Organization ID.")
            errors["base"] = "invalid_org_id"
        except (MerakiConnectionError, aiohttp.ClientError):
            _LOGGER.error("Reauthentication failed: Cannot connect to Meraki API.")
            errors["base"] = "cannot_connect"
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.error("An unexpected error occurred during reauth: %s", err)
            errors["base"] = "unknown"

    org_id = reauth_entry.data.get(CONF_MERAKI_ORG_ID, "")

    return self.async_show_form(
        step_id="reauth_confirm",
        data_schema=vol.Schema(
            {
                vol.Required(CONF_MERAKI_API_KEY): str,
                vol.Required(CONF_MERAKI_ORG_ID, default=org_id): str,
            }
        ),
        errors=errors,
        description_placeholders={"org_id": org_id},
    )
