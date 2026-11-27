FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DISPLAY=:99 CHROMIUM_EXECUTABLE=/usr/bin/chromium
WORKDIR /app
COPY requirements.txt start.sh ./
COPY app ./app
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium fonts-liberation fonts-noto-core xvfb x11vnc websockify x11-utils \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 civic
USER civic
EXPOSE 8000
CMD ["sh", "start.sh"]
