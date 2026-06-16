FROM python:3.12-slim AS base

# System deps for sentence-transformers, PyMuPDF, and Playwright (crawl4ai)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    libglib2.0-0 \
    libgomp1 \
    libgl1 \
    # Playwright / Chromium runtime deps
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt \
 && crawl4ai-setup

# ---------------------------------------------------------------------------
FROM base AS dev
# Source is mounted as a volume — no COPY needed.
# Container stays alive for `docker compose exec pipeline bash`.
CMD ["tail", "-f", "/dev/null"]

# ---------------------------------------------------------------------------
FROM base AS prod
COPY . .
CMD ["python", "main.py"]
