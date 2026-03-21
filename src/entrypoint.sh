#!/bin/sh
set -e

# export DJANGO_SETTINGS_MODULE=config.settings_prod

# Run migrations (optional but recommended)
python manage.py collectstatic --noinput
python manage.py migrate --noinput
echo "migration successfull"

# Start Gunicorn
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000