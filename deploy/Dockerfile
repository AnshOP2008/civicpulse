# Hugging Face Docker Space (also runs anywhere Docker does): web app + API on one origin, port 7860.
# Build context = a staged snapshot of the repository (see deploy/stage.py).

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
# Spaces run the container as uid 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUTF8=1 PYTHONUNBUFFERED=1 \
    HF_HOME=/home/user/.cache/huggingface
WORKDIR /home/user/app

COPY --chown=user services/api/requirements.txt services/api/requirements.txt
RUN pip install --no-cache-dir --user torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir --user -r services/api/requirements.txt

# Models fetched at build time so the first request is not a download.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')" \
 && python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"

COPY --chown=user . .
COPY --chown=user --from=web /src/apps/web/dist ./apps/web/dist

ENV ALLOWED_ORIGINS="" AUTO_SEED=false ENABLE_SCHEDULER=true DEMO_MODE=true WHISPER_MODEL=small
EXPOSE 7860
CMD ["sh", "deploy/start.sh"]
