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
