"""Measure the vLLM server from commit 26: readiness, GPU memory, tokens per second.

Start the server first (command in spikes/README.md), then run:

    python spikes/vllm_bench.py

Uses only the standard library, so no extra dependency group is needed. The
prompt is fixed and the sampling is greedy (temperature 0), so runs are
comparable. Time includes prompt processing and reply generation.
"""

import json
import subprocess
import sys
import time
import urllib.request
from typing import Any

BASE = "http://localhost:8000"
MODEL = "Qwen/Qwen3-4B-AWQ"
RUNS = 5
MAX_TOKENS = 256
PROMPT = "Explain in three sentences why evidence needs a source location."


def wait_ready(timeout_s: float = 600.0) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            with urllib.request.urlopen(f"{BASE}/health", timeout=5) as response:
                if response.status == 200:
                    return
        except OSError:
            pass  # not up yet; the server returns connection errors while loading
        if time.monotonic() > deadline:
            sys.exit(f"server not ready after {timeout_s:.0f} s")
        time.sleep(5)


def post_json(path: str, body: dict[str, object]) -> Any:
    request = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read())


def get_json(path: str) -> Any:
    with urllib.request.urlopen(f"{BASE}{path}", timeout=30) as response:
        return json.loads(response.read())


def gpu_memory_used_mib() -> int:
    # nvidia-smi reports the whole GPU, including any other process on it.
    output = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return int(output.splitlines()[0])


def main() -> None:
    wait_ready()
    served = [model["id"] for model in get_json("/v1/models")["data"]]
    if MODEL not in served:
        sys.exit(f"model {MODEL} not served; server reports {served}")
    print(f"gpu memory used after load: {gpu_memory_used_mib()} MiB")

    body: dict[str, object] = {
        "model": MODEL,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": MAX_TOKENS,
        "temperature": 0,
    }
    for run in range(1, RUNS + 1):
        started = time.monotonic()
        reply = post_json("/v1/chat/completions", body)
        elapsed = time.monotonic() - started
        tokens = reply["usage"]["completion_tokens"]
        print(
            f"run {run}: {tokens} tokens in {elapsed:.2f} s "
            f"= {tokens / elapsed:.1f} tokens/s"
        )
    print(f"gpu memory used after runs: {gpu_memory_used_mib()} MiB")


if __name__ == "__main__":
    main()
