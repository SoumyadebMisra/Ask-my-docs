FROM node:22-bookworm-slim AS web
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /workspace
ENV PYTHONUNBUFFERED=1 HF_HOME=/workspace/model-cache
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home appuser \
    && install -d -o appuser -g appuser /workspace/model-cache
COPY askmydocs/ askmydocs/
COPY --from=web /build/dist/ web/dist/
USER appuser
RUN python -c "from askmydocs.service.rag import default_model; default_model()"
ENV HF_HUB_OFFLINE=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.getenv('PORT', '8000') + '/api/health', timeout=3)"]
CMD ["sh", "-c", "exec python -m uvicorn askmydocs.service.api:app --host 0.0.0.0 --workers 1 --port \"${PORT:-8000}\""]
