# The Oracle — Alexa skill backend. Small, non-root, runtime-only deps.
FROM python:3.13-slim

# No .pyc, unbuffered logs (so docker logs is live).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install deps first for layer caching (runtime only — tests live in requirements-dev.txt).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code.
COPY app ./app

# Run as an unprivileged user.
RUN useradd --no-create-home --uid 10001 oracle
USER oracle

EXPOSE 8130

# 2 workers is plenty for Alexa's serial, low-QPS traffic on a Pi.
CMD ["gunicorn", "--workers", "2", "--bind", "0.0.0.0:8130", "--timeout", "30", "--access-logfile", "-", "app.web:app"]
