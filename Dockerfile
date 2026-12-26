# NAVI in one container: the interface on port 3100, the API inside it. No key needed (local brain).
FROM node:22-bookworm-slim AS interface
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PROVIDER_MODE=local WATCH_INBOX=true
COPY --from=interface /usr/local/bin/node /usr/local/bin/node
COPY backend/requirements.lock backend/requirements-models.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.lock -r backend/requirements-models.txt
COPY backend/app ./backend/app
COPY --from=interface /app/frontend ./frontend
COPY scripts/container.sh ./scripts/container.sh
RUN useradd --system --uid 1000 navi && mkdir -p backend/data && chown -R navi backend/data frontend/.next
USER navi
VOLUME /app/backend/data
EXPOSE 3100
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3100/api/v1/status', timeout=4)"
CMD ["bash", "scripts/container.sh"]
