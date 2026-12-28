FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DROIDPULSE_DB_PATH=/data/droidpulse.db

WORKDIR /app

# adb é usado somente pelo provedor self-hosted redroid.
RUN apt-get update \
    && apt-get install -y --no-install-recommends adb ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py providers.py worker.py portability.py migrate.py .

RUN mkdir -p /data && useradd --system --uid 10001 droidpulse && chown -R droidpulse:droidpulse /app /data
USER droidpulse

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv('PORT','8000')}/health', timeout=3)"

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
