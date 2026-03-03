"""
Shared BM25 sparse retrieval index used by all semantic matchers.
Pure Python + numpy — no extra packages required.
"""

from __future__ import annotations

import math
import re
from typing import List

import numpy as np


class BM25Index:
    """
    Okapi BM25 sparse index over a fixed question corpus.

    Scores are normalised to [0, 1] by dividing by the per-query maximum
    so they can be linearly combined with cosine-similarity scores.

    Parameters
    ----------
    k1 : term-frequency saturation (default 1.5)
    b  : length normalisation   (default 0.75)
    """

    _TOKEN_RE = re.compile(r"\b\w+\b")

    def __init__(self, documents: List[str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b

        self.doc_tokens: List[List[str]] = [
            self._TOKEN_RE.findall(d.lower()) for d in documents
        ]
        n = len(documents)
        self.avgdl: float = sum(len(t) for t in self.doc_tokens) / max(n, 1)

        # Document frequency
        df: dict = {}
        for tokens in self.doc_tokens:
            for tok in set(tokens):
                df[tok] = df.get(tok, 0) + 1

        # IDF with +1 smoothing (Robertson-Sparck Jones)
        self.idf: dict = {
            tok: math.log((n - freq + 0.5) / (freq + 0.5) + 1)
            for tok, freq in df.items()
        }

    def score(self, query: str) -> np.ndarray:
        """
        Return a BM25 score array of shape (n_documents,) normalised to [0, 1].
        Returns all-zeros when the query has no tokens matching the corpus.
        """
        query_tokens = self._TOKEN_RE.findall(query.lower())
        scores = np.zeros(len(self.doc_tokens), dtype=np.float32)

        for tok in query_tokens:
            if tok not in self.idf:
                continue
            idf = self.idf[tok]
            for doc_idx, dtokens in enumerate(self.doc_tokens):
                tf = dtokens.count(tok)
                if tf == 0:
                    continue
                dl = len(dtokens)
                num = tf * (self.k1 + 1)
                den = tf + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1))
                scores[doc_idx] += idf * num / den

        max_score = scores.max()
        if max_score > 0:
            scores /= max_score
        return scores
