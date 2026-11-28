# syntax=docker/dockerfile:1

# 1. The web app: a directory of static files.
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
# The web app's types are generated from the API contract, one level up.
COPY contracts /src/contracts
COPY frontend ./
RUN npm run build

# 2. The Python environment, from the lockfile: no development tools, and the
#    PostgreSQL driver included so one image serves either database.
FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/groundscribe
WORKDIR /src
# Dependencies first: this layer is rebuilt only when the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project
COPY backend/src backend/src
COPY backend/alembic backend/alembic
COPY prompts prompts
# Installed as a package, not as a link to /src, so the environment is complete
# on its own and is all the final image needs.
RUN uv sync --frozen --no-dev --extra postgres --no-editable
# The web build goes where the application looks for a packaged one.
COPY --from=web /src/frontend/dist /tmp/web
RUN cp -r /tmp/web "$(/opt/groundscribe/bin/python -c \
    'import groundscribe.paths as p; print(p.package_root())')/web"

# 3. What runs.
FROM python:3.12-slim
RUN useradd --uid 10001 --user-group --create-home groundscribe \
    && install --directory --owner groundscribe --group groundscribe --mode 0700 /data
COPY --from=python /opt/groundscribe /opt/groundscribe
ENV PATH="/opt/groundscribe/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    GROUNDSCRIBE_DATA_DIR=/data
USER groundscribe
WORKDIR /home/groundscribe
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
ENTRYPOINT ["groundscribe"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
