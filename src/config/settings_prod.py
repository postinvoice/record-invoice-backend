import os
from celery.schedules import crontab

from .settings import *

DEBUG = os.environ.get("DEBUG", default=0)

ALLOWED_HOSTS = [
    "recordinvoice.com",
    "www.recordinvoice.com",
    "record-invoice-backend-master.onrender.com",
    "localhost",
]

CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_HEADERS = ["*"]
CORS_ALLOW_METHODS = ["*"]
CORS_ALLOW_CREDENTIALS = True

DATABASES = {
    "default": {
        "NAME": os.environ.get("SQL_DATABASE"),
        "ENGINE": os.environ.get("SQL_ENGINE", "django.db.backends.postgresql"),
        "USER": os.environ.get("SQL_USER"),
        "PASSWORD": os.environ.get("SQL_PASSWORD"),
        "HOST": os.environ.get("SQL_HOST"),
        "PORT": os.environ.get("SQL_PORT"),
    },
    # "replica1": {
    #     "NAME": os.environ.get("SQL_DATABASE_REPLICA_1"),
    #     "ENGINE": os.environ.get("SQL_ENGINE"),
    #     "USER": os.environ.get("SQL_USER_REPLICA_1"),
    #     "PASSWORD": os.environ.get("SQL_PASSWORD_REPLICA_1"),
    #     "HOST": os.environ.get("SQL_HOST_REPLICA_1"),
    #     "PORT": os.environ.get("SQL_PORT_REPLICA_1"),
    # },
    # "replica2": {
    #     "NAME": os.environ.get("SQL_DATABASE_REPLICA_2"),
    #     "ENGINE": os.environ.get("SQL_ENGINE"),
    #     "USER": os.environ.get("SQL_USER_REPLICA_2"),
    #     "PASSWORD": os.environ.get("SQL_PASSWORD_REPLICA_2"),
    #     "HOST": os.environ.get("SQL_HOST_REPLICA_2"),
    #     "PORT": os.environ.get("SQL_PORT_REPLICA_2"),
    # },
}


CELERY_BEAT_SCHEDULE = {
    # # "vegitables-daily-price": {
    # #     "task": "vegitable-daily-price",
    # #     "schedule": crontab(minute="*"),
    # # },
    # # Execute daily at midnight.
    # "invoice-due-status-mid-night": {
    #     "task": "invoice-due-status",
    #     "schedule": crontab(minute=0, hour=1),
    # },
    # # Execute daily at 8 Am.
    # "invoice-due-status-morning": {
    #     "task": "invoice-due-status",
    #     "schedule": crontab(minute=51, hour=11),
    # },
}
