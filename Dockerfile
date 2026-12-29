# Frontend bundle. The build writes to /app/src/substantiate/web (see frontend/vite.config.ts).
FROM node:22-trixie-slim AS web
WORKDIR /app
COPY frontend ./frontend
RUN cd frontend && npm ci --no-audit --no-fund && npm run build

# Application image for the API and UI. Default: CPU-only PyTorch for demo hosts.
# Build: docker build -t substantiate:local . ; GPU: --build-arg TORCH_BACKEND=cuda
# Size target: CPU image under 5 GB (measured 4.63 GB on 2026-12-23). CUDA image: 12.4 GB.

FROM python:3.14-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
# cpu: CPU-only torch (demo hosts). cuda: the locked PyPI torch with CUDA libraries.
ARG TORCH_BACKEND=cpu
WORKDIR /app

# Dependencies first, so source edits do not reinstall them. The lock is exported for
# the app and ml groups. For cpu, the CUDA wheels (nvidia-*, triton) are dropped and
# torch and torchvision come from the CPU index at the locked versions; torchvision
# must come from the same index as torch, or its operators do not load.
COPY pyproject.toml uv.lock ./
RUN set -eux; \
    uv venv /opt/venv; \
    uv export --frozen --no-default-groups --group app --group ml --no-hashes --no-emit-project -o /tmp/req.txt; \
    if [ "$TORCH_BACKEND" = "cpu" ]; then \
        grep -vE '^(nvidia-|triton)' /tmp/req.txt > /tmp/req-install.txt; \
        PINNED=$(grep -E '^(torch|torchvision)==' /tmp/req-install.txt | cut -d';' -f1 | tr -d ' ' | tr '\n' ' '); \
        VIRTUAL_ENV=/opt/venv uv pip install --index-url https://download.pytorch.org/whl/cpu $PINNED; \
    else \
        cp /tmp/req.txt /tmp/req-install.txt; \
    fi; \
    VIRTUAL_ENV=/opt/venv uv pip install -r /tmp/req-install.txt

COPY README.md LICENSE ./
COPY src ./src
COPY --from=web /app/src/substantiate/web ./src/substantiate/web
RUN VIRTUAL_ENV=/opt/venv uv pip install --no-deps .


FROM python:3.14-slim-trixie AS runtime
RUN useradd --create-home --uid 10001 app \
 && mkdir -p /app/data /home/app/.cache/huggingface \
 && chown app:app /app/data /home/app/.cache/huggingface
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn substantiate.api.composition:production_app --factory --host 0.0.0.0 --port 8000"]
