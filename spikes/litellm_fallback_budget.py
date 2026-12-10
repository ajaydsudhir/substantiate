"""Check LiteLLM Router fallback and the SDK budget check, without network calls.

Every deployment answers with `mock_response`, so no provider is contacted, no
key is used and nothing is charged. The script answers three questions:

1. Which errors does a Router fallback catch, and does the fallback answer?
2. What does `litellm.max_budget` check, and when?
3. Does a mocked call add to LiteLLM's global spend counter?

Run it with `uv run python spikes/litellm_fallback_budget.py`.
"""

import litellm
from litellm import BudgetExceededError, Router

MESSAGES = [{"role": "user", "content": "Reply with one word."}]


def answer_text(response: object) -> str:
    # completion() is typed as ModelResponse or a streaming wrapper; only the
    # first has choices.
    if not isinstance(response, litellm.ModelResponse):
        return f"unexpected response type {type(response).__name__}"
    return repr(response.choices[0].message.content)


def make_router(primary_mock: str, with_fallback: bool) -> Router:
    model_list = [
        {
            "model_name": "primary",
            "litellm_params": {
                "model": "anthropic/claude-haiku-5-5",
                "api_key": "not-used",
                "mock_response": primary_mock,
            },
        },
        {
            "model_name": "backup",
            "litellm_params": {
                "model": "openai/gpt-6-luna",
                "api_key": "not-used",
                "mock_response": "answer from backup",
            },
        },
    ]
    # num_retries=0 keeps retries out of the result. The Router retries twice by
    # default, which would hide the first failure behind extra attempts.
    fallbacks = [{"primary": ["backup"]}] if with_fallback else []
    return Router(model_list=model_list, num_retries=0, fallbacks=fallbacks)


def check_router(label: str, primary_mock: str, with_fallback: bool) -> None:
    print(f"\n== router: {label}")
    router = make_router(primary_mock, with_fallback)
    try:
        response = router.completion(model="primary", messages=MESSAGES)
    except Exception as error:  # the spike records the error type; it does not hide it
        print(f"raised: {type(error).__name__}")
        return
    print(f"answer: {answer_text(response)}")


def check_budget() -> None:
    print("\n== budget: litellm.max_budget")
    # _current_cost is LiteLLM's process-wide spend counter. The public API has no
    # setter, so the spike writes it directly to simulate spend already recorded.
    litellm.max_budget = 0.01
    try:
        litellm._current_cost = 0.02
        try:
            litellm.completion(
                model="anthropic/claude-haiku-5-5",
                messages=MESSAGES,
                mock_response="should not be returned",
            )
            print("counter over the limit: call was NOT blocked")
        except BudgetExceededError as error:
            print(f"counter over the limit: blocked before the call ({error})")

        litellm._current_cost = 0.0
        response = litellm.completion(
            model="anthropic/claude-haiku-5-5",
            messages=MESSAGES,
            mock_response="answer under budget",
        )
        print(f"counter under the limit: answer {answer_text(response)}")
        print(f"counter after one mocked call: {litellm._current_cost}")
    finally:
        litellm.max_budget = 0.0
        litellm._current_cost = 0.0


def main() -> None:
    check_router("primary succeeds", "answer from primary", with_fallback=True)
    check_router(
        "primary rate-limited, fallback set",
        "litellm.RateLimitError",
        with_fallback=True,
    )
    check_router(
        "primary rate-limited, no fallback",
        "litellm.RateLimitError",
        with_fallback=False,
    )
    check_router(
        "primary context too long, fallback set",
        "litellm.ContextWindowExceededError",
        with_fallback=True,
    )
    check_budget()


if __name__ == "__main__":
    main()
