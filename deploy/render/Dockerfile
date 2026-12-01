# Light image for a 512 MB host (Render free web service). Build context = repository root:
#   docker build -f deploy/render/Dockerfile .
# No torch / sentence-transformers / faster-whisper: TF-IDF router, lexical duplicate detection, LightGBM AQI,
# browser speech input only. The demo city is seeded at build time, so a cold start only opens the database.

# ---- web app ----
FROM node:20-slim AS web
WORKDIR /src
COPY package.json package-lock.json ./
COPY apps ./apps
COPY packages ./packages
RUN npm ci --no-audit --no-fund && npm run build

# ---- API ----
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
ENV PYTHONUTF8=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    USE_EMBEDDINGS=false USE_FINETUNED_ROUTER=false WHISPER_MODEL="" TRANSLATE_MODEL="" INDICTRANS="false" TTS="false" PHOTO_MODEL="" \
    AUTO_SEED=false ENABLE_SCHEDULER=true DEMO_MODE=true ALLOWED_ORIGINS=""
WORKDIR /app

COPY deploy/render/requirements.txt deploy/render/requirements.txt
RUN pip install --no-cache-dir -r deploy/render/requirements.txt

COPY data ./data
COPY ml ./ml
COPY services/api ./services/api
COPY deploy ./deploy
COPY --from=web /src/apps/web/dist ./apps/web/dist

# Seed once at build; the signing secret made during seeding is discarded so each container makes its own.
RUN rm -f services/api/app.db* services/api/.secret services/api/.env \
 && python ml/seed_db.py \
 && rm -f services/api/.secret

EXPOSE 10000
CMD ["sh", "deploy/render/start.sh"]
