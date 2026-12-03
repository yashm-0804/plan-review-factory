# Plan Review Factory: a standard container that builds the project with uv and replays a run offline (DEP-1).
#
#   docker build -t plan-review-factory .
#   docker run --rm --network none plan-review-factory    # replays the committed final evaluation (samples/) offline
#
# Builds for linux/arm64 and linux/amd64 (nothing here is architecture-specific). No key, .env file or run output is ever
# copied into the image (see .dockerignore); replay needs no network and no key.
FROM python:3.14-slim-bookworm

# uv, pinned to the version the lock file was made with. The binary is copied from the official uv image.
COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /bin/uv

# libgomp1: the OpenMP library the onnxruntime wheel (RapidOCR's engine) loads on Linux.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

# Dependencies first (cached unless pyproject.toml or uv.lock change), exactly as locked.
COPY pyproject.toml uv.lock README.md .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the project itself (.dockerignore keeps .env, out/, cache/ and local clutter out).
COPY . .
RUN uv sync --frozen --no-dev

# Run as an ordinary user; out/ is where runs are written (mount a folder here to keep them).
RUN useradd --create-home --uid 1000 prf && mkdir -p /app/out && chown -R prf /app/out /app/samples
USER prf

# Default: rebuild every score and the report of the committed final evaluation from its saved replies, offline, with no key.
# It ends with "DONE" and a verify line. Run other stages with the usual prf arguments, e.g. `docker run ... plan-review-factory --help`.
ENTRYPOINT ["prf"]
CMD ["final", "--out", "samples", "--mode", "replay", "--cache-dir", "samples/cache"]
