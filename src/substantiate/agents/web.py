"""Web worker: Tavily search, then fetch and ingest each result's page.

The search provider is passed in, so Tavily's credit cap applies inside it. The
worker's bounds decide how many pages it may fetch and which hosts it may read.
"""

from substantiate.agents.interfaces import Bounds
from substantiate.agents.search_ingest import Ingest, SearchIngestWorker, SearchReply
from substantiate.retrieval.interfaces import SearchProvider


def web_worker(
    *,
    search: SearchProvider,
    ingest: Ingest,
    bounds: Bounds,
    max_results: int = 5,
) -> SearchIngestWorker:
    return SearchIngestWorker(
        name="web",
        search=lambda query: SearchReply(results=search.search(query)),
        url_for=lambda result: result.url,
        ingest=ingest,
        bounds=bounds,
        max_results=max_results,
    )
