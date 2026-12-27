import gradio as gr
import httpx

from substantiate.ui.app import LOW_COST_BANNER, build_app
from substantiate.ui.client import ApiClient


def _banner(app: gr.Blocks) -> gr.Markdown:
    [banner] = [
        block
        for block in app.blocks.values()
        if isinstance(block, gr.Markdown) and block.value == LOW_COST_BANNER
    ]
    return banner


def test_low_cost_banner_shows_only_when_low_cost_is_on() -> None:
    # Building the layout makes no API call, so an unused client is enough.
    api = ApiClient(httpx.Client(base_url="http://127.0.0.1:1"))

    assert _banner(build_app(api)).visible is False
    assert _banner(build_app(api, low_cost_default=True)).visible is True
