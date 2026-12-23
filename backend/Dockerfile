FROM python:3.11-slim

WORKDIR /app

# Copy everything (source needed for pip install)
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

# Render sets $PORT; default 8000 for local
# Migrations and seed run best-effort; server starts regardless
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed || true; uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
