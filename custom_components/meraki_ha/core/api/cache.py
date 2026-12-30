"""Async timed caching decorator backed by MerakiApiCache."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, Concatenate, ParamSpec, TypeVar

from .shared_cache import MerakiApiCache

P = ParamSpec("P")
T = TypeVar("T")


def _build_cache_key(
    instance: Any, func_name: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> str:
    """Build a class-qualified cache key to prevent cross-endpoint collisions."""
    key_parts = [f"{type(instance).__qualname__}.{func_name}"]
    if args:
        key_parts.extend(str(a) for a in args)
    if kwargs:
        key_parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
    return ":".join(key_parts)


def async_timed_cache(
    timeout: int = 300,
) -> Callable[
    [Callable[Concatenate[Any, P], Awaitable[T]]],
    Callable[Concatenate[Any, P], Awaitable[T]],
]:
    """Cache an async method result using the shared or fallback MerakiApiCache."""

    def decorator(
        func: Callable[Concatenate[Any, P], Awaitable[T]],
    ) -> Callable[Concatenate[Any, P], Awaitable[T]]:
        @wraps(func)
        async def wrapper(self: Any, *args: P.args, **kwargs: P.kwargs) -> T:
            cache_key = _build_cache_key(self, func.__name__, args, kwargs)

            api_client = getattr(self, "_api_client", None)
            if api_client and hasattr(api_client, "run_with_cache"):
                return await api_client.run_with_cache(
                    cache_key, lambda: func(self, *args, **kwargs), ttl=timeout
                )

            fallback_cache: MerakiApiCache | None = getattr(
                self, "_fallback_api_cache", None
            )
            if fallback_cache is None:
                fallback_cache = MerakiApiCache(ttl=timeout)
                self._fallback_api_cache = fallback_cache

            return await fallback_cache.async_get_or_fetch(
                cache_key, lambda: func(self, *args, **kwargs), ttl=timeout
            )

        return wrapper

    return decorator
