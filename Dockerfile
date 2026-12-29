# ── Stage 1: Build frontend (Vite + React) ────────────────────────────────────
FROM node:22-alpine AS frontend-build

WORKDIR /frontend

# Install deps first (layer cache — only re-runs when package files change)
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Copy source and build.
# Override outDir to ./dist so output stays inside /frontend and can be
# cleanly COPY-ed into the next stage (vite.config.js defaults to
# ../app/static/dist which is only correct for local dev).
COPY frontend/ ./
RUN npm run build -- --outDir ./dist --emptyOutDir

# ── Stage 2: Python runtime ───────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app
# Exact versions and checksums. Edit requirements.txt, then run `make lock`.
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini .

# Copy Vite build output to /app/frontend_dist — deliberately OUTSIDE
# the ./app bind mount so docker-compose hot-reload doesn't clobber it.
# main.py checks this path first, then falls back to app/static/dist/
# for local npm-dev-server workflows.
COPY --from=frontend-build /frontend/dist/ ./frontend_dist/

# Run as a non-root user, so a compromised dependency cannot escalate privileges.
# APP_UID must own app/workflows on the host, or scripts cannot be saved.
ARG APP_UID=1001
RUN groupadd --gid 1001 hiverunr \
 && useradd --uid "$APP_UID" --gid hiverunr --shell /bin/bash --create-home hiverunr

# Hand ownership of the working directory to the app user
RUN chown -R hiverunr:hiverunr /app

USER hiverunr

CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
