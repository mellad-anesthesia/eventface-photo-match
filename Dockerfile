FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8080 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    MALLOC_TRIM_THRESHOLD_=131072

RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

COPY . .
# ملفات الموديل مرفقة مع المشروع؛ هذا السطر ينزّلها فقط إن كانت غائبة
RUN python fetch_models.py
RUN mkdir -p /data

EXPOSE 8080
# عامل واحد + خيوط: الموديل يُحمّل مرة واحدة، والفهرسة تعمل في خيط داخل العملية
CMD ["sh", "-c", "gunicorn -w 1 -k gthread --threads 8 -t 300 -b 0.0.0.0:${PORT} app:app"]
