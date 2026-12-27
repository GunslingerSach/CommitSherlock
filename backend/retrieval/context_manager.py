"""Context-window budgeting, chunk deduplication, compression, and hypothesis-aware retrieval."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from backend.models import CodeChunk
from backend.retrieval.hybrid_retriever import HybridRetriever


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimate (~4 characters per token for source code)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def deduplicate_ranked_chunks(
    ranked: List[Tuple[CodeChunk, float]],
    overlap_threshold: float = 0.6,
) -> List[Tuple[CodeChunk, float]]:
    """Remove duplicate or heavily overlapping chunks from the same file while preserving top rank."""
    kept: List[Tuple[CodeChunk, float]] = []
    seen_ranges: Dict[str, List[Tuple[int, int]]] = {}

    for chunk, score in ranked:
        ranges = seen_ranges.setdefault(chunk.file_path, [])
        is_dup = False
        chunk_len = max(1, chunk.end_line - chunk.start_line + 1)
        for s_start, s_end in ranges:
            overlap = max(0, min(chunk.end_line, s_end) - max(chunk.start_line, s_start) + 1)
            if overlap / chunk_len >= overlap_threshold:
                is_dup = True
                break
        if not is_dup:
            ranges.append((chunk.start_line, chunk.end_line))
            kept.append((chunk, score))

    return kept


def compress_chunk_content(chunk: CodeChunk, max_lines: int = 32) -> str:
    """Compress a code chunk while preserving its header, symbol names, and key lines."""
    lines = chunk.content.splitlines()
    if len(lines) <= max_lines:
        return chunk.content
    head = lines[: max_lines - 8]
    tail = lines[-6:]
    omitted = len(lines) - len(head) - len(tail)
    return "\n".join(head) + f"\n    # ... ({omitted} lines omitted for context budget) ...\n" + "\n".join(tail)


class ContextBudgetManager:
    """Packs retrieved code chunks into a strict token budget with deduplication and compression."""

    def __init__(self, retriever: HybridRetriever, default_token_budget: int = 3200):
        self.retriever = retriever
        self.default_token_budget = default_token_budget

    def retrieve_packed_context(
        self,
        query: str,
        top_k: int = 8,
        token_budget: Optional[int] = None,
        file_pattern: Optional[str] = None,
        exclude_files: Optional[List[str]] = None,
    ) -> Dict[str, object]:
        budget = token_budget or self.default_token_budget
        raw_results = self.retriever.search(query=query, top_k=max(top_k * 2, 12), file_pattern=file_pattern)

        excluded = set(exclude_files or [])
        filtered = [(c, s) for c, s in raw_results if c.file_path not in excluded]
        deduped = deduplicate_ranked_chunks(filtered)

        packed_chunks: List[Dict[str, object]] = []
        tokens_used = 0
        dropped = 0

        for chunk, score in deduped[:top_k]:
            compressed = compress_chunk_content(chunk, max_lines=32)
            header = f"# {chunk.file_path}:{chunk.start_line}-{chunk.end_line} (score={score}, symbols={','.join(chunk.symbol_names[:5])})"
            block = f"{header}\n{compressed}"
            est = estimate_tokens(block)

            if tokens_used + est > budget and packed_chunks:
                dropped += 1
                continue

            tokens_used += est
            packed_chunks.append(
                {
                    "file_path": chunk.file_path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "language": chunk.language,
                    "symbols": chunk.symbol_names[:10],
                    "score": score,
                    "estimated_tokens": est,
                    "snippet": compressed,
                }
            )

        return {
            "query": query,
            "token_budget": budget,
            "tokens_used": tokens_used,
            "chunks_returned": len(packed_chunks),
            "chunks_dropped_for_budget": dropped,
            "chunks": packed_chunks,
        }

    def search_for_hypothesis(
        self,
        hypothesis: str,
        top_k: int = 5,
    ) -> Dict[str, List[Dict[str, object]]]:
        """Hypothesis-aware retrieval fetching supporting and potentially contradicting context."""
        supporting_raw = self.retriever.search(query=hypothesis, top_k=top_k)
        supporting = deduplicate_ranked_chunks(supporting_raw)[:top_k]

        contradicting_query = f"guard validate check handle default fallback test {hypothesis}"
        contradicting_raw = self.retriever.search(query=contradicting_query, top_k=top_k)
        sup_keys = {(c.file_path, c.start_line) for c, _ in supporting}
        contradicting = [
            (c, s)
            for c, s in deduplicate_ranked_chunks(contradicting_raw)
            if (c.file_path, c.start_line) not in sup_keys
        ][: max(2, top_k // 2)]

        return {
            "supporting": [
                {
                    "file_path": c.file_path,
                    "start_line": c.start_line,
                    "end_line": c.end_line,
                    "score": s,
                    "snippet": compress_chunk_content(c, max_lines=20),
                }
                for c, s in supporting
            ],
            "contradicting": [
                {
                    "file_path": c.file_path,
                    "start_line": c.start_line,
                    "end_line": c.end_line,
                    "score": s,
                    "snippet": compress_chunk_content(c, max_lines=20),
                }
                for c, s in contradicting
            ],
        }


def compute_recall_at_k(expected_files: List[str], ranked_files: List[str], k: int = 5) -> float:
    """Compute Retrieval Recall@K using unique ranked file paths."""
    if not expected_files:
        return 1.0
    unique_top_k = list(dict.fromkeys(ranked_files))[:k]
    hits = len(set(expected_files) & set(unique_top_k))
    return round(hits / len(set(expected_files)), 3)
