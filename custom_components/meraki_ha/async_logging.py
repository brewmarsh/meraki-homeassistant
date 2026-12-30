"""Module for asynchronous logging utilities."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")


def async_log_time(
    logger: logging.Logger,
    level: int = logging.INFO,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Decorate to log the execution time of an async function."""

    def decorator(func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        """Return the decorator function."""

        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            """Wrap the function and log the execution time."""
            start_time = time.monotonic()
            result = await func(*args, **kwargs)
            end_time = time.monotonic()
            logger.log(
                level,
                "Execution of %s took %.4f seconds",
                func.__name__,
                end_time - start_time,
            )
            return result

        return wrapper

    return decorator
