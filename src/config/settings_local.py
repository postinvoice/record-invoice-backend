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
