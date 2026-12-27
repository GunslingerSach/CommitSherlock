"""Shared Pydantic data models for CommitSherlock."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class InvestigationStatus(str, Enum):
    PENDING = "pending"
    CLONING = "cloning"
    INDEXING = "indexing"
    INVESTIGATING = "investigating"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    FAILED = "failed"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CodeEvidence(BaseModel):
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    snippet: str = ""
    relevance: str = ""
    verified: bool = False


class CommitEvidence(BaseModel):
    commit_hash: str
    short_hash: str = ""
    author: str = ""
    date: str = ""
    message: str = ""
    relevance: str = ""
    verified: bool = False


class InvestigationStep(BaseModel):
    step_number: int
    type: str  # "plan" | "tool_call" | "tool_result" | "status" | "error" | "synthesis"
    title: str
    tool_name: Optional[str] = None
    tool_args: Optional[Dict[str, Any]] = None
    tool_result_summary: Optional[str] = None
    tool_result: Optional[Any] = None
    timestamp: str = Field(default_factory=utc_now_iso)


class InvestigationReport(BaseModel):
    bug_summary: str
    investigation_steps: List[str] = Field(default_factory=list)
    root_cause: str
    verified_root_cause: str = ""
    root_cause_hypotheses: List[str] = Field(default_factory=list)
    is_hypothesis: bool = True
    code_evidence: List[CodeEvidence] = Field(default_factory=list)
    git_commits: List[CommitEvidence] = Field(default_factory=list)
    alternative_hypotheses: List[str] = Field(default_factory=list)
    recommended_fix: str
    suggested_tests: List[str] = Field(default_factory=list)
    unresolved_uncertainties: List[str] = Field(default_factory=list)
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM
    confidence_explanation: str = ""
    prompt_version: str = "2.0.0"
    tools_used: List[str] = Field(default_factory=list)
    files_inspected: List[str] = Field(default_factory=list)
    groundedness_score: float = 0.0


class InvestigationRequest(BaseModel):
    repo_url: str = Field(..., min_length=10, max_length=500)
    bug_description: str = Field(..., min_length=10, max_length=4000)


class InvestigationRecord(BaseModel):
    id: str
    repo_url: str
    repo_name: str
    bug_description: str
    status: InvestigationStatus = InvestigationStatus.PENDING
    error_message: Optional[str] = None
    plan: List[str] = Field(default_factory=list)
    steps: List[InvestigationStep] = Field(default_factory=list)
    files_inspected: List[str] = Field(default_factory=list)
    report: Optional[InvestigationReport] = None
    tool_call_count: int = 0
    max_tool_calls: int = 12
    prompt_version: str = "2.0.0"
    memory_state: Dict[str, Any] = Field(default_factory=dict)
    tool_cache_hits: int = 0
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    completed_at: Optional[str] = None
    indexed_files_count: int = 0
    indexed_chunks_count: int = 0


class RepoFileMetadata(BaseModel):
    file_path: str  # POSIX relative path
    language: str
    size_bytes: int
    line_count: int
    symbols: List[str] = Field(default_factory=list)


class CodeChunk(BaseModel):
    chunk_id: str
    file_path: str
    language: str
    start_line: int
    end_line: int
    content: str
    symbol_names: List[str] = Field(default_factory=list)
    chunk_type: str = "block"  # "function" | "class" | "block"


class ScenarioEvaluationResult(BaseModel):
    scenario_id: str
    title: str
    repo_path_or_url: str
    expected_files: List[str]
    identified_files: List[str]
    file_hit: bool
    file_recall: float
    recall_at_5: float = 0.0
    retrieval_relevance: float
    root_cause_match: bool
    root_cause_score: float
    groundedness: float = 0.0
    tool_selection_accuracy: float = 0.0
    tool_calls_used: int = 0
    expected_tools: List[str] = Field(default_factory=list)
    tools_called: List[str] = Field(default_factory=list)
    total_citations: int
    valid_citations: int
    citation_validity: float
    unsupported_claims: int
    unsupported_claim_rate: float
    passed: bool = False
    duration_seconds: float
    notes: str = ""
    mode: str = "retrieval_only"  # "agent" | "retrieval_only"
    human_review_status: str = "pending_review"
    error: Optional[str] = None


class EvaluationRunSummary(BaseModel):
    id: str
    created_at: str = Field(default_factory=utc_now_iso)
    mode: str = "retrieval_only"
    prompt_version: str = "2.0.0"
    scenarios_tested: int
    passed_scenarios: int = 0
    failed_scenarios: int = 0
    root_cause_accuracy: float
    file_identification_accuracy: float
    recall_at_5: float = 0.0
    retrieval_relevance: float
    citation_validity: float
    groundedness: float = 0.0
    tool_selection_accuracy: float = 0.0
    unsupported_claim_rate: float
    avg_tool_calls: float = 0.0
    avg_investigation_time: float = 0.0
    automated_metrics: List[str] = Field(
        default_factory=lambda: [
            "root_cause_accuracy",
            "recall_at_5",
            "citation_validity",
            "groundedness",
            "tool_selection_accuracy",
            "unsupported_claim_rate",
            "avg_tool_calls",
            "avg_investigation_time",
        ]
    )
    human_reviewed_metrics: List[str] = Field(
        default_factory=lambda: ["fix_quality_review", "hypothesis_plausibility_review"]
    )
    results: List[ScenarioEvaluationResult] = Field(default_factory=list)
