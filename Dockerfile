# ── CV Matcher Dockerfile ──────────────────────────────────────
# Multi-arch: works on Raspberry Pi 4 (arm64/armv7) AND x86_64.
# Build: docker build -t cv-matcher .
# Run:   docker compose up

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

# System deps for lxml, pdfplumber, numpy
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxml2-dev libxslt1-dev \
    libjpeg-dev libpng-dev \
    libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Persistent data dir (model weights, samples, schedule state)
RUN mkdir -p /app/ml/data /app/scheduler/data

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8080/ || exit 1

CMD ["python", "run.py"]
