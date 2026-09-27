#!/bin/sh
set -e

if [ "${DEVELOPMENT:-}" = "prod" ] || [ "${ENV:-}" = "production" ] || [ "${DJANGO_ENV:-}" = "production" ]; then
  export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings_prod}"
fi

# Run migrations (optional but recommended)
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  python manage.py collectstatic --noinput
  python manage.py migrate --noinput
  echo "migration successfull"
fi


if [ $# -gt 0 ]; then
  echo "Executing command: $@"
  exec "$@"
else
  echo "Checking Redis connection..."
  if python -c "
import os, sys, redis
broker_url = os.environ.get('REDIS_URL', os.environ.get('CELERY_BROKER_URL', 'redis://:recinv@cache:6379/0'))
try:
    ssl_opts = {}
    if broker_url.startswith('rediss://'):
        ssl_opts = {'ssl_cert_reqs': None}
    r = redis.from_url(broker_url, **ssl_opts)
    r.ping()
    print('SUCCESS: Redis connection verified.')
    sys.exit(0)
except Exception as e:
    print('ERROR: Redis connection failed:', str(e))
    sys.exit(1)
"; then
    echo "Starting Celery worker in background..."
    celery -A config worker --loglevel=info --concurrency=1 --max-tasks-per-child=10 &
    echo "Starting Celery beat in background..."
    celery -A config beat --loglevel=info &
  else
    echo "WARNING: Redis connection failed. Celery worker not started."
  fi

  # Start Gunicorn
  exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --timeout 180
fi