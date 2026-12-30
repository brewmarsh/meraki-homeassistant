"""Shared optimistic UI helper complying with AGENTS.md section 3."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)


async def async_optimistic_update[T](
    entity: Any,
    attr_name: str,
    new_value: T,
    api_call: Callable[[], Awaitable[Any]],
    error_context: str,
) -> None:
    """Apply optimistic state, lock pending updates, call API, rollback on error."""
    previous_value = getattr(entity, attr_name, None)
    setattr(entity, attr_name, new_value)
    entity.async_write_ha_state()

    unique_id = entity.unique_id
    if unique_id and hasattr(entity.coordinator, "register_pending_update"):
        entity.coordinator.register_pending_update(unique_id)

    try:
        await api_call()
    except HomeAssistantError:
        setattr(entity, attr_name, previous_value)
        if unique_id and hasattr(entity.coordinator, "cancel_pending_update"):
            entity.coordinator.cancel_pending_update(unique_id)
        entity.async_write_ha_state()
        raise
    except Exception as err:
        setattr(entity, attr_name, previous_value)
        if unique_id and hasattr(entity.coordinator, "cancel_pending_update"):
            entity.coordinator.cancel_pending_update(unique_id)
        entity.async_write_ha_state()
        _LOGGER.error("Failed %s: %s", error_context, err)
        raise HomeAssistantError(f"Failed {error_context}: {err}") from err
