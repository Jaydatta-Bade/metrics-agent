# Base image tag is pinned; the monthly scheduled build picks up OS security patches.
# For stricter "golden image" control, pin by digest: python:3.12-slim@sha256:...
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Apply OS security updates and run as a non-root user.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app/ app/
COPY semantic_layer/ semantic_layer/

USER appuser
EXPOSE 8080

# Cloud Run injects PORT; default to 8080 for local runs.
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}
