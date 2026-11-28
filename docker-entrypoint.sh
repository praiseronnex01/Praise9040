#!/bin/sh
set -eu

if [ -z "${DATABASE_URL:-}" ] && [ -n "${MYSQL_HOST:-}" ]; then
    DATABASE_URL="$(python - <<'PY'
import os
from urllib.parse import quote

user = quote(os.environ.get("MYSQL_USER", "fileshare"), safe="")
password = quote(os.environ.get("MYSQL_PASSWORD", ""), safe="")
host = os.environ.get("MYSQL_HOST", "127.0.0.1")
port = os.environ.get("MYSQL_PORT", "3306")
database = quote(os.environ.get("MYSQL_DATABASE", "fileshare"), safe="")
print(f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4")
PY
)"
    export DATABASE_URL
fi

python -m flask --app app init-db
exec "$@"
