from collections.abc import Sequence

import pytest

from substantiate.ingestion.embedding import (
    BatchedEmbedder,
    EmbeddingError,
)


class RecordingEncoder:
    """Fake encoder: vector i has the text length in slot 0 and zeros elsewhere."""

    def __init__(self, dimension: int = 4) -> None:
        self.dimension = dimension
        self.calls: list[int] = []

    def __call__(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(len(texts))
        return [[float(len(t))] + [0.0] * (self.dimension - 1) for t in texts]


def test_texts_are_embedded_in_batches_and_order_is_kept() -> None:
    encoder = RecordingEncoder()
    embedder = BatchedEmbedder(encoder, dimension=4, batch_size=2)

    vectors = embedder.embed(["a", "bb", "ccc", "dddd", "eeeee"])

    assert encoder.calls == [2, 2, 1]
    assert [v[0] for v in vectors] == [1.0, 2.0, 3.0, 4.0, 5.0]


def test_empty_input_makes_no_model_call() -> None:
    encoder = RecordingEncoder()

    assert BatchedEmbedder(encoder, dimension=4).embed([]) == []
    assert encoder.calls == []


def test_wrong_vector_count_is_refused() -> None:
    def short(texts: Sequence[str]) -> list[list[float]]:
        return [[0.0, 0.0]]

    with pytest.raises(EmbeddingError, match="expected 2 vectors"):
        BatchedEmbedder(short, dimension=2, batch_size=2).embed(["a", "b"])


def test_wrong_dimension_is_refused() -> None:
    def wrong(texts: Sequence[str]) -> list[list[float]]:
        return [[0.0, 0.0, 0.0] for _ in texts]

    with pytest.raises(EmbeddingError, match="expected dimension 2"):
        BatchedEmbedder(wrong, dimension=2).embed(["a"])


def test_zero_batch_size_is_refused() -> None:
    with pytest.raises(ValueError):
        BatchedEmbedder(RecordingEncoder(), dimension=4, batch_size=0)


def test_default_dimension_matches_the_storage_column() -> None:
    from substantiate.storage.orm import EMBEDDING_DIMENSION

    assert BatchedEmbedder(RecordingEncoder()).dimension == EMBEDDING_DIMENSION


@pytest.mark.live
def test_real_model_gives_normalised_1024_vectors_on_gpu() -> None:
    """Loads Qwen3-Embedding-0.6B (cached after the first download) on the GPU."""
    pytest.importorskip("sentence_transformers", reason="needs the ml group")
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("no CUDA device")
    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    embedder = SentenceTransformerEmbedder(device="cuda", batch_size=2)
    texts = [
        "Quarterly revenue rose 12 percent year on year.",
        "Sales increased by twelve percent compared with last year.",
        "The cathedral was built in the twelfth century.",
    ]

    vectors = embedder.embed(texts)

    assert len(vectors) == 3
    assert all(len(v) == 1024 for v in vectors)
    norm = sum(x * x for x in vectors[0]) ** 0.5
    assert norm == pytest.approx(1.0, abs=1e-2)

    def cosine(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert cosine(vectors[0], vectors[1]) > cosine(vectors[0], vectors[2])
