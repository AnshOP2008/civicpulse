#!/bin/sh
# Container entrypoint: seed the demo city into a fresh SQLite file (the disk is ephemeral), then serve.
set -e
cd "$(dirname "$0")/.."
if [ ! -f services/api/app.db ]; then
  echo "seeding demo data..."
  python ml/seed_db.py
fi
exec python -m uvicorn serve:app --app-dir deploy --host 0.0.0.0 --port "${PORT:-7860}" \
  --proxy-headers --forwarded-allow-ips "*"
