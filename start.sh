#!/usr/bin/env bash
# Arranque en el servidor (Railway): prepara todo y enciende la plataforma.
set -euo pipefail

python manage.py collectstatic --noinput   # estilos (CSS) listos para servir
python manage.py migrate --noinput         # actualiza la base de datos sin borrar nada
python manage.py crear_grupos              # permisos de Secretaría y Docentes

# Primer superusuario (DJANGO_SUPERUSER_*) y demo (CARGAR_DEMO=1): solo la primera vez, nunca cambia lo existente.
python manage.py preparar_servidor

exec gunicorn config.wsgi \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --access-logfile -
