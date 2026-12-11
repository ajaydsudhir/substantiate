"""Compare keyword search methods on a BEIR subset (100 test queries).

Methods:
  ts_rank_cd     Postgres full-text search, OR query, ranked by ts_rank_cd
  pg_textsearch  BM25 from pg_textsearch (image in spikes/postgres-textsearch)
  pg_search      BM25 from ParadeDB pg_search (paradedb image; AGPL-3.0)
  bm25s          In-app BM25 with the bm25s library, English stemming

Run one method per database image, for example:
  uv run --group ml python spikes/keyword_bench.py --dataset scifact \
      --method pg_textsearch --dsn postgresql://postgres:spike@127.0.0.1:55433/postgres
"""

import argparse
import json
import re
import time
from typing import cast

import bm25s
import numpy as np
import psycopg
import Stemmer
from beir_data import (
    DISTRACTORS,
    BeirSubset,
    load_subset,
    metrics_from_rankings,
    recall_at,
)

METHODS = ("ts_rank_cd", "pg_textsearch", "pg_search", "bm25s")
SEARCH_K = 100  # deepest list kept per query; reported Recall@100 uses it


def load_table(conn: psycopg.Connection, subset: BeirSubset) -> None:
    conn.execute("DROP TABLE IF EXISTS bench_docs")
    conn.execute("CREATE TABLE bench_docs (id text PRIMARY KEY, body text NOT NULL)")
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO bench_docs (id, body) VALUES (%s, %s)",
            list(zip(subset.doc_ids, subset.doc_texts, strict=True)),
        )


def ts_or_query(text: str) -> str:
    """Turn free text into an OR of its alphanumeric words for to_tsquery."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " | ".join(words) if words else "''"


def run_postgres(method: str, dsn: str, subset: BeirSubset) -> dict:
    conn = psycopg.connect(dsn, autocommit=True)
    load_table(conn, subset)

    start = time.perf_counter()
    if method == "ts_rank_cd":
        conn.execute(
            "CREATE INDEX bench_gin ON bench_docs "
            "USING gin (to_tsvector('english', body))"
        )
        index_name = "bench_gin"
    elif method == "pg_textsearch":
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_textsearch")
        conn.execute(
            "CREATE INDEX bench_bm25 ON bench_docs USING bm25(body) "
            "WITH (text_config='english')"
        )
        index_name = "bench_bm25"
    elif method == "pg_search":
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_search")
        conn.execute(
            "CREATE INDEX bench_pdb ON bench_docs USING paradedb "
            "(id, (body::pdb.simple('stemmer=english')))"
        )
        index_name = "bench_pdb"
    else:
        raise ValueError(method)
    build_s = time.perf_counter() - start
    size_row = conn.execute("SELECT pg_relation_size(%s)", (index_name,)).fetchone()
    assert size_row is not None
    index_bytes = size_row[0]

    rankings: list[list[str]] = []
    timings: list[float] = []
    for query in subset.query_texts:
        start = time.perf_counter()
        if method == "ts_rank_cd":
            rows = conn.execute(
                "SELECT id FROM bench_docs, to_tsquery('english', %s) q "
                "WHERE to_tsvector('english', body) @@ q "
                "ORDER BY ts_rank_cd(to_tsvector('english', body), q) DESC LIMIT %s",
                (ts_or_query(query), SEARCH_K),
            ).fetchall()
        elif method == "pg_textsearch":
            # BM25 scores are negative; 0 means no query term matched.
            rows = [
                row
                for row in conn.execute(
                    "SELECT id, body <@> to_bm25query(%s, 'bench_bm25') AS s "
                    "FROM bench_docs ORDER BY s LIMIT %s",
                    (query, SEARCH_K),
                ).fetchall()
                if row[1] < 0
            ]
        else:
            rows = conn.execute(
                "SELECT id FROM bench_docs WHERE body ||| %s "
                "ORDER BY pdb.score(id) DESC LIMIT %s",
                (query, SEARCH_K),
            ).fetchall()
        timings.append(time.perf_counter() - start)
        rankings.append([row[0] for row in rows])
    conn.close()

    return _result(method, subset, rankings, build_s, index_bytes, timings)


def run_bm25s(subset: BeirSubset) -> dict:
    stemmer = Stemmer.Stemmer("english")
    start = time.perf_counter()
    corpus_tokens = bm25s.tokenize(
        subset.doc_texts, stopwords="en", stemmer=stemmer, show_progress=False
    )
    retriever = bm25s.BM25()
    retriever.index(corpus_tokens, show_progress=False)
    build_s = time.perf_counter() - start
    index_bytes = sum(
        value.nbytes
        for value in retriever.scores.values()
        if isinstance(value, np.ndarray)
    )

    query_tokens = bm25s.tokenize(
        subset.query_texts,
        stopwords="en",
        stemmer=stemmer,
        return_ids=False,
        show_progress=False,
    )
    timings: list[float] = []
    rankings: list[list[str]] = []
    for single in cast(list[list[str]], query_tokens):
        start = time.perf_counter()
        result = retriever.retrieve(
            [single], k=SEARCH_K, show_progress=False, n_threads=0
        )
        timings.append(time.perf_counter() - start)
        rankings.append([subset.doc_ids[i] for i in result.documents[0].tolist()])

    return _result("bm25s", subset, rankings, build_s, index_bytes, timings)


def _result(
    method: str,
    subset: BeirSubset,
    rankings_by_id: list[list[str]],
    build_s: float,
    index_bytes: int,
    timings: list[float],
) -> dict:
    index_of = {doc_id: i for i, doc_id in enumerate(subset.doc_ids)}
    rankings = [[index_of[doc_id] for doc_id in ranked] for ranked in rankings_by_id]
    ndcg, recall = metrics_from_rankings(
        rankings, subset.doc_ids, subset.query_ids, subset.gold
    )
    return {
        "method": method,
        "nDCG@10": round(ndcg, 4),
        "Recall@10": round(recall, 4),
        "Recall@100": round(
            recall_at(
                rankings, subset.doc_ids, subset.query_ids, subset.gold, SEARCH_K
            ),
            4,
        ),
        "index_build_s": round(build_s, 2),
        "index_mib": round(index_bytes / 2**20, 2),
        "ms_per_query": round(1000 * float(np.mean(timings)), 2),
        "queries": len(subset.query_ids),
        "corpus_docs": len(subset.doc_ids),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=sorted(DISTRACTORS), required=True)
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--dsn", help="Postgres URL, required for the Postgres methods")
    args = parser.parse_args()

    subset = load_subset(args.dataset, DISTRACTORS[args.dataset])
    if args.method == "bm25s":
        result = run_bm25s(subset)
    else:
        if not args.dsn:
            parser.error("--dsn is required for Postgres methods")
        result = run_postgres(args.method, args.dsn, subset)
    result["dataset"] = args.dataset
    print(json.dumps(result))


if __name__ == "__main__":
    main()
