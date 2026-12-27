FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 VC_DATA=/data VC_MODELS=/models
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils tesseract-ocr tesseract-ocr-chi-sim curl libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock && useradd --create-home studio && mkdir -p /data /models && chown studio:studio /data /models
COPY voicecheck ./voicecheck
COPY examples ./examples
COPY bench ./bench
COPY web ./web
COPY tools ./tools
USER studio
EXPOSE 8765
HEALTHCHECK CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1
CMD ["python","-m","uvicorn","voicecheck.app:app","--host","0.0.0.0","--port","8765"]
