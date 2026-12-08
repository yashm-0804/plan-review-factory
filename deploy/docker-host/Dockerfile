# Any Docker host (note: Hugging Face now charges for Docker Spaces; deploy/huggingface/ uses a free Gradio Space). Live demo, hosted mode: replay only, no API keys, one session per visitor.
# It builds the public GitHub repository at a fixed commit (COMMIT), so the Space runs exactly the published code.
# To deploy: build this file on the host (docker build -t prf-demo . && docker run -p 7860:7860 prf-demo); set COMMIT to the commit to run.
FROM python:3.14-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /bin/uv
# git fetches the repository; libgomp1 is the OpenMP library the onnxruntime wheel loads on Linux.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ARG REPO=https://github.com/yashm-0804/plan-review-factory.git
ARG COMMIT=main
RUN git init -q /app && git -C /app remote add origin "$REPO" \
    && git -C /app fetch -q --depth 1 origin "$COMMIT" && git -C /app checkout -q FETCH_HEAD \
    && rm -rf /app/.git

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib \
    PRF_DEMO_HOSTED=1 PORT=7860
RUN uv sync --frozen --no-dev

# Spaces run the container as user 1000; out/ is where the demo writes the plans it generates.
RUN useradd --create-home --uid 1000 user && mkdir -p /app/out && chown -R user /app/out
USER user
EXPOSE 7860
CMD ["prf", "demo", "--hosted"]
