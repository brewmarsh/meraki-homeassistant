"""Schema helper for the Meraki integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from custom_components.meraki_ha.const.config import CONF_IGNORED_NETWORKS


def populate_schema_defaults(
    schema: vol.Schema,
    defaults: dict[str, Any],
    network_options: list[dict[str, str]] | None = None,
) -> vol.Schema:
    """Populate a schema with default values for the options form."""
    new_schema_keys = {}
    for key, value in schema.schema.items():
        key_name = key.schema
        if key_name in defaults:
            key = type(key)(key.schema, default=defaults[key.schema])

        if (
            key_name == CONF_IGNORED_NETWORKS
            and isinstance(value, selector.SelectSelector)
            and network_options is not None
        ):
            new_config = value.config.copy()
            new_config["options"] = network_options  # type: ignore[typeddict-item]
            value = selector.SelectSelector(new_config)

        new_schema_keys[key] = value
    return vol.Schema(new_schema_keys)
