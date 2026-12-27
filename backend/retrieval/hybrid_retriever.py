"""Hybrid code retriever combining FAISS vector similarity with keyword scoring."""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

import numpy as np

from backend.config import get_settings
from backend.models import CodeChunk

logger = logging.getLogger(__name__)

# Lazily loaded singleton embedding model to avoid reloading per investigation
_EMBEDDING_MODEL = None
_EMBEDDING_MODEL_FAILED = False

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _get_embedding_model(model_name: str):
    global _EMBEDDING_MODEL, _EMBEDDING_MODEL_FAILED
    if _EMBEDDING_MODEL is not None:
        return _EMBEDDING_MODEL
    if _EMBEDDING_MODEL_FAILED:
        return None
    try:
        from sentence_transformers import SentenceTransformer

        logger.info("Loading sentence-transformer model: %s", model_name)
        _EMBEDDING_MODEL = SentenceTransformer(model_name)
        return _EMBEDDING_MODEL
    except Exception as exc:
        logger.warning("Could not load sentence-transformer model (%s): %s. Falling back to keyword retrieval.", model_name, exc)
        _EMBEDDING_MODEL_FAILED = True
        return None


def _tokenize(text: str) -> List[str]:
    raw_tokens = TOKEN_RE.findall(text)
    tokens: List[str] = []
    for tok in raw_tokens:
        # Also split camelCase and snake_case tokens for better keyword recall
        parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", tok).replace("_", " ").split()
        tokens.append(tok.lower())
        if len(parts) > 1:
            tokens.extend(p.lower() for p in parts if len(p) > 1)
    return tokens


def _chunk_to_search_text(chunk: CodeChunk) -> str:
    symbols_str = " ".join(chunk.symbol_names)
    return f"File: {chunk.file_path}\nSymbols: {symbols_str}\n{chunk.content[:2000]}"


class HybridRetriever:
    """Combines dense semantic search (FAISS) with BM25-style keyword search."""

    def __init__(self, chunks: List[CodeChunk], use_embeddings: bool = True):
        self.chunks = chunks
        self.use_embeddings = use_embeddings
        self._faiss_index = None
        self._embeddings_ready = False

        # Keyword index (BM25-like)
        self._doc_tokens: List[List[str]] = []
        self._doc_tf: List[Counter[str]] = []
        self._doc_freq: Counter[str] = Counter()
        self._avg_doc_len: float = 1.0

        self._build_keyword_index()
        if use_embeddings and chunks:
            self._build_vector_index()

    def _build_keyword_index(self) -> None:
        total_len = 0
        for chunk in self.chunks:
            text = _chunk_to_search_text(chunk)
            tokens = _tokenize(text)
            self._doc_tokens.append(tokens)
            tf = Counter(tokens)
            self._doc_tf.append(tf)
            total_len += len(tokens)
            for term in tf.keys():
                self._doc_freq[term] += 1
        if self.chunks:
            self._avg_doc_len = max(1.0, total_len / len(self.chunks))

    def _build_vector_index(self) -> None:
        settings = get_settings()
        model = _get_embedding_model(settings.embedding_model)
        if model is None:
            return
        try:
            import faiss

            texts = [_chunk_to_search_text(c) for c in self.chunks]
            vectors = model.encode(
                texts,
                batch_size=64,
                show_progress_bar=False,
                normalize_embeddings=True,
                convert_to_numpy=True,
            ).astype("float32")

            if vectors.ndim == 2 and vectors.shape[0] > 0:
                dim = vectors.shape[1]
                index = faiss.IndexFlatIP(dim)  # Cosine similarity on normalized vectors
                index.add(vectors)
                self._faiss_index = index
                self._embeddings_ready = True
                logger.info("Built FAISS index with %d vectors (dim=%d)", vectors.shape[0], dim)
        except Exception as exc:
            logger.warning("Failed to build FAISS index: %s. Using keyword search only.", exc)
            self._embeddings_ready = False

    def _bm25_scores(self, query: str) -> Dict[int, float]:
        query_tokens = _tokenize(query)
        if not query_tokens or not self.chunks:
            return {}

        n_docs = len(self.chunks)
        k1 = 1.5
        b = 0.75
        scores: Dict[int, float] = {}

        for idx, tf in enumerate(self._doc_tf):
            doc_len = len(self._doc_tokens[idx])
            score = 0.0
            for term in query_tokens:
                f = tf.get(term, 0)
                if f == 0:
                    continue
                df = self._doc_freq.get(term, 0)
                idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
                denom = f + k1 * (1.0 - b + b * (doc_len / self._avg_doc_len))
                score += idf * (f * (k1 + 1.0)) / denom
            if score > 0:
                # Boost exact substring match in file path or symbols
                q_lower = query.lower()
                if q_lower in self.chunks[idx].file_path.lower():
                    score *= 1.35
                elif any(q_lower in s.lower() for s in self.chunks[idx].symbol_names):
                    score *= 1.25
                scores[idx] = score

        if not scores:
            return {}
        max_score = max(scores.values())
        return {idx: s / max_score for idx, s in scores.items()} if max_score > 0 else {}

    def _semantic_scores(self, query: str, top_k: int) -> Dict[int, float]:
        if not self._embeddings_ready or self._faiss_index is None:
            return {}
        settings = get_settings()
        model = _get_embedding_model(settings.embedding_model)
        if model is None:
            return {}
        try:
            q_vec = model.encode(
                [query],
                show_progress_bar=False,
                normalize_embeddings=True,
                convert_to_numpy=True,
            ).astype("float32")
            k = min(top_k * 3, len(self.chunks))
            sims, indices = self._faiss_index.search(q_vec, k)
            result: Dict[int, float] = {}
            for sim, idx in zip(sims[0], indices[0]):
                if idx >= 0 and sim > 0:
                    result[int(idx)] = float(sim)
            return result
        except Exception as exc:
            logger.warning("Semantic search failed: %s", exc)
            return {}

    def search(
        self,
        query: str,
        top_k: int = 8,
        file_pattern: Optional[str] = None,
        semantic_weight: float = 0.55,
    ) -> List[Tuple[CodeChunk, float]]:
        """Return top_k chunks ranked by combined semantic + keyword score."""
        if not self.chunks or not query.strip():
            return []

        kw_scores = self._bm25_scores(query)
        sem_scores = self._semantic_scores(query, top_k=max(top_k, 10))

        all_indices = set(kw_scores.keys()) | set(sem_scores.keys())
        if not all_indices:
            return []

        pattern_lower = file_pattern.lower().strip() if file_pattern else None
        scored: List[Tuple[int, float]] = []

        for idx in all_indices:
            chunk = self.chunks[idx]
            if pattern_lower and pattern_lower not in chunk.file_path.lower():
                continue

            k_score = kw_scores.get(idx, 0.0)
            s_score = sem_scores.get(idx, 0.0)
            if self._embeddings_ready and sem_scores:
                combined = semantic_weight * s_score + (1.0 - semantic_weight) * k_score
            else:
                combined = k_score
            scored.append((idx, combined))

        scored.sort(key=lambda item: item[1], reverse=True)
        return [(self.chunks[idx], round(score, 4)) for idx, score in scored[:top_k]]

    @property
    def has_vector_index(self) -> bool:
        return self._embeddings_ready
