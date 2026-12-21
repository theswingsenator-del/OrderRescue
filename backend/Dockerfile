FROM python:3.11-slim

WORKDIR /app

# Copy everything (source needed for pip install)
COPY . .

# Install dependencies
RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app

# Run migrations, seed, then start the server
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
