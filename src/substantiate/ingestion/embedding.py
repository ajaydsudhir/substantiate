"""Dense embeddings for evidence text, with Qwen3-Embedding-0.6B (ADR 0005).

`BatchedEmbedder` holds the batching and dimension rules and takes any encode
function, so the rules are tested without torch. `SentenceTransformerEmbedder`
loads the real model; it needs the optional `ml` group (PyTorch and
sentence-transformers), so it is imported only where that group is installed.

Memory: the RTX 4050 has 6 GB shared with the reranker and the local tier
(ADR 0004). Batches are small by default, and peak GPU memory is logged per call.
"""

from collections.abc import Callable, Sequence
from typing import Protocol

import structlog

from substantiate.storage.orm import EMBEDDING_DIMENSION

MODEL_NAME = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_BATCH_SIZE = 8
DEFAULT_MAX_SEQ_LENGTH = 1024

log = structlog.get_logger()


class EmbeddingError(Exception):
    """The model returned vectors of the wrong shape or count."""


class Embedder(Protocol):
    dimension: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def _batches(texts: Sequence[str], size: int) -> list[Sequence[str]]:
    return [texts[start : start + size] for start in range(0, len(texts), size)]


class BatchedEmbedder:
    """Embeds in batches and checks each vector against `dimension`."""

    def __init__(
        self,
        encode: Callable[[Sequence[str]], list[list[float]]],
        *,
        dimension: int = EMBEDDING_DIMENSION,
        batch_size: int = DEFAULT_BATCH_SIZE,
        peak_memory_mib: Callable[[], float | None] = lambda: None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._encode = encode
        self.dimension = dimension
        self._batch_size = batch_size
        self._peak_memory_mib = peak_memory_mib

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for batch in _batches(texts, self._batch_size):
            produced = self._encode(batch)
            if len(produced) != len(batch):
                raise EmbeddingError(
                    f"expected {len(batch)} vectors, got {len(produced)}"
                )
            for vector in produced:
                if len(vector) != self.dimension:
                    raise EmbeddingError(
                        f"expected dimension {self.dimension}, got {len(vector)}"
                    )
            vectors.extend(produced)
        log.info(
            "embedding_batch_done",
            texts=len(texts),
            batch_size=self._batch_size,
            peak_gpu_mib=self._peak_memory_mib(),
        )
        return vectors


class SentenceTransformerEmbedder(BatchedEmbedder):
    """Qwen3-Embedding-0.6B through sentence-transformers, normalised vectors."""

    def __init__(
        self,
        *,
        device: str = "cuda",
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_seq_length: int = DEFAULT_MAX_SEQ_LENGTH,
    ) -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        if device == "cuda":
            model = SentenceTransformer(
                MODEL_NAME,
                device=device,
                model_kwargs={"torch_dtype": torch.float16},
            )
        else:
            model = SentenceTransformer(MODEL_NAME, device=device)
        model.max_seq_length = max_seq_length

        def encode(texts: Sequence[str]) -> list[list[float]]:
            vectors = model.encode(
                list(texts),
                batch_size=len(texts),
                normalize_embeddings=True,
                convert_to_numpy=True,
            )
            return [[float(x) for x in row] for row in vectors]

        def encode_query(text: str) -> list[float]:
            # Qwen3-Embedding ships a "query" prompt. The spike (ADR 0005) encoded
            # queries with it, so retrieval must too; passages above do not use it.
            row = model.encode(
                [text],
                prompt_name="query",
                normalize_embeddings=True,
                convert_to_numpy=True,
            )[0]
            return [float(x) for x in row]

        def peak_mib() -> float | None:
            if device != "cuda" or not torch.cuda.is_available():
                return None
            return torch.cuda.max_memory_allocated() / 2**20

        super().__init__(
            encode,
            batch_size=batch_size,
            peak_memory_mib=peak_mib,
        )
        self._encode_query = encode_query

    def embed_query(self, text: str) -> list[float]:
        """One query vector, encoded with the model's query prompt."""
        vector = self._encode_query(text)
        if len(vector) != self.dimension:
            raise EmbeddingError(
                f"expected dimension {self.dimension}, got {len(vector)}"
            )
        return vector
