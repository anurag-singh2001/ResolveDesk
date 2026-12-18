"""Local embeddings (384 dims). fastembed runs BAAI/bge-small-en-v1.5 via ONNX: no PyTorch,
small and light enough for a laptop. Tests use HashEmbedder so they never download a model."""

import hashlib
import math
import re
from functools import cache
from typing import Protocol

from app.core.models import EMBEDDING_DIMS

MODEL_NAME = "BAAI/bge-small-en-v1.5"


class Embedder(Protocol):
    model_id: str  # stored with ingested chunks: vectors from different models never mix

    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedder:
    """The real model. Downloaded (~130 MB) on first use into fastembed's cache."""

    def __init__(self, model_name: str = MODEL_NAME, *, local_files_only: bool = False) -> None:
        self.model_name = model_name
        self.model_id = f"fastembed:{model_name}"
        self.local_files_only = local_files_only

    def fits_input(self, text: str) -> bool:
        # ONNX uses this exact tokenizer, including special tokens. token_count alone
        # counts only the surviving window and silently misses truncated input.
        model = _model(self.model_name, self.local_files_only)
        encoding = model.model.tokenize([text])[0]
        return not encoding.overflowing and len(encoding.ids) <= 512

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = _model(self.model_name, self.local_files_only)
        return [[float(x) for x in v] for v in model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # bge models expect a search prefix on queries only; fastembed's query_embed adds it.
        model = _model(self.model_name, self.local_files_only)
        return [float(x) for x in next(iter(model.query_embed(text)))]


@cache
def _model(name: str, local_files_only: bool):
    from fastembed import TextEmbedding  # heavy import: only when the real model is used

    return TextEmbedding(model_name=name, local_files_only=local_files_only)


class HashEmbedder:
    """Deterministic bag-of-words hashing into 384 dims, L2-normalised. Shared words give
    higher cosine similarity, so retrieval tests behave sensibly without any model."""

    model_id = "hash-v1"

    def fits_input(self, text: str) -> bool:
        return True  # Hashing consumes the entire input.

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._one(text)

    @staticmethod
    def _one(text: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIMS
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big")
            vec[h % EMBEDDING_DIMS] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]
