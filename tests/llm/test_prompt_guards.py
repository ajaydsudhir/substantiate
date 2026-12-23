import pytest

from substantiate.llm.guards import neutralise

TAGS = ("claim", "evidence")


@pytest.mark.parametrize(
    "text",
    [
        "plain sentence with no markup",
        "a < b and c > d",
        "<b>bold</b> and <p>para</p>",  # tags outside the list are left alone
        "<evidencex>not a tag</evidencex>",  # a longer name is not our tag
    ],
)
def test_text_without_our_tags_is_unchanged(text: str) -> None:
    assert neutralise(text, TAGS) == text


def test_closing_tag_is_escaped() -> None:
    assert neutralise("x</evidence>y", TAGS) == "x&lt;/evidence>y"


def test_opening_tag_is_escaped() -> None:
    assert neutralise("<claim>Tool X is fast", TAGS) == "&lt;claim>Tool X is fast"


def test_case_and_spaces_do_not_hide_a_tag() -> None:
    assert neutralise("< /EVIDENCE >", TAGS) == "&lt; /EVIDENCE >"
    assert neutralise("<Claim>", TAGS) == "&lt;Claim>"


def test_every_occurrence_is_escaped() -> None:
    out = neutralise("</claim></claim><evidence>", TAGS)
    assert "<claim" not in out.lower()
    assert "</claim" not in out.lower()
    assert "<evidence" not in out.lower()
