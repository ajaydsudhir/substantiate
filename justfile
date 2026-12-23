# Same commands as .github/workflows/ci.yml

# Ruff lint, format check and import contracts
lint:
    uv run ruff check .
    uv run ruff format --check .
    uv run lint-imports

# Type checking
typecheck:
    uv run ty check

# Tests
test:
    uv run pytest

# Start local Postgres (see compose.yaml)
up:
    docker compose up -d

# Stop local services
down:
    docker compose down

# Apply database migrations (DATABASE_URL from .env)
migrate:
    uv run alembic upgrade head

# Run the API locally (needs DATABASE_URL in .env; see docs/development.md)
api:
    uv run uvicorn substantiate.api.composition:production_app --factory --port 8000

# Run the Gradio UI on port 7860; it calls the API at SUBSTANTIATE_API_URL
ui:
    uv run python -m substantiate.ui.app

# Regenerate docs/openapi.json after changing the API. CI fails while it is stale.
openapi:
    uv run python -m substantiate.api.openapi

# Download benchmark data into data/raw (git-ignored). Gated sets need HF_TOKEN.
data *names="all":
    uv run python -m substantiate.evaluation.download {{names}}
