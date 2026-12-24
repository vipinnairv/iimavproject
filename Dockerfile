FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-calc && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY core core
COPY api api
COPY web/dist web/dist
ENV BVA_HOST=0.0.0.0 BVA_NO_BROWSER=1 PATH="/app/.venv/bin:$PATH"
CMD ["python", "-m", "api"]
