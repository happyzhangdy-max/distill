# =============================================================================
# Dockerfile — InfoGarden Backend (multi-stage)
# =============================================================================

# ---- Stage 1: Builder ----
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install deps into a venv
COPY requirements.txt .
RUN python -m venv /venv && \
    /venv/bin/pip install --no-cache-dir --upgrade pip && \
    /venv/bin/pip install --no-cache-dir -r requirements.txt

# ---- Stage 2: Runtime ----
FROM python:3.12-slim AS runtime

WORKDIR /app

# Install system deps — Playwright browsers + ffmpeg + Node.js (for yt-dlp JS runtime)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    fonts-noto-color-emoji \
    ffmpeg \
    nodejs \
    && rm -rf /var/lib/apt/lists/*

# Copy venv from builder
COPY --from=builder /venv /venv

# Install Playwright browsers with minimal deps
RUN /venv/bin/playwright install --with-deps chromium

# Copy application code
COPY sources/ sources/
COPY formats/ formats/
COPY templates/ templates/
COPY transcriber.py .
COPY playwright_youtube.py .
COPY infographic.py .
COPY extractor.py .
COPY main.py .
COPY template.html .
COPY .env .env

# Create outputs directory
RUN mkdir -p /app/outputs

# Use the venv
ENV PATH="/venv/bin:$PATH"
ENV PYTHONPATH="/app:$PYTHONPATH"
ENV PYTHONUNBUFFERED=1

# Expose API port
EXPOSE 8000

# Run via uvicorn
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
