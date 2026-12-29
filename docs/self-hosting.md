# Self-hosting

This guide runs Substantiate on one machine with Docker Compose: Postgres, the API with the chat frontend, and Caddy as the only public entry point. Every model and search call is billed to your own provider accounts.

## What you need

- Docker with Compose, and about 5 GB of disk for the images plus about 1.2 GB for the embedding model, which downloads on the first start.
- Your own API keys for the providers you use. Set a monthly spend limit on each paid account.
- For public HTTPS only: a domain name whose DNS record points at the machine, and ports 80 and 443 open to the internet. Local use needs neither.

## 1. Create `.env`

Create `.env` in the repository root. It is git-ignored. Do not commit it.

```bash
POSTGRES_USER=substantiate
POSTGRES_PASSWORD=<a long random password>
POSTGRES_DB=substantiate

# One or more comma-separated keys, each at least 32 characters.
API_KEYS=<generated key>

# Optional. Leave unset for localhost.
DEMO_DOMAIN=substantiate.example.org

# Optional provider keys: add only the ones you use. Users can also enter their own keys
# in the chat frontend. Do not leave a key variable empty.
ANTHROPIC_API_KEY=<key>
OPENAI_API_KEY=<key>
GEMINI_API_KEY=<key>
TAVILY_API_KEY=<key>
GITHUB_TOKEN=<token>
```

Generate a key with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Keys sent in a request are used for that run only and never stored (README, security section).

## 2. Start the stack

```bash
docker compose -f compose.prod.yaml up -d --build
```

Pass `-f compose.prod.yaml` every time. Without it, Compose also loads `compose.yaml`, which is the development file and publishes Postgres and MLflow on `127.0.0.1`.

Check that the services are running:

```bash
docker compose -f compose.prod.yaml ps
```

## 3. Open the app

- Localhost: open `https://localhost/app/`. Caddy's internal certificate is not trusted by browsers, so the first visit shows a warning. Plain `http://localhost/` redirects to HTTPS.
- Domain: open `https://<DEMO_DOMAIN>/app/`. Caddy obtains and renews a public certificate for the domain automatically. This needs DNS and ports 80 and 443 in place.

The health check is `GET /v1/health`. It returns `{"status":"ok"}` without a key.

## 4. Access control

- Every data route needs the `X-API-Key` header. A missing or wrong key returns `401`.
- Ten failed key checks per client address per minute are blocked. A correct key is not counted.
- Each key may make 60 requests per minute. Above that the API returns `429` with `Retry-After`.
- `/docs`, `/redoc` and `/openapi.json` return `404` in this stack (`API_DOCS` is off).
- Only Caddy publishes ports (80 and 443). The API and Postgres are reachable only inside the Compose network.

## 5. Spending limits

Each question has a per-investigation cap, and the service has a per-day cap. Defaults are set in `src/substantiate/settings.py`:

| Setting | Default | Meaning |
|---|---|---|
| `INVESTIGATION_COST_CAP_USD` | 0.50 | Stops one run at this spend |
| `DAILY_COST_CAP_USD` | 5.00 | Refuses new runs with `429` once the UTC day's spend reaches this |
| `RATE_LIMIT_PER_MINUTE` | 60 | Requests per key per minute |

Change them in `.env`, then recreate the app container:

```bash
docker compose -f compose.prod.yaml up -d app
```

### Kill switch

To refuse every new question at once, set this in `.env` and recreate the app container as above:

```bash
KILL_SWITCH=true
```

Asking then returns `503` and no run starts. Set it back to `false` and recreate the container to resume.

The caps protect the service, not your provider account. Your provider's monthly limit is the last guard against an unexpected bill.

## 6. Stop the stack

Stop the containers and keep the data:

```bash
docker compose -f compose.prod.yaml down
```

**Irreversible:** this removes the Postgres data, stored sessions and page images as well:

```bash
docker compose -f compose.prod.yaml down -v
```

Run it only when you intend to delete the data.

## 7. Update

```bash
git pull
docker compose -f compose.prod.yaml up -d --build
```

Migrations run when the API starts.
