import os
from celery.schedules import crontab
from dotenv import load_dotenv
from pathlib import Path

from .settings import *

DEBUG = True
ALLOWED_HOSTS = ["*"]
from corsheaders.defaults import default_headers

CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-orginazation-id",
    "x-organization-id",
]
CORS_EXPOSE_HEADERS = [
    "x-orginazation-id",
    "x-organization-id",
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(BASE_DIR, "test_db.sqlite3"),
    },
}

# Disable database router for tests
DATABASE_ROUTERS = []

import re

# SQLite compatibility for test runners: convert PostgreSQL schema.table to schema_table
from django.db.backends.sqlite3.base import DatabaseWrapper as SQLiteDatabaseWrapper
_orig_create_cursor = SQLiteDatabaseWrapper.create_cursor

def _safe_create_cursor(self, name=None):
    cursor = _orig_create_cursor(self, name)
    _orig_exec = cursor.execute
    def _safe_exec(query, params=None):
        if isinstance(query, str):
            upper_q = query.upper()
            if "CREATE SCHEMA" in upper_q:
                return cursor
            if "FUNCTION" in upper_q or "TRIGGER" in upper_q or "PROCEDURE" in upper_q or "PLPGSQL" in upper_q:
                return cursor
            query = re.sub(r'"([a-zA-Z0-9_]+_data|public)"\."([a-zA-Z0-9_]+)"', r'"\1_\2"', query)
        try:
            if params is None:
                return _orig_exec(query)
            return _orig_exec(query, params)
        except Exception as e:
            if "already exists" in str(e).lower() and "index" in str(e).lower():
                return cursor
            raise
    cursor.execute = _safe_exec
    return cursor

SQLiteDatabaseWrapper.create_cursor = _safe_create_cursor






CELERY_BEAT_SCHEDULE = {
    # # Execute daily at midnight.
    # "invoice-due-status-every-minute": {
    #     "task": "invoice-due-status",
    #     "schedule": crontab(minute="*"),
    # },
    # # Execute daily at 8 Am.
    # "invoice-due-status-morning": {
    #     "task": "invoice-due-status",
    #     "schedule": crontab(minute=0, hour=8),
    # },
}
