# syntax=docker/dockerfile:1
FROM node:24-alpine AS build
RUN --mount=type=bind,target=/src --mount=type=cache,target=/root/.npm \
    --mount=type=secret,id=build_ca \
    if [ -r /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    mkdir /build && cp -a /src/. /build/ && cd /build \
    && npm ci --prefer-offline --no-audit --no-fund --fetch-timeout=25000 \
    && npm run build && mv dist /dist && cd / && rm -rf /build

FROM nginx:stable-alpine
RUN --mount=type=bind,source=nginx.conf,target=/tmp/site.conf \
    --mount=from=build,source=/dist,target=/web \
    --mount=type=secret,id=build_ca \
    set -eux; \
    if [ -r /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    apk add --no-cache --virtual .novnc-tools binutils curl xz; \
    cd /tmp; \
    curl -fsSL --retry 2 https://deb.debian.org/debian/pool/main/n/novnc/novnc_1.3.0-1_all.deb -o novnc.deb; \
    echo '5ff8b8c93c1c6cc911e01bfa77d12d4098e1904f738a996040c8095e02492ebb  novnc.deb' | sha256sum -c -; \
    ar x novnc.deb data.tar.xz; \
    xz -dc data.tar.xz | tar -xf - -C / ./usr/share/novnc; \
    rm novnc.deb data.tar.xz; \
    apk del .novnc-tools; \
    cp /tmp/site.conf /etc/nginx/conf.d/default.conf; \
    cp -a /web/. /usr/share/nginx/html/
EXPOSE 80
