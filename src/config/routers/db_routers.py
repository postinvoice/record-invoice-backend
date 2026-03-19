"""Database router to send reads to read-replicas and writes to primary.

Behavior:
 - db_for_read: use a replica if available (random pick); fall back to 'default'
 - db_for_write: always use 'default'
 - allow_relation: True when both objects are on the same DB or either DB is primary/replica set
 - allow_migrate: only allow migrations on 'default'

This file is referenced by `DATABASE_ROUTERS = ["sshp.db_routers.AuthRouter"]` in settings.
"""

import random
import threading
from django.conf import settings
from django.db import connections


class Router:
    """A simple router that sends reads to replicas and writes to the default DB.

    It picks a replica at random from settings.DATABASES keys excluding 'default'.
    For predictable behavior in tests you can replace random.choice with a fixed selection.
    """

    def __init__(self):
        # Only use replicas that have HOST configured (avoids Unix socket when env is unset)
        databases = getattr(settings, "DATABASES", {})
        self._replicas = [
            k for k in databases if k != "default" and databases.get(k, {}).get("HOST")
        ]
        # thread-local index for optional round-robin in the future
        self._local = threading.local()

    def db_for_read(self, model, **hints):
        """Route read operations to a replica if available; else default."""
        if connections["default"].in_atomic_block:
            return "default"

        if not self._replicas:
            return "default"
        # Choose a replica at random to distribute read load
        try:
            return random.choice(self._replicas)
        except Exception:
            return self._replicas[0]

    def db_for_write(self, model, **hints):
        """All writes go to primary (default)."""
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        """Allow any relation if both objects belong to the same DB alias set (primary/replica).

        This is a permissive policy: relations within the cluster are allowed.
        """
        db_list = list(getattr(settings, "DATABASES", {}).keys())
        if obj1._state.db and obj2._state.db:
            if obj1._state.db == obj2._state.db:
                return True
            # allow relation if both DBs are part of this cluster
            if obj1._state.db in db_list and obj2._state.db in db_list:
                return True
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        """Ensure that migrations only run on the primary (default) database."""
        return db == "default"
