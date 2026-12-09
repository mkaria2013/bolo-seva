# Backend image: FastAPI on port 8000, behind nginx. Not exposed to the host.
# The same Python that CI tests with. The voice packages in requirements-voice.txt
# (numpy 2.5) need 3.12 or newer: on 3.11 a build that asked for a voice failed.
FROM python:3.13-slim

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

COPY app ./app
COPY scripts ./scripts
COPY requirements-voice.txt .

# A voice of our own, with no key and no account. Two ways to have one, both off
# by default, both naming their languages as a space-separated list:
#
#   PREBAKE_VOICE    speaks the agent's FIXED lines here, at build time, and
#                    ships the wavs. Adds about 35 MB per language and nothing
#                    to the running image. Only the lines that hold nobody's
#                    details can be baked, so a read-back is not among them.
#   WITH_LOCAL_VOICE keeps the model in the image and speaks ANY sentence in
#                    the process, about 0.1-0.6 s each. Adds about 90 MB of
#                    packages, once, and 96 MB per language.
#
#   docker compose build --build-arg PREBAKE_VOICE="gu-IN" \
#                        --build-arg WITH_LOCAL_VOICE="gu-IN" backend
#
# Either one is worth having; together the baked lines answer instantly and the
# model covers everything else. With neither, the voice is the browser's own.
# /srv/voice_cache and /srv/voice_model are where the two providers look, so
# nothing has to be configured once this is built.
ARG PREBAKE_VOICE=
ARG WITH_LOCAL_VOICE=
RUN if [ -n "$PREBAKE_VOICE" ] || [ -n "$WITH_LOCAL_VOICE" ]; then \
      pip install -r requirements-voice.txt \
      && if [ -n "$PREBAKE_VOICE" ]; then \
           python -I scripts/prebake_voice.py \
             $(for l in $PREBAKE_VOICE; do printf -- '--language %s ' "$l"; done) ; fi \
      && if [ -n "$WITH_LOCAL_VOICE" ]; then \
           python -I scripts/prebake_voice.py --fetch-model --no-bake \
             $(for l in $WITH_LOCAL_VOICE; do printf -- '--language %s ' "$l"; done) ; fi \
      && if [ -z "$WITH_LOCAL_VOICE" ]; then pip uninstall -y onnxruntime numpy; fi \
      && pip uninstall -y huggingface-hub \
      && rm -rf /root/.cache/huggingface ; fi

# Run as a normal user. /srv/data is for the SQLite file and other runtime output.
# The voice was written here by root, and the server reads it as app, so make
# sure it can: the download sets its own permissions on what it unpacks.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /srv/data /srv/data/voice \
    && chown -R app:app /srv/data \
    && for d in /srv/voice_cache /srv/voice_model; do \
         if [ -d "$d" ]; then chmod -R a+rX "$d"; fi; done
USER app

EXPOSE 8000

# exec form: uvicorn is PID 1 and gets SIGTERM for a clean shutdown.
# One worker, on purpose (no --workers). The per-session locks, the upload store
# and the rate limits live in this process's memory; a second worker would not
# see them, and two workers could overwrite each other's turn on one session.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "10"]
