FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:stable-bookworm
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
RUN cd /tmp && apt-get update && apt-get download novnc \
    && dpkg-deb -x novnc_*.deb / \
    && rm -rf novnc_*.deb /var/lib/apt/lists/*
EXPOSE 80
