"""Sentence embeddings and cross-encoder reranking for policy retrieval (PRD §FR4, RAG v2).

The production pair is BGE-small (384 dimensions) and a MiniLM cross-encoder, both run locally through fastembed
(ONNX, no GPU, no external API). A deterministic hashing embedder keeps tests and offline machines working; with
`POLICY_EMBEDDINGS=off` retrieval falls back to keyword search.
"""

import hashlib
import logging
import math
import re
from functools import lru_cache

from django.conf import settings

logger = logging.getLogger(__name__)

DIMENSIONS = 384
_TOKEN = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """Signed feature hashing of words and word pairs. Deterministic and dependency-free; for tests and offline use."""

    name = "hashing-384"
    # Cosine similarity below which a clause is treated as unrelated to the query.
    min_similarity = 0.12

    def _vector(self, text: str) -> list[float]:
        words = _TOKEN.findall((text or "").lower())
        features = words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]
        vector = [0.0] * DIMENSIONS
        for feature in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % DIMENSIONS
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FastEmbedEmbedder:
    # BGE cosine scores of unrelated questions overlap related ones (0.50-0.67 vs >= 0.67 on the gold set), so this
    # cut-off only drops clear misses; the reranker decides answerability.
    min_similarity = 0.6

    def __init__(self, model_name: str):
        from fastembed import TextEmbedding

        self.name = model_name
        self._model = TextEmbedding(model_name, cache_dir=str(settings.MODEL_CACHE_DIR))

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FastEmbedReranker:
    # ms-marco logits. Calibrated on the gold set: in-scope best scores are >= -0.2, out-of-scope <= -5.1.
    min_score = -2.0

    def __init__(self, model_name: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = model_name
        self._model = TextCrossEncoder(model_name, cache_dir=str(settings.MODEL_CACHE_DIR))

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [float(value) for value in self._model.rerank(query, list(passages))]


@lru_cache(maxsize=4)
def _load_embedder(mode: str, model_name: str):
    if mode == "hashing":
        return HashingEmbedder()
    if mode == "fastembed":
        try:
            return FastEmbedEmbedder(model_name)
        except Exception:
            # Offline first run or a missing model file: keyword retrieval still works.
            logger.exception("Could not load embedding model %s", model_name)
    return None


@lru_cache(maxsize=4)
def _load_reranker(mode: str, model_name: str):
    if mode == "fastembed":
        try:
            return FastEmbedReranker(model_name)
        except Exception:
            logger.exception("Could not load reranker %s", model_name)
    return None


def get_embedder():
    return _load_embedder(settings.POLICY_EMBEDDINGS, settings.POLICY_EMBEDDING_MODEL)


def get_reranker():
    return _load_reranker(settings.POLICY_RERANKER, settings.POLICY_RERANKER_MODEL)


def clause_passage(clause) -> str:
    title = f"{clause.clause_id} {clause.title}".strip()
    return f"{title}. {clause.text}" if title else clause.text


def cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
