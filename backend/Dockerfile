# Backend image: FastAPI on port 8000, behind nginx. Not exposed to the host.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Gujarati and Devanagari glyphs for the PDF cover sheet. Without a font,
# ReportLab prints those labels as black boxes, so app/forms/fonts.py drops
# them and prints English only. Lohit is about 230 kB and sits at the paths
# that module already looks in.
#
# ffmpeg turns a WhatsApp voice note (OGG/Opus) into the WAV that speech-to-text
# reads. It is large, and only the WhatsApp bot needs it, so it is off unless
# asked for:  docker compose build --build-arg WITH_FFMPEG=1 backend
# Without it the bot still works: it asks the customer to type the answer.
ARG WITH_FFMPEG=0
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-lohit-gujr fonts-lohit-deva \
       tesseract-ocr tesseract-ocr-hin tesseract-ocr-guj tesseract-ocr-mar \
    && if [ "$WITH_FFMPEG" = "1" ]; then apt-get install -y --no-install-recommends ffmpeg; fi \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first, so a code change does not reinstall them.
COPY requirements.txt .
RUN pip install -r requirements.txt

# The local voice (app/providers/tts/local.py): a speech engine that runs on this
# machine with no key. Off unless asked for, like ffmpeg above:
#   WITH_LOCAL_VOICE=1 in .env, or  docker compose build --build-arg WITH_LOCAL_VOICE=1 backend
# The voices themselves are fetched once with scripts/get_voices.py.
ARG WITH_LOCAL_VOICE=0
RUN if [ "$WITH_LOCAL_VOICE" = "1" ]; then pip install sherpa-onnx==2.0.3; fi

COPY app ./app
COPY scripts ./scripts

# Run as a normal user. /srv/data is for the SQLite file and other runtime output.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /srv/data /srv/voices \
    && chown -R app:app /srv/data /srv/voices
USER app

EXPOSE 8000

# exec form: uvicorn is PID 1 and gets SIGTERM for a clean shutdown.
# One worker, on purpose (no --workers). The per-session locks, the upload store
# and the rate limits live in this process's memory; a second worker would not
# see them, and two workers could overwrite each other's turn on one session.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "10"]
