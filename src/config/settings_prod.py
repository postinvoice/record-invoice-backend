import os
from celery.schedules import crontab
from .settings import *

DEBUG = os.environ.get("DEBUG", "0") == "1"

ALLOWED_HOSTS = [
    "recordinvoice.com",
    "www.recordinvoice.com",
    "record-invoice-backend-master.onrender.com",
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
]

# ALLOWED_HOSTS = [
#     "localhost",
#     "0.0.0.0",
#     "0.0.0.0:8000",
# ]
# ALLOWED_HOSTS = [
#     "recordinvoice.com",
#     "www.recordinvoice.com",
#     "record-invoice-backend-master.onrender.com",
#     "localhost",
#     "0.0.0.0",
#     "127.0.0.1",
#     # Local dev (Docker / gunicorn) often receives Host with port included.
#     "0.0.0.0:8000",
#     "127.0.0.1:8000",
#     "localhost:8000",
# ]

# CORS
# NOTE: Do NOT use wildcard origins together with credentials.
# Browsers block responses when:
#   request uses credentials mode "include" AND
#   Access-Control-Allow-Origin is "*".
CORS_ALLOW_ALL_ORIGINS = True

CAPACITOR_ORIGINS = [
    "capacitor://localhost",
    "capacitor://localhost:80",
    "capacitor://localhost:8080",
    "capacitor://localhost:9000",
]

DEFAULT_WEB_ORIGINS = [
    "https://www.recordinvoice.com",
    "https://recordinvoice.com",
]

env_origins = [
    o.strip()
    for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]
web_origins = env_origins or DEFAULT_WEB_ORIGINS

CORS_ALLOWED_ORIGINS = list(dict.fromkeys(web_origins + CAPACITOR_ORIGINS))

from corsheaders.defaults import default_headers

CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-orginazation-id",
    "x-organization-id",
]
CORS_EXPOSE_HEADERS = [
    "x-orginazation-id",
    "x-organization-id",
]
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_CREDENTIALS = True


DATABASES = {
    "default": {
        "NAME": os.environ.get("SQL_DATABASE"),
        "ENGINE": os.environ.get("SQL_ENGINE", "django.db.backends.postgresql"),
        "USER": os.environ.get("SQL_USER"),
        "PASSWORD": os.environ.get("SQL_PASSWORD"),
        "HOST": os.environ.get("SQL_HOST"),
        "PORT": os.environ.get("SQL_PORT"),
        "OPTIONS": {
            "sslmode": "require",
        },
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
    # Execute every 5 minutes.
    "payment-status": {
        "task": "invoice-due-status",
        "schedule": crontab(minute="*/5"),
    },
    "daily-summary-notification": {
        "task": "daily_summary_notification",
        "schedule": crontab(hour=23, minute=0),
    },
    "weekly-summary-notification": {
        "task": "weekly_summary_notification",
        "schedule": crontab(day_of_week=6, hour=20, minute=0),  # Saturday at 8 PM
    },
    "monthly-summary-notification": {
        "task": "monthly_summary_notification",
        "schedule": crontab(day_of_month=1, hour=21, minute=0),  # 1st of month at 9 PM
    },
    "truncate-celery-logs": {
        "task": "truncate-celery-logs",
        "schedule": crontab(day_of_week=6, hour=0, minute=0),  # Saturday at midnight
    },
}
