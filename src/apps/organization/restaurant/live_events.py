"""Lightweight Redis-backed live event feed for restaurant bell & order alerts.

Designed specifically for WSGI Gunicorn deployments (such as Render Starter):
instead of holding long-lived blocking SSE connections per worker, events are
published to a tiny Redis ring buffer + version counter and read via a <5ms
zero-DB-query `/api/restaurant/events/ping/?since=<version>` endpoint.
"""

import logging
import threading
from django.utils import timezone

from apps.core.cache import safe_cache_get, safe_cache_set

logger = logging.getLogger(__name__)

_MEM_LOCK = threading.Lock()
_MEM_STORE: dict[int, dict] = {}
_MAX_EVENTS = 25
_EVENT_TTL_SECONDS = 3600


def _cache_key(org_id: int) -> str:
    return f"restaurant:live_events:{org_id}"


def publish_restaurant_event(
    org_id: int,
    event_type: str,
    *,
    table_name: str = "",
    title: str = "",
    message: str = "",
    play_sound: bool = True,
    meta: dict | None = None,
) -> dict:
    """Append a live event for an organization and increment its monotonic version."""
    key = _cache_key(org_id)
    now_iso = timezone.now().isoformat()

    state = safe_cache_get(key)
    if not isinstance(state, dict):
        with _MEM_LOCK:
            state = dict(_MEM_STORE.get(org_id) or {"version": 0, "events": []})

    next_ver = int(state.get("version") or 0) + 1
    event = {
        "version": next_ver,
        "type": event_type,
        "table_name": table_name,
        "title": title,
        "message": message,
        "play_sound": bool(play_sound),
        "meta": meta or {},
        "timestamp": now_iso,
    }

    events = list(state.get("events") or [])
    events.append(event)
    if len(events) > _MAX_EVENTS:
        events = events[-_MAX_EVENTS:]

    new_state = {"version": next_ver, "events": events}
    safe_cache_set(key, new_state, timeout=_EVENT_TTL_SECONDS)
    with _MEM_LOCK:
        _MEM_STORE[org_id] = new_state

    return event


def get_restaurant_events(org_id: int, since_version: int = 0) -> dict:
    """Read live events newer than `since_version` with zero database queries."""
    key = _cache_key(org_id)
    state = safe_cache_get(key)
    if not isinstance(state, dict):
        with _MEM_LOCK:
            state = _MEM_STORE.get(org_id) or {"version": 0, "events": []}

    current_ver = int(state.get("version") or 0)
    events = state.get("events") or []
    if since_version > 0:
        new_events = [e for e in events if int(e.get("version") or 0) > since_version]
    else:
        new_events = []

    return {
        "version": current_ver,
        "events": new_events,
    }
