"""API response formatting and validation."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from typing import Any, get_type_hints

from ...errors import MerakiConnectionError, MerakiInformationalError

_LOGGER = logging.getLogger(__name__)


def _resolve_return_annotation(func: Callable[..., Any]) -> Any:
    """Resolve the return annotation even under PEP 563 postponed annotations."""
    try:
        hints = get_type_hints(func)
        if "return" in hints:
            return hints["return"]
    except Exception as err:
        _LOGGER.debug("Could not resolve type hints for %s: %s", func.__name__, err)
    return inspect.signature(func).return_annotation


def get_safe_return_value(
    func: Callable[..., Any], error_msg: str | None = None
) -> Any:
    """Get a safe return value based on the function's return type annotation."""
    return_type = _resolve_return_annotation(func)
    if return_type is list or getattr(return_type, "__origin__", None) is list:
        return []
    if return_type is dict or getattr(return_type, "__origin__", None) is dict:
        return {}
    if isinstance(return_type, str):
        stripped = return_type.strip()
        if stripped.startswith(("list[", "list", "List[")):
            return []
        if stripped.startswith(("dict[", "dict", "Dict[")):
            return {}
    if error_msg:
        return MerakiInformationalError(error_msg)
    return {}


def validate_response(response: Any) -> Any:
    """Validate and normalize an API response."""
    if response is None:
        _LOGGER.warning("Empty response from API")
        return {}

    if isinstance(response, dict):
        if not response:
            _LOGGER.warning("Empty response dictionary from API")
        return response

    if isinstance(response, list):
        return response

    if isinstance(response, (str, int, float, bool)):
        return {"value": response}

    raise MerakiConnectionError(
        f"Invalid response format: {type(response)}. Expected dict or list."
    )
