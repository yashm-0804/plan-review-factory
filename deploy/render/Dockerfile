# Render (free web service): the Plan Review Factory live demo in hosted mode (replay only, no API keys,
# one session per visitor). Same build as the repository's Dockerfile; only the start command differs.
# Render builds this from the public GitHub repository (Docker context: the repository root) and sets $PORT.
FROM python:3.14-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /bin/uv
# libgomp1: the OpenMP library the onnxruntime wheel (RapidOCR's engine) loads on Linux.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib PRF_DEMO_HOSTED=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev

RUN useradd --create-home --uid 1000 prf && mkdir -p /app/out && chown -R prf /app/out
USER prf
CMD ["prf", "demo", "--hosted"]
