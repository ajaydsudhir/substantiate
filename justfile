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

# Start local Postgres (compose.yaml arrives in commit 15)
up:
    docker compose up -d

# Stop local services
down:
    docker compose down
