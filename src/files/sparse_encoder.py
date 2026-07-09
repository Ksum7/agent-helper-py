"""
Sparse TF vectors for Qdrant hybrid search.

Uses FNV-1a hash trick to map tokens → indices in a fixed vocab space.
Qdrant applies IDF weighting when the collection uses modifier='idf',
so we only need normalized term frequencies here.
"""

import re
from dataclasses import dataclass

VOCAB_SIZE = 30007  # prime — keeps collision probability low


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]


def build_sparse_vector(text: str) -> SparseVector:
    tokens = _tokenize(text)
    if not tokens:
        return SparseVector(indices=[], values=[])

    tf: dict[int, int] = {}
    for token in tokens:
        idx = _fnv1a(token) % VOCAB_SIZE
        tf[idx] = tf.get(idx, 0) + 1

    total = len(tokens)
    entries = list(tf.items())

    return SparseVector(
        indices=[idx for idx, _ in entries],
        values=[float((freq / total) ** 0.5) for _, freq in entries],
    )


def _tokenize(text: str) -> list[str]:
    lowered = text.lower()
    # Keep unicode letters/digits, collapse everything else to space
    cleaned = re.sub(r"[^\w]+", " ", lowered, flags=re.UNICODE)
    return [t for t in cleaned.split() if 2 <= len(t) <= 40]


def _fnv1a(s: str) -> int:
    """FNV-1a 32-bit — fast, deterministic, good distribution."""
    h = 0x811C9DC5
    for ch in s.encode("utf-8"):
        h ^= ch
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h
