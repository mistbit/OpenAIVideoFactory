# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:latest AS uv_bin
FROM node:22-bookworm-slim AS node_runtime

FROM node:22-bookworm-slim AS web_builder
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm

COPY --from=uv_bin /uv /uvx /usr/local/bin/
COPY --from=node_runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node_runtime /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    chromium \
    fonts-noto-cjk \
    fonts-dejavu-core \
    fonts-liberation \
    curl \
    ca-certificates \
    git \
    tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    UV_LINK_MODE=copy \
    STUDIO_TTS_PROVIDER=edge \
    STUDIO_VIDEO_ENCODER=libx264 \
    STUDIO_UI_HOST=0.0.0.0 \
    STUDIO_UI_PORT=8740 \
    STUDIO_ALLOWED_HOSTS=* \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    PATH="/app/.venv/bin:/app/.tools/playwright-cli/node_modules/.bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-cache --extra edge-tts

RUN mkdir -p /app/.tools/playwright-cli \
    && npm_config_cache=/tmp/npm-cache npm install --no-save --prefix /app/.tools/playwright-cli @playwright/cli \
    && rm -rf /tmp/npm-cache

COPY . .
COPY --from=web_builder /src/editor_ui/dist /app/editor_ui/dist

RUN chmod +x /app/studio /app/studio-ui.sh /app/studio-schedule.sh /app/install.sh \
    && mkdir -p /app/output /app/.cache \
    && ( [ -f /app/.env ] || cp /app/.env.example /app/.env ) \
    && sed -i 's/^STUDIO_TTS_PROVIDER=.*/STUDIO_TTS_PROVIDER=edge/; s/^STUDIO_VIDEO_ENCODER=.*/STUDIO_VIDEO_ENCODER=libx264/' /app/.env \
    && chmod 600 /app/.env \
    && groupadd --gid 1000 studio \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/bash studio \
    && chown -R studio:studio /app

USER studio

EXPOSE 8740

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8740/api/library >/dev/null || exit 1

ENTRYPOINT ["tini", "--"]
CMD ["./studio", "ui", "--host", "0.0.0.0", "--port", "8740"]
