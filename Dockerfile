# NOTE: written for deployment but NOT built or run in the development sandbox (no Docker available there).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LPS_ENV=production LPS_INSTANCE_DIR=/data/instance \
    LPS_RESEARCH_DIR=/app/outputs/research LPS_COOKIE_SECURE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m app && mkdir -p /data/instance && chown -R app /data /app
USER app
EXPOSE 8000
# LPS_SECRET_KEY must be supplied at run time (see docker-compose.yml / .env)
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120", "app:create_app()"]
