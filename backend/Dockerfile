FROM python:3.11-slim

WORKDIR /app

# Copy everything (source needed for pip install)
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

# Run migrations, seed, then start the server
CMD ["sh", "-c", "echo '--- alembic ---' && alembic upgrade head 2>&1 && echo '--- seed ---' && python -m app.seed 2>&1 && echo '--- uvicorn ---' && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
