# Same commands as .github/workflows/ci.yml

# Ruff lint, format check and import contracts
lint:
    uv run ruff check .
    uv run ruff format --check .
    uv run lint-imports

# Type checking
typecheck:
    uv run ty check

# Tests. The API mounts the bundle at /app/, so the build runs first. Smoke checks need a
# running stack (see tests/smoke), so they are not part of this run.
test: web-build
    uv run pytest --ignore=tests/smoke

# Regression gate (12.3): checks metrics against evaluation/thresholds.json. UNSET limits
# pass and print UNSET until R3 sets them, so this gates nothing for those metrics yet.
regression-gate:
    uv run python -m substantiate.evaluation.thresholds check tests/fixtures/evaluation/baseline_metrics.json

# Start local Postgres only (see compose.yaml). MLflow is optional: `docker compose --profile mlflow up -d`
up:
    docker compose up -d postgres

# Stop local services
down:
    docker compose down

# Apply database migrations (DATABASE_URL from .env)
migrate:
    uv run alembic upgrade head

# Run the API locally (needs DATABASE_URL and API_KEYS in .env; see the README)
api: web-build
    uv run uvicorn substantiate.api.composition:production_app --factory --port 8000

# Run one queue worker (ADR 0024). Needs RUN_MODE=queue in .env. Start more copies to scale.
worker:
    uv run python -m substantiate.worker

# Read-only replay of recorded investigations (ADR 0019): no database, no model calls.
# Reads recordings from REPLAY_DIR (default ./replay). Chat frontend at /app/.
replay: web-build
    uv run uvicorn substantiate.api.composition:replay_app --factory --port 8001

# Regenerate docs/openapi.json after changing the API. CI fails while it is stale.
openapi: web-build
    uv run python -m substantiate.api.openapi

# Download benchmark data into data/raw (git-ignored). Gated sets need HF_TOKEN.
data *names="all":
    uv run python -m substantiate.evaluation.download {{names}}

# Audit and licence policy for the packages the CPU image ships (as in CI)
supply-chain:
    #!/usr/bin/env bash
    set -euo pipefail
    dir=.cache/supply-chain
    mkdir -p "$dir"
    uv export --locked --no-emit-project --no-hashes --no-default-groups \
        --group app --group ml --format requirements-txt \
        | grep -vE '^(nvidia-|triton|cuda-)' > "$dir/requirements.txt"
    uvx pip-audit==2.10.1 --strict -r "$dir/requirements.txt" \
        --ignore-vuln PYSEC-2026-4403 --ignore-vuln PYSEC-2026-4404 \
        --ignore-vuln PYSEC-2026-4405 --ignore-vuln PYSEC-2026-4406 \
        --ignore-vuln CVE-2026-137940 --ignore-vuln CVE-2026-145808
    uv venv --quiet --allow-existing "$dir/venv"
    uv pip install --quiet --python "$dir/venv/bin/python" \
        --index-url https://download.pytorch.org/whl/cpu \
        "$(grep -E '^torch==' "$dir/requirements.txt" | cut -d';' -f1)" \
        "$(grep -E '^torchvision==' "$dir/requirements.txt" | cut -d';' -f1)"
    uv pip install --quiet --python "$dir/venv/bin/python" \
        --no-deps -r "$dir/requirements.txt" pip-licenses==6.0.2
    "$dir/venv/bin/pip-licenses" --from=mixed --format=json > "$dir/licences.json"
    uv run --no-project python scripts/check_licences.py "$dir/licences.json"

# Frontend (Node 22, see frontend/.nvmrc): build the bundle into src/substantiate/web
# (git-ignored). `npm ci` installs the locked versions.
web-build:
    cd frontend && npm ci --no-audit --no-fund && npm run build

# Vite dev server at http://localhost:5173/app/, proxying /v1 to the API on port 8000
web-dev:
    cd frontend && npm ci --no-audit --no-fund && npm run dev

# Capture the README screenshots into docs/ from the running replay server (start `just replay` first)
screenshots:
    cd frontend && node scripts/screenshots.mjs

# Frontend lint, types and unit tests (the same as CI)
web-check:
    cd frontend && npm ci --no-audit --no-fund && npm run lint && npm run typecheck && npm test
