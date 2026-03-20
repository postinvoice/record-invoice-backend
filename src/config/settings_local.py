import os
from celery.schedules import crontab
from dotenv import load_dotenv
from pathlib import Path

from .settings import *

DEBUG = os.environ.get("DEBUG", default=1)
ALLOWED_HOSTS = ["*"]
# CORS_ALLOWED_ORIGINS = ["*"]
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_CREDENTIALS = True


DATABASES = {
    "default": {
        "ENGINE": os.environ.get("SQL_ENGINE"),
        "NAME": os.environ.get("SQL_DATABASE"),
        "USER": os.environ.get("SQL_USER"),
        "PASSWORD": os.environ.get("SQL_PASSWORD"),
        "HOST": os.environ.get("SQL_HOST") or "db",
        "PORT": os.environ.get("SQL_PORT") or "5432",
    },
}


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
