import os

from celery import Celery
from config.load_setting_module import DJANGO_SETTINGS_MODULE

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", DJANGO_SETTINGS_MODULE)

print(DJANGO_SETTINGS_MODULE, "HERE I AM")

app = Celery("config")

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
# - namespace='CELERY' means all celery-related configuration keys
#   should have a `CELERY_` prefix.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Load task modules from all registered Django apps.
app.autodiscover_tasks()

from celery.schedules import crontab

app.conf.beat_schedule = {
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
        "schedule": crontab(day_of_week=6, hour=20, minute=0), #Saturday at 8 PM
    },
    "monthly-summary-notification": {
        "task": "monthly_summary_notification",
        "schedule": crontab(day_of_week=6, hour=21, minute=0), #Saturday at 9 PM
    },
    "truncate-celery-logs": {
        "task": "truncate-celery-logs",
        "schedule": crontab(day_of_week=6, hour=0, minute=0), #Saturday at midnight
    },
}
