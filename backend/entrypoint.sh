#!/bin/sh
set -e
python manage.py migrate --noinput
python manage.py createcachetable || true
python manage.py collectstatic --noinput
# Procesos con hilos y concurrencia acotada (WEB_WORKERS x WEB_THREADS peticiones a la vez);
# lo que exceda espera en fila en lugar de fallar.
exec gunicorn replantea.wsgi:application \
    -k gthread \
    --bind 0.0.0.0:8000 \
    --workers "${WEB_WORKERS:-3}" \
    --threads "${WEB_THREADS:-6}" \
    --timeout 120 \
    --keep-alive 5 \
    --access-logfile -
