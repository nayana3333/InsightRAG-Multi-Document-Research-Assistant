"""BM25 lexical search over an in-memory inverted index."""

from __future__ import annotations

import math
import re
from collections import Counter

from rag.chunking import Chunk

K1 = 1.5
B = 0.75


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class BM25Index:
    """Built once per set of chunks; a query only touches the postings of its own terms."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self._postings: dict[str, list[tuple[int, int]]] = {}
        self._lengths: list[int] = []
        for position, chunk in enumerate(chunks):
            tokens = tokenize(chunk.text)
            self._lengths.append(len(tokens))
            for token, frequency in Counter(tokens).items():
                self._postings.setdefault(token, []).append((position, frequency))
        total = len(chunks)
        self._average_length = (sum(self._lengths) / total) if total else 0.0
        self._idf = {
            token: math.log(1 + (total - len(postings) + 0.5) / (len(postings) + 0.5))
            for token, postings in self._postings.items()
        }

    def search(self, query: str, limit: int) -> list[tuple[Chunk, float]]:
        scores: dict[int, float] = {}
        average = max(1.0, self._average_length)
        for token in set(tokenize(query)):
            for position, frequency in self._postings.get(token, ()):
                length_norm = 1 - B + B * self._lengths[position] / average
                scores[position] = scores.get(position, 0.0) + self._idf[token] * (
                    frequency * (K1 + 1) / (frequency + K1 * length_norm)
                )
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]
        return [(self.chunks[position], score) for position, score in ranked]
