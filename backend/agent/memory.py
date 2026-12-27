"""Structured short-term investigation memory with tool-result caching."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.models import utc_now_iso


@dataclass
class HypothesisRecord:
    id: str
    statement: str
    status: str = "active"  # "active" | "supported" | "rejected"
    supporting_evidence: List[str] = field(default_factory=list)
    contradicting_evidence: List[str] = field(default_factory=list)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class EvidenceItem:
    id: str
    source_tool: str
    file_path: str
    start_line: int
    end_line: int
    summary: str
    verified: bool = False
    snippet_preview: str = ""
    timestamp: str = field(default_factory=utc_now_iso)


@dataclass
class ToolExecutionRecord:
    call_id: int
    tool_name: str
    args: Dict[str, Any]
    cache_key: str
    cached: bool
    success: bool
    duration_ms: float
    result_summary: str
    error: Optional[str] = None
    timestamp: str = field(default_factory=utc_now_iso)


def make_cache_key(tool_name: str, args: Dict[str, Any]) -> str:
    """Create a canonical deterministic cache key for a tool call."""
    normalized = json.dumps(args or {}, sort_keys=True, default=str)
    digest = hashlib.sha256(f"{tool_name}:{normalized}".encode("utf-8")).hexdigest()[:16]
    return f"{tool_name}:{digest}"


class InvestigationMemory:
    """Tracks state, hypotheses, inspected files, evidence, and cached tool results."""

    def __init__(self, problem_statement: str, max_cache_entries: int = 64):
        self.problem_statement = problem_statement
        self.max_cache_entries = max_cache_entries

        self.plan: List[str] = []
        self.hypotheses: List[HypothesisRecord] = []
        self.inspected_files: Dict[str, List[Tuple[int, int]]] = {}
        self.evidence: List[EvidenceItem] = []
        self.tool_history: List[ToolExecutionRecord] = []
        self.unresolved_questions: List[str] = []
        self._tool_cache: Dict[str, Dict[str, Any]] = {}
        self._seen_evidence_keys: Set[str] = set()
        self.cache_hits: int = 0

    def set_plan(self, plan: List[str]) -> None:
        self.plan = [str(p).strip() for p in plan if str(p).strip()]

    def add_hypothesis(self, statement: str, status: str = "active") -> HypothesisRecord:
        clean = statement.strip()
        for existing in self.hypotheses:
            if existing.statement.lower() == clean.lower():
                existing.status = status
                existing.updated_at = utc_now_iso()
                return existing
        rec = HypothesisRecord(
            id=f"H{len(self.hypotheses) + 1}",
            statement=clean,
            status=status,
        )
        self.hypotheses.append(rec)
        return rec

    def update_hypothesis_status(
        self,
        hypothesis_id: str,
        status: str,
        note: str = "",
        contradicts: bool = False,
    ) -> Optional[HypothesisRecord]:
        for h in self.hypotheses:
            if h.id == hypothesis_id:
                h.status = status
                h.updated_at = utc_now_iso()
                if note:
                    if contradicts:
                        h.contradicting_evidence.append(note[:240])
                    else:
                        h.supporting_evidence.append(note[:240])
                return h
        return None

    def record_inspected_file(self, file_path: str, start_line: int = 1, end_line: int = 1) -> None:
        if not file_path:
            return
        ranges = self.inspected_files.setdefault(file_path, [])
        rng = (max(1, int(start_line)), max(1, int(end_line)))
        if rng not in ranges:
            ranges.append(rng)

    def add_evidence(
        self,
        source_tool: str,
        file_path: str,
        start_line: int,
        end_line: int,
        summary: str,
        verified: bool = False,
        snippet_preview: str = "",
    ) -> Optional[EvidenceItem]:
        key = f"{file_path}:{start_line}-{end_line}"
        if key in self._seen_evidence_keys:
            return None
        self._seen_evidence_keys.add(key)
        item = EvidenceItem(
            id=f"E{len(self.evidence) + 1}",
            source_tool=source_tool,
            file_path=file_path,
            start_line=max(1, int(start_line)),
            end_line=max(1, int(end_line)),
            summary=summary[:240],
            verified=verified,
            snippet_preview=snippet_preview[:300],
        )
        self.evidence.append(item)
        return item

    def add_unresolved_question(self, question: str) -> None:
        q = question.strip()
        if q and q not in self.unresolved_questions:
            self.unresolved_questions.append(q)

    def get_cached_result(self, tool_name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        key = make_cache_key(tool_name, args)
        return self._tool_cache.get(key)

    def store_cached_result(self, tool_name: str, args: Dict[str, Any], result: Dict[str, Any]) -> str:
        key = make_cache_key(tool_name, args)
        if len(self._tool_cache) >= self.max_cache_entries:
            # Drop oldest inserted entry
            oldest_key = next(iter(self._tool_cache))
            del self._tool_cache[oldest_key]
        self._tool_cache[key] = result
        return key

    def record_tool_execution(
        self,
        tool_name: str,
        args: Dict[str, Any],
        cache_key: str,
        cached: bool,
        success: bool,
        duration_ms: float,
        result_summary: str,
        error: Optional[str] = None,
    ) -> ToolExecutionRecord:
        if cached:
            self.cache_hits += 1
        rec = ToolExecutionRecord(
            call_id=len(self.tool_history) + 1,
            tool_name=tool_name,
            args=args,
            cache_key=cache_key,
            cached=cached,
            success=success,
            duration_ms=round(duration_ms, 2),
            result_summary=result_summary[:240],
            error=error,
        )
        self.tool_history.append(rec)
        return rec

    @property
    def active_hypotheses(self) -> List[HypothesisRecord]:
        return [h for h in self.hypotheses if h.status in ("active", "supported")]

    @property
    def rejected_hypotheses(self) -> List[HypothesisRecord]:
        return [h for h in self.hypotheses if h.status == "rejected"]

    def to_context_summary(self, max_chars: int = 1800) -> str:
        """Render a compressed, token-budgeted summary of current investigation state."""
        lines: List[str] = []
        if self.inspected_files:
            file_list = ", ".join(sorted(self.inspected_files.keys())[:20])
            lines.append(f"Inspected files ({len(self.inspected_files)}): {file_list}")
        if self.active_hypotheses:
            lines.append("Active hypotheses:")
            for h in self.active_hypotheses[:5]:
                lines.append(f"  - [{h.id}:{h.status}] {h.statement}")
        if self.rejected_hypotheses:
            lines.append("Rejected hypotheses:")
            for h in self.rejected_hypotheses[:3]:
                lines.append(f"  - [{h.id}:rejected] {h.statement}")
        if self.evidence:
            lines.append(f"Collected evidence ({len(self.evidence)} items):")
            for ev in self.evidence[-6:]:
                vtag = "verified" if ev.verified else "unverified"
                lines.append(f"  - [{ev.id}] {ev.file_path}:{ev.start_line}-{ev.end_line} ({vtag}): {ev.summary}")
        if self.tool_history:
            recent = [f"{t.tool_name}{'(cached)' if t.cached else ''}" for t in self.tool_history[-6:]]
            lines.append(f"Recent tools: {', '.join(recent)} (cache hits: {self.cache_hits})")
        if self.unresolved_questions:
            lines.append("Unresolved questions:")
            for q in self.unresolved_questions[:4]:
                lines.append(f"  - {q}")

        summary = "\n".join(lines)
        if len(summary) > max_chars:
            summary = summary[: max_chars - 24] + "\n... [memory compressed]"
        return summary

    def to_dict(self) -> Dict[str, Any]:
        """Serialize investigation memory for SQLite persistence and SSE streaming."""
        return {
            "problem_statement": self.problem_statement,
            "plan": self.plan,
            "hypotheses": [asdict(h) for h in self.hypotheses],
            "inspected_files": {k: [list(r) for r in v] for k, v in self.inspected_files.items()},
            "evidence": [asdict(e) for e in self.evidence],
            "tool_history": [asdict(t) for t in self.tool_history],
            "unresolved_questions": self.unresolved_questions,
            "cache_hits": self.cache_hits,
        }
