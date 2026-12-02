FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODPACK_DIR=/modpack \
    MODSYNC_LOCKFILE=/app/modpack.lock.json \
    MODSYNC_LOCKFILE_CHECK=strict

COPY pyproject.toml ./
COPY app ./app
# The repo-root lockfile, copied into this context by `python3 -m builder build` and the publish workflow.
COPY modpack.lock.json ./
RUN pip install --no-cache-dir . && \
    adduser --system --no-create-home --group appuser

USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--ws-max-size", "4096"]
