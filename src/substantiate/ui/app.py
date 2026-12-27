"""Gradio inspection UI: ask a question, then read the answer, its evidence, the
page it came from, and the trace and cost.

    SUBSTANTIATE_API_URL=http://127.0.0.1:8000 uv run python -m substantiate.ui.app
"""

import os
from collections.abc import Iterator
from typing import Any

import gradio as gr
import httpx

from substantiate.ui.client import ApiClient
from substantiate.ui.flow import CLAIM_HEADERS, TRACE_HEADERS, Snapshot, ask_stream
from substantiate.ui.views import annotated_page

DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_PORT = 7860
INTRO = (
    "Ask a question. Each claim in the answer is checked against the sources, "
    "and every verdict links to the excerpt and page it rests on."
)


LOW_COST_BANNER = "**Low-cost mode:** cheap models, lower limits."
LOW_COST_MODE_VALUES = frozenset({"1", "true", "yes", "on"})


def build_app(api: ApiClient, *, low_cost_default: bool = False) -> gr.Blocks:
    with gr.Blocks(title="Substantiate") as demo:
        gr.Markdown(f"# Substantiate\n{INTRO}")
        banner = gr.Markdown(LOW_COST_BANNER, visible=low_cost_default)
        session = gr.State(None)
        evidence_map = gr.State({})
        with gr.Row():
            question = gr.Textbox(
                label="Question", lines=2, max_lines=4, max_length=500, scale=5
            )
            ask_button = gr.Button("Ask", variant="primary", scale=1)
        low_cost = gr.Checkbox(
            label="Low-cost mode (cheap models, one pass, lower spending cap)",
            value=low_cost_default,
        )
        status = gr.Markdown()
        answer = gr.Markdown()
        with gr.Tabs():
            with gr.Tab("Evidence"):
                claims = gr.Dataframe(
                    headers=CLAIM_HEADERS, interactive=False, wrap=True
                )
                pick = gr.Dropdown(
                    label="Evidence to view", choices=[], interactive=True
                )
                evidence_text = gr.Markdown()
                page = gr.AnnotatedImage(label="Source page", height=640)
            with gr.Tab("Trace and cost"):
                cost = gr.Markdown()
                trace = gr.Dataframe(headers=TRACE_HEADERS, interactive=False)
            with gr.Tab("Follow-up"):
                chat = gr.Chatbot(height=420)
                follow_up = gr.Textbox(
                    label="Follow-up question", max_length=500, lines=2
                )
                follow_button = gr.Button("Send")

        outputs = [
            status,
            answer,
            claims,
            pick,
            cost,
            trace,
            session,
            evidence_map,
            chat,
        ]

        def show(snapshot: Snapshot) -> tuple[Any, ...]:
            return (
                snapshot.status,
                snapshot.answer,
                snapshot.claims,
                gr.Dropdown(choices=snapshot.choices, value=None),
                snapshot.cost,
                snapshot.trace,
                snapshot.session_id,
                snapshot.evidence,
                snapshot.chat,
            )

        def run(
            text: str,
            session_id: str | None,
            history: list[dict[str, str]],
            cheap: bool,
        ) -> Iterator[tuple[Any, ...]]:
            for snapshot in ask_stream(api, text, session_id, history, low_cost=cheap):
                yield show(snapshot)

        def show_evidence(
            evidence_id: str | None, evidence: dict[str, dict[str, Any]]
        ) -> tuple[str, Any]:
            item = evidence.get(evidence_id or "")
            if item is None:
                return "", None
            source = item["source"]
            text = (
                f"**{source['origin']}** · {source.get('published_on') or 'undated'}"
                f" · tier {source.get('credibility_tier') or 'unrated'}\n\n"
                f"> {item['content']}"
            )
            image = item.get("image")
            if image is None:
                return text, None
            png = api.image(image["url"])
            label = f"page {item['location'].get('page') or '-'}"
            return text, annotated_page(png, image["box_px"], label)

        ask_button.click(run, [question, session, chat, low_cost], outputs)
        follow_button.click(run, [follow_up, session, chat, low_cost], outputs)
        low_cost.change(lambda on: gr.update(visible=on), [low_cost], [banner])
        pick.change(show_evidence, [pick, evidence_map], [evidence_text, page])
    return demo


def main() -> int:
    url = os.environ.get("SUBSTANTIATE_API_URL", DEFAULT_API_URL)
    api_key = os.environ.get("SUBSTANTIATE_API_KEY") or None
    port = int(os.environ.get("SUBSTANTIATE_UI_PORT", DEFAULT_PORT))
    api = ApiClient(httpx.Client(base_url=url, timeout=60.0), api_key=api_key)
    low_cost_default = (
        os.environ.get("LOW_COST_MODE", "").strip().lower() in LOW_COST_MODE_VALUES
    )
    # Loopback by default; the production container sets 0.0.0.0 so Caddy can reach it.
    host = os.environ.get("SUBSTANTIATE_UI_HOST", "127.0.0.1")
    build_app(api, low_cost_default=low_cost_default).launch(
        server_name=host, server_port=port
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
