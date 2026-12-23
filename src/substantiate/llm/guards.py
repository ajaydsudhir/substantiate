"""Keep untrusted text inside its data block in a prompt.

Prompts wrap fetched pages, claims, queries and source metadata in tags such as
<evidence>...</evidence> and tell the model to treat them as data. A page could
close the tag early and continue with its own instructions, so the text is
escaped first: each "<" that starts one of the given tags (opening or closing,
any case, with optional spaces) is written as "&lt;". Other text is unchanged, so
prompts without such tags are byte-identical to before.
"""

import re
from collections.abc import Iterable


def neutralise(text: str, tags: Iterable[str]) -> str:
    result = text
    for tag in tags:
        pattern = re.compile(rf"<\s*/?\s*{re.escape(tag)}\b", re.IGNORECASE)
        result = pattern.sub(lambda match: "&lt;" + match.group(0)[1:], result)
    return result
