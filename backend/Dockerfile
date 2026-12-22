FROM python:3.11-slim

WORKDIR /app

# Copy everything (source needed for pip install)
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

# Render sets $PORT; default 8000 for local
# Skip migrations/seed for now — just boot the server to verify it starts
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
