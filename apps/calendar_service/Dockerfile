FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CALENDAR_AUTH_ENABLED=true \
    CALENDAR_AUTO_CREATE_SCHEMA=false

WORKDIR /app

COPY apps/calendar_service/pyproject.toml apps/calendar_service/pyproject.toml
COPY apps/calendar_service/src apps/calendar_service/src
COPY apps/calendar_service/alembic.ini apps/calendar_service/alembic.ini

RUN pip install --no-cache-dir ./apps/calendar_service \
    && useradd --system --uid 10001 --no-create-home app \
    && mkdir /data \
    && chown app:app /data

WORKDIR /app/apps/calendar_service
USER app
EXPOSE 8000

CMD ["uvicorn", "calendar_service.main:app", "--host", "0.0.0.0", "--port", "8000", "--ssl-certfile", "/run/secrets/tls.crt", "--ssl-keyfile", "/run/secrets/tls.key"]
