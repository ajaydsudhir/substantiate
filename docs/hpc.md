# HPC worker run recipe

Status (2026-12-31): the recipe is written. A single-node start and stop dry run passed locally. It has not run on a cluster or in a container runtime yet.

Scope: this recipe runs `substantiate.worker` on batch nodes. It needs no code change. Settings come from the environment.

## What runs where

- **API node:** `RUN_MODE=queue`. It enqueues investigations and runs none of them.
- **Worker processes:** `python -m substantiate.worker`, with `RUN_MODE=queue`. Each process runs one job at a time. To scale, start more processes.
- **Postgres:** the only shared service. It holds the queue, rate limits, daily cap, checkpoints and the call cache. There is no broker.

## Requirements

1. **Postgres** is reachable from the compute nodes, and migrations are applied (`alembic upgrade head`). Allow only the cluster network. Do not expose the port.
2. **`SUBSTANTIATE_DATA_KEY`** matches the API's value, if it is set. Encrypted blobs need the same key.
3. **Provider keys** are in the worker environment. Queued runs use server keys only (ADR 0024, option A). Put them in a `0600` env file outside the repo. Do not put them in the batch script.
4. **Embedding models:** compute nodes may have no internet. Download the models to a shared Hugging Face cache first, then set `HF_HOME` to that path.
5. **`PAGE_STORE_DIR`** (default `data/pages`) is written by each worker. Use node-local scratch if the cluster has it. A shared path also works.
6. **Uploads** are not read by the run path, so workers do not need `UPLOAD_DIR`.

## Worker environment

| Variable | Worker value | Note |
| --- | --- | --- |
| `RUN_MODE` | `queue` | Required. The worker refuses to start otherwise. |
| `DATABASE_URL` | `postgresql://...` | Same database as the API. |
| `WORKER_LEASE_SECONDS` | `120` | Default. A killed job is reclaimed after this. |
| `WORKER_HEARTBEAT_SECONDS` | `30` | Must stay below the lease. |
| `WORKER_POLL_SECONDS` | `2.0` | Idle poll interval. |
| `WORKER_MAX_ATTEMPTS` | `3` | Transient failures before dead-letter. |
| `WORKER_RETRY_BASE_SECONDS` | `30` | Back-off doubles per attempt. |
| `EMBEDDING_DEVICE` | `cpu` or `cuda` | Set `cuda` on GPU nodes. |
| `HF_HOME` | shared path | Pre-downloaded models. |

Provider keys use the names in `.env.example`. Do not write their values in this document or in scripts.

## Batch script (Slurm template)

This template is not tested on a cluster. Check the directives against your site's policy.

```bash
#!/bin/bash
#SBATCH --job-name=substantiate-worker
#SBATCH --array=1-4              # four worker processes
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=12:00:00
#SBATCH --signal=B:TERM@300      # SIGTERM 300 s before the walltime
set -euo pipefail
set -a; . "$HOME/substantiate/worker.env"; set +a   # 0600 file, not in git
export RUN_MODE=queue HF_HOME=/shared/hf-cache EMBEDDING_DEVICE=cpu
cd "$HOME/substantiate"
# exec: the shell is replaced, so the scheduler's SIGTERM reaches Python directly.
# In our test `uv run` did not forward SIGTERM, so run the venv interpreter.
exec .venv/bin/python -m substantiate.worker
```

Apptainer or Singularity: build the image from the `Dockerfile`, then run `python -m substantiate.worker` with the same environment file. This path is not tested.

## Scheduler behaviour

- **SIGTERM:** the worker finishes its current job, then exits. A job can take minutes. Set the signal lead time to cover a typical job, or accept a reclaim.
- **SIGKILL before the job ends:** the lease expires after `WORKER_LEASE_SECONDS`. Another worker reclaims the job and resumes at the last finished node (7.4). Paid calls already cached are not paid again. The failed attempt counts toward `WORKER_MAX_ATTEMPTS` (7.6).
- **Measured:** 50 kills of real worker processes with a 2 s lease (7.7). The 120 s recovery bound is not measured on a cluster.

## Verify before you scale

1. **Local start and stop** (no jobs, no spend):

   ```bash
   env DATABASE_URL="$SUBSTANTIATE_TEST_DATABASE_URL" RUN_MODE=queue .venv/bin/python -m substantiate.worker &
   sleep 6; kill -TERM $!; wait $!; echo "exit=$?"
   ```

   Expected: `worker started`, then `worker stopped`, then `exit=0`. Passed on 2026-12-31.

2. **One real investigation on the cluster.** It makes paid calls, so set a low cost cap and get approval first. Check that its job row reaches `done`, and that its investigation reports `answered`.
3. **Scale to N workers.** Check that the rate-limit buckets and the daily cap hold across processes (7.3).

## Known limits

- Not run on a real cluster or container runtime.
- The database connection uses no TLS in this recipe. Add TLS or a private network before you run it across hosts.
- Logs are structured JSON on stdout. Use the scheduler's output files, or ship them to your log store.
