"""Send one structured-output request to each hosted provider through LiteLLM.

Run it with `uv run python spikes/llm_providers.py`. This makes paid API calls
for every provider whose key is set, so run it only when you intend to spend.

Keys come from the environment, never from this file. LiteLLM loads the
project's .env when it is imported (default LITELLM_MODE=DEV, without
overriding variables already set), so no extra step is needed.

Each provider is skipped, not failed, when its key is missing. For every
response the script reports the parsed verdict, whether it validated against
the schema, the token counts, and the cost LiteLLM computes.
"""

import os
from dataclasses import dataclass
from typing import Literal

import litellm
from pydantic import BaseModel, ValidationError


@dataclass(frozen=True)
class Provider:
    model: str
    key_names: tuple[str, ...]
    # Upper limit on output tokens. Set high for the OpenAI model so its answer
    # has room; if a reply is cut off, the run prints "valid: no".
    max_tokens: int


# No sampling parameters are sent: each provider's default applies, so the run
# does not depend on which temperature values a given model accepts.
PROVIDERS: dict[str, Provider] = {
    "claude": Provider(
        model="anthropic/claude-haiku-5-5",
        key_names=("ANTHROPIC_API_KEY",),
        max_tokens=300,
    ),
    "openai": Provider(
        model="openai/gpt-6-luna",
        key_names=("OPENAI_API_KEY",),
        max_tokens=2000,
    ),
}

CLAIM = "The RTX 4050 Laptop GPU has at least 6 GB of memory."
PASSAGE = "NVIDIA GeForce RTX 4050 Laptop GPU: memory 6141 MiB (GDDR6)."
PROMPT = (
    "Decide whether the passage supports the claim.\n"
    f"Claim: {CLAIM}\n"
    f"Passage: {PASSAGE}\n"
    "Answer with the label and a one-sentence reason."
)


class Verdict(BaseModel):
    label: Literal["supports", "contradicts", "insufficient"]
    reason: str


def has_key(names: tuple[str, ...]) -> bool:
    return any(os.environ.get(name) for name in names)


def run(name: str, provider: Provider) -> None:
    print(f"\n== {name}: {provider.model}")
    try:
        response = litellm.completion(
            model=provider.model,
            messages=[{"role": "user", "content": PROMPT}],
            response_format=Verdict,
            max_tokens=provider.max_tokens,
        )
    except Exception as error:  # the spike records failures; it does not hide them
        print(f"call failed: {type(error).__name__}: {error}")
        return

    if not isinstance(response, litellm.ModelResponse):
        print(f"unexpected response type: {type(response).__name__}")
        return

    content = response.choices[0].message.content or ""
    try:
        verdict = Verdict.model_validate_json(content)
        print(f"valid: yes  label={verdict.label}  reason={verdict.reason}")
    except ValidationError:
        print(f"valid: no  raw={content!r}")

    # LiteLLM declares usage as optional, and ty cannot see it on ModelResponse.
    usage = getattr(response, "usage", None)
    if usage is not None:
        print(
            f"tokens: prompt={usage.prompt_tokens} completion={usage.completion_tokens}"
        )
    else:
        print("tokens: not reported")
    try:
        print(f"cost: ${litellm.completion_cost(completion_response=response):.6f}")
    except Exception as error:
        print(f"cost: unavailable ({type(error).__name__}: {error})")


def main() -> None:
    for name, provider in PROVIDERS.items():
        if not has_key(provider.key_names):
            print(f"\n== {name}: skipped, set one of {', '.join(provider.key_names)}")
            continue
        run(name, provider)


if __name__ == "__main__":
    main()
