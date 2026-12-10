# Spikes

Spikes are short experiments that answer one technical question each. Each one ends with a recorded result, including negative results. Decisions drawn from them go in `docs/adr/`.

Spike code is type-checked and linted like the rest of the repository. Its heavy packages live in the `ml` dependency group, which CI does not install. Run spike scripts with `--group ml`:

```bash
uv run --group ml python spikes/<script>.py
```

## 21. PyTorch with CUDA on the RTX 4050

Script: `cuda_check.py`

Command:

```bash
uv run --group ml python spikes/cuda_check.py
```

Output (2026-12-08):

```text
torch version: 2.15.0+cu132
built with CUDA: 13.2
cuda available: True
device 0: NVIDIA GeForce RTX 4050 Laptop GPU
device 0 memory: 5.6 GiB
```

Notes:

- The PyPI wheel for Linux already bundles CUDA 13.2, so no custom PyTorch index is needed. The driver (595.112.07) reports a maximum of CUDA 13.2, so the wheel and driver match exactly.
- The GPU has 6141 MiB in `nvidia-smi`. PyTorch reports 5.6 GiB usable.
- Torch prints `Failed to initialize NumPy` on import. It is a warning only. numpy is not a dependency of this project, so the warning stays.
- Without `--group ml`, `import torch` fails in a fresh environment, and `uv sync` (which CI uses) removes torch from an existing one.

## 23. LiteLLM calls to Anthropic and OpenAI

Script: `llm_providers.py`

Command (makes paid calls for each provider whose key is set):

```bash
uv run python spikes/llm_providers.py
```

Status: code complete. The live run is not done yet. It makes paid calls, so it waits until the owner needs the result. Record the output here when it runs, with the date.

Notes:

- LiteLLM 1.112.3 loads `.env` on import when `LITELLM_MODE` is unset or `DEV` (`litellm/_process_defaults.py`). The script needs no extra step to read keys.
- `claude-haiku-5-5` and `gpt-6-luna` are in LiteLLM's local cost map, both marked `supports_response_schema: True`. The script uses the provider-prefixed names (`anthropic/...`, `openai/...`). An offline run with a fake response returned a cost for both names from the local price table. The live run still has to confirm the cost for the provider's real response.
- Offline check (no API call): a fake `litellm.completion` covered valid output, malformed output, a provider error, and missing keys. The provider paths behaved as the script's output describes.
- No sampling parameters are sent, so each provider's default applies.
