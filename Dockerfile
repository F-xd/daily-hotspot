FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --create-home app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app aiagent_hotspot ./aiagent_hotspot
RUN mkdir -p /app/data/reports && chown -R app:app /app/data

USER app

CMD ["python", "-m", "aiagent_hotspot", "schedule"]
