# Backend image: FastAPI on port 8000, behind nginx. Not exposed to the host.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Dependencies first, so a code change does not reinstall them.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts

# Run as a normal user. /srv/data is for the SQLite file and other runtime output.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /srv/data \
    && chown -R app:app /srv/data
USER app

EXPOSE 8000

# exec form: uvicorn is PID 1 and gets SIGTERM for a clean shutdown.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "10"]
