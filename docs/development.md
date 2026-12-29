# Development setup

This page gets a fresh clone to a passing test run.

## Prerequisites

Install these tools first:

- **git**: to clone the repository.
- **uv**: manages Python and the project's dependencies. The project uses Python 3.14, which `uv` installs for you if needed.
- **just**: runs the project's commands (see `justfile`).
- **Docker with Compose**: runs the local Postgres database. Check it with `docker run hello-world`.

## Clone and install

```bash
git clone <repository-url>
cd substantiate
uv sync
```

`uv sync` creates `.venv/` and installs every dependency group the project uses by default (`app` and `dev`).

The `ml` group (Docling, sentence-transformers, PyTorch) is not installed by default. Tests that need it skip with `needs the ml dependency group`. Install it with `uv sync --group ml` when you work on ingestion or the embedding and reranking models. The download is large.

## Run the tests

```bash
just test
```

A passing run ends with `passed` and no failures. The `live` tests need real API keys, so they are skipped by default.

## Run the database tests

Some tests write to a real database. They are skipped unless `SUBSTANTIATE_TEST_DATABASE_URL` is set, so `just test` passes without a database (the skipped count is shown at the end of the run).

1. Create a separate database in the local Postgres container. Use the `POSTGRES_USER` from your `.env`:

   ```bash
   docker compose exec postgres psql -U <POSTGRES_USER> -d postgres -c "CREATE DATABASE substantiate_test;"
   ```

   The init script in `docker/01-init.sql` runs only when the volume is first created, so it does not apply to this database. The tests create the schemas and the `vector` extension themselves.

2. Point the tests at it. The name must contain `test`:

   ```bash
   export SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@127.0.0.1:5432/substantiate_test
   ```

3. Run the tests:

   ```bash
   just test
   ```

**Warning:** the database fixture drops and recreates the `persistent` and `session` schemas and the `alembic_version` table in the database it is given. It refuses any name without `test`, but never point `SUBSTANTIATE_TEST_DATABASE_URL` at your development database.

CI runs the same tests against a throwaway Postgres service with the database `substantiate_test`.

## Configure the environment

Copy the example file and fill in the values:

```bash
cp .env.example .env
```

`.env.example` lists the variable names only:

- `DATABASE_URL`: the connection string the application uses.
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`: the credentials for the local database.
- `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`: keys for the hosted model providers in use. Leave them empty for setup, tests and CI. Add them only when you run a spike that calls a paid model.
- `API_KEYS`: the keys that callers of the HTTP API must send in `X-API-Key`, comma-separated. Each key is at least 32 characters. `just api` refuses to start without it, locally too. Set one key in `.env` for local runs. Generate a key with:

  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```

  Put the output in `.env` only. Do not paste it into code, issues or logs.

Keep `.env` on your machine. It is git-ignored, and you must never commit it. Before you add a provider key, set a monthly spend limit or prepaid balance on that account.

Spike scripts need no extra step for keys: LiteLLM loads `.env` when it is imported. Spike scripts that call paid models make real charges when keys are set, so run them only when the work needs them.

## Start the local database

```bash
just up      # starts Postgres with pgvector
just down    # stops it; data is kept in a volume
```

`just up` runs `docker compose up -d`. The first start creates the `persistent` and `session` schemas, the `vector` extension and the `mlflow` database, from `docker/01-init.sql`.

## Install the git hooks

```bash
uv run pre-commit install
```

This runs the file checks, ruff, ty and secret detection before each commit. A commit that contains a secret is blocked. Git does not install hooks on clone, so run this once per clone.

## Checks before a commit

```bash
just lint       # ruff lint, ruff format check, import contracts
just typecheck  # ty
just test       # pytest
```

The CI workflow runs the same checks on every push and pull request.
