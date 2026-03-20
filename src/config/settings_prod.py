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

# ALLOWED_HOSTS = [
#     "localhost",
#     "0.0.0.0",
#     "0.0.0.0:8000",
# ]
ALLOWED_HOSTS = [
    "recordinvoice.com",
    "www.recordinvoice.com",
    "record-invoice-backend-master.onrender.com",
    "localhost",
    "0.0.0.0",
    "127.0.0.1",
    # Local dev (Docker / gunicorn) often receives Host with port included.
    "0.0.0.0:8000",
    "127.0.0.1:8000",
    "localhost:8000",
]

# CORS
# NOTE: Do NOT use wildcard origins together with credentials.
# Browsers block responses when:
#   request uses credentials mode "include" AND
#   Access-Control-Allow-Origin is "*".
CORS_ALLOW_ALL_ORIGINS = False

# Comma-separated list works well for different deploy environments.
# Example (env): https://www.recordinvoice.com,https://recordinvoice.com
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        ",".join(
            [
                "https://www.recordinvoice.com",
                "https://recordinvoice.com",
                # Capacitor (mobile)
                "capacitor://localhost",
                "capacitor://localhost:80",
                "capacitor://localhost:8080",
                "capacitor://localhost:9000",
                # Local development (Quasar / Vue)
                "http://localhost",
                "http://localhost:8080",
                "http://localhost:9000",
                "http://127.0.0.1",
                "http://127.0.0.1:8080",
                "http://127.0.0.1:9000",
            ]
        ),
    ).split(",")
    if origin.strip()
]

# Keep this broad enough for common DRF/JWT usage.
CORS_ALLOW_HEADERS = [
    "authorization",
    "content-type",
    "accept",
    "x-csrftoken",
    "x-requested-with",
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
