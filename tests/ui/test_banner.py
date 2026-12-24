import gradio as gr
import httpx

from substantiate.ui.app import DEMO_BANNER, build_app
from substantiate.ui.client import ApiClient


def _markdown_text(app: gr.Blocks) -> str:
    return "\n".join(
        str(block.value)
        for block in app.blocks.values()
        if isinstance(block, gr.Markdown)
    )


def test_demo_banner_shows_only_in_demo_mode() -> None:
    # Building the layout makes no API call, so an unused client is enough.
    api = ApiClient(httpx.Client(base_url="http://127.0.0.1:1"))

    assert DEMO_BANNER not in _markdown_text(build_app(api))
    assert DEMO_BANNER in _markdown_text(build_app(api, demo_mode=True))
