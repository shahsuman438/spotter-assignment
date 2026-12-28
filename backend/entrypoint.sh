#!/bin/sh
set -e

echo "Waiting for Postgres..."
python - <<'PY'
import os, sys, time
import psycopg

# DATABASE_URL (hosted platforms) wins over the POSTGRES_* variables (Compose).
dsn = os.getenv("DATABASE_URL") or (
    f"host={os.getenv('POSTGRES_HOST', 'localhost')} "
    f"port={os.getenv('POSTGRES_PORT', '5432')} "
    f"dbname={os.getenv('POSTGRES_DB', 'spotter')} "
    f"user={os.getenv('POSTGRES_USER', 'spotter')} "
    f"password={os.getenv('POSTGRES_PASSWORD', 'spotter')}"
)
for attempt in range(30):
    try:
        psycopg.connect(dsn, connect_timeout=2).close()
        sys.exit(0)
    except psycopg.OperationalError:
        time.sleep(1)
sys.exit("Postgres not reachable after 30s")
PY

python manage.py migrate --noinput

if [ "${DJANGO_DEBUG:-false}" != "true" ]; then
  python manage.py collectstatic --noinput
fi

exec "$@"
