# Backend image (ARCHITECTURE §2.1, §17). The `dev` target is used by compose.dev.yml;
# a production target is added with the deployment phase.
FROM python:3.12-slim AS base
RUN pip install --no-cache-dir "uv==0.11.*"
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./

FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY . .
EXPOSE 8000
