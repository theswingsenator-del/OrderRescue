FROM python:3.11-slim

WORKDIR /app

# Copy everything (source needed for pip install)
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

# Render sets $PORT; default 8000 for local
CMD ["sh", "-c", "echo '--- alembic ---' && alembic upgrade head && echo '--- seed ---' && python -m app.seed && echo '--- uvicorn ---' && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
