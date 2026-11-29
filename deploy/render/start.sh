#!/bin/sh
# Render start command: the image already holds a seeded database; seed only if it is missing.
set -e
cd "$(dirname "$0")/../.."
if [ ! -f services/api/app.db ]; then
  echo "seeding demo data..."
  python ml/seed_db.py
fi
# One worker: SQLite, the in-process scheduler and the 512 MB limit all want a single process.
exec python -m uvicorn serve:app --app-dir deploy --host 0.0.0.0 --port "${PORT:-10000}" \
  --workers 1 --proxy-headers --forwarded-allow-ips "*"
