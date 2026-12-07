FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY nano/ nano/
COPY config/ config/
RUN uv sync --frozen --no-dev

CMD ["uv", "run", "--no-sync", "python", "-m", "nano.main", "start"]
