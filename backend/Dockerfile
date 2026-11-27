# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DISPLAY=:99 PRIVATE_DISPLAY=:100 CHROMIUM_EXECUTABLE=/usr/bin/chromium
RUN --mount=type=bind,target=/src \
    --mount=type=secret,id=build_ca \
    if [ -r /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    mkdir /app && cp -a /src/app /src/requirements.txt /src/start.sh /app/ \
    && printf '%s\n' 'path-exclude=/usr/share/man/*' \
    'path-exclude=/usr/share/doc/*' > /etc/dpkg/dpkg.cfg.d/01-civic-image \
    && apt-get update && apt-get install -y --no-install-recommends \
    chromium fonts-liberation fonts-noto-core xvfb x11vnc websockify x11-utils \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r /app/requirements.txt \
    && useradd --create-home --uid 10001 civic
WORKDIR /app
USER civic
EXPOSE 8000
CMD ["sh", "start.sh"]
