#!/bin/sh
set -e

if [ "${DEVELOPMENT:-}" = "prod" ] || [ "${ENV:-}" = "production" ] || [ "${DJANGO_ENV:-}" = "production" ]; then
  export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings_prod}"
fi

# Run migrations (optional but recommended)
python manage.py collectstatic --noinput
python manage.py migrate --noinput
echo "migration successfull"

if [ $# -gt 0 ]; then
  echo "Executing command: $@"
  exec "$@"
else
  # Start Gunicorn
  exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --timeout 180
fi