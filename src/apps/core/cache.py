"""Versioned Redis caching helpers with safe fallback and O(1) invalidation."""

import hashlib
import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

VERSION_TTL = 60 * 60 * 24 * 7  # 7 days


def _version_key(namespace: str, scope_id) -> str:
    return f"v:{namespace}:{scope_id}"


def get_cache_version(namespace: str, scope_id) -> int:
    key = _version_key(namespace, scope_id)
    try:
        ver = cache.get(key)
        if ver is None:
            cache.set(key, 1, VERSION_TTL)
            return 1
        return int(ver)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cache version read failed (%s): %s", key, exc)
        return 0


def bump_cache_version(namespace: str, scope_id) -> None:
    """Invalidate all cached entries under ``(namespace, scope_id)`` in O(1)."""
    if scope_id is None:
        return
    key = _version_key(namespace, scope_id)
    try:
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 2, VERSION_TTL)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cache version bump failed (%s): %s", key, exc)


def make_versioned_key(namespace: str, scope_id, suffix: str = "default") -> str:
    ver = get_cache_version(namespace, scope_id)
    if len(suffix) > 64:
        suffix = hashlib.sha256(suffix.encode("utf-8")).hexdigest()[:24]
    return f"c:{namespace}:{scope_id}:v{ver}:{suffix}"


def safe_cache_get(key: str, default=None):
    try:
        return cache.get(key, default)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cache GET failed (%s): %s", key, exc)
        return default


def safe_cache_set(key: str, value, timeout: int = 300) -> bool:
    try:
        cache.set(key, value, timeout)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cache SET failed (%s): %s", key, exc)
        return False


def get_org_or_user_scope(user, active_org=None) -> str:
    if active_org is not None:
        return f"org:{active_org.pk}"
    if user is not None and getattr(user, "pk", None):
        return f"user:{user.pk}"
    return "anon"
