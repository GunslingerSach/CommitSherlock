"""Deterministic unit and integration tests for upgraded CommitSherlock capabilities."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.agent.investigator import CommitSherlockAgent, compute_groundedness
from backend.agent.memory import InvestigationMemory, make_cache_key
from backend.agent.prompts import (
    CURRENT_PROMPT_VERSION,
    build_investigation_user_message,
    get_prompt_template,
    list_prompt_versions,
)
from backend.evaluation.scenarios import SCENARIOS, materialize_scenario_repo
from backend.main import app
from backend.models import CodeChunk, CodeEvidence, CommitEvidence
from backend.repository.indexer import RepositoryIndex
from backend.retrieval.context_manager import (
    ContextBudgetManager,
    compress_chunk_content,
    compute_recall_at_k,
    deduplicate_ranked_chunks,
    estimate_tokens,
)
from backend.retrieval.hybrid_retriever import HybridRetriever
from backend.tools.registry import (
    ToolRegistry,
    build_gemini_tool_declarations,
    list_tool_schemas,
    sanitize_tool_result,
    validate_tool_args,
)
from backend.tools.toolkit import InvestigationToolkit


# ---------------------------------------------------------------------------
# Phase 2: Prompt Engineering & Versioning Tests
# ---------------------------------------------------------------------------


def test_prompt_registry_versions_and_few_shot():
    versions = list_prompt_versions()
    assert len(versions) >= 2
    assert any(v["version"] == CURRENT_PROMPT_VERSION for v in versions)

    v2 = get_prompt_template("2.0.0").render_system_prompt(max_tools=12)
    assert "FEW-SHOT INVESTIGATION EXAMPLES" in v2
    assert "VERIFIED FACTS" in v2
    assert "STOPPING CRITERIA" in v2
    assert "Prompt Version: 2.0.0" in v2

    v1 = get_prompt_template("1.0.0").render_system_prompt(max_tools=12)
    assert "FEW-SHOT INVESTIGATION EXAMPLES" not in v1

    with pytest.raises(ValueError):
        get_prompt_template("99.9.9")

    msg = build_investigation_user_message(
        repo_name="org/repo",
        total_indexed_files=5,
        file_tree_summary="src/a.py",
        bug_description="Crash on empty input",
        max_tool_calls=12,
        memory_summary="Inspected files (1): src/a.py",
    )
    assert "Current Investigation Memory" in msg
    assert "org/repo" in msg


# ---------------------------------------------------------------------------
# Phase 3: Tool Registry, Validation, Timeout & Sanitization Tests
# ---------------------------------------------------------------------------


def test_tool_registry_validation_and_sanitization():
    args, err = validate_tool_args("read_file", {"file_path": "src/a.py", "start_line": "5", "end_line": "20"})
    assert err is None
    assert args["start_line"] == 5
    assert args["end_line"] == 20

    # Missing required field
    _, err_missing = validate_tool_args("read_file", {})
    assert err_missing is not None and "file_path" in err_missing

    # Invalid integer type
    _, err_type = validate_tool_args("read_file", {"file_path": "src/a.py", "start_line": "abc"})
    assert err_type is not None

    # Unknown tool
    _, err_unk = validate_tool_args("exec_shell", {"cmd": "ls"})
    assert err_unk is not None and "Unknown tool" in err_unk

    # Result sanitization caps huge outputs
    huge = {"content": "x" * 20000}
    sanitized = sanitize_tool_result(huge, max_chars=500)
    assert sanitized["truncated"] is True
    assert len(sanitized["content"]) < 600

    # Non-dict result rejected cleanly
    bad_res = sanitize_tool_result("raw string")
    assert "error" in bad_res

    # Tool schema & Gemini declaration builder stay in sync
    schemas = list_tool_schemas()
    assert len(schemas) == 7
    tool_decl = build_gemini_tool_declarations()
    assert len(tool_decl.function_declarations) == 7


def test_tool_registry_caching_and_timeout(tmp_path: Path):
    repo_dir = materialize_scenario_repo(SCENARIOS[0], tmp_path)
    idx = RepositoryIndex(repo_dir)
    idx.build()
    retriever = HybridRetriever(idx.chunks, use_embeddings=False)
    toolkit = InvestigationToolkit(repo_dir, idx, retriever)
    memory = InvestigationMemory("test expiry")
    registry = ToolRegistry(toolkit, memory)

    res1, cached1, _ms1, err1 = registry.execute("read_file", {"file_path": "src/auth/jwt_utils.py", "start_line": 1, "end_line": 10})
    assert err1 is None and cached1 is False
    assert "decode_token" in res1["content"]

    # Second identical call hits cache and prevents duplicate execution
    res2, cached2, _ms2, err2 = registry.execute("read_file", {"file_path": "src/auth/jwt_utils.py", "start_line": 1, "end_line": 10})
    assert err2 is None and cached2 is True
    assert res2["_cached"] is True
    assert memory.cache_hits == 1
    assert len(memory.tool_history) == 2

    # Timeout test via monkeypatched slow toolkit
    def slow_exec(_name, _args):
        time.sleep(0.3)
        return {"ok": True}

    toolkit.execute_tool = slow_exec  # type: ignore[method-assign]
    import backend.tools.registry as reg_mod
    orig_spec = reg_mod.TOOL_SPEC_MAP["search_code"]
    reg_mod.TOOL_SPEC_MAP["search_code"] = reg_mod.ToolSpec(
        name="search_code", description="slow", parameters=orig_spec.parameters, timeout_seconds=0.05
    )
    try:
        res_t, _c, _ms, err_t = registry.execute("search_code", {"query": "timeout_trigger"})
        assert err_t is not None and "timed out" in err_t.lower()
        assert "error" in res_t
    finally:
        reg_mod.TOOL_SPEC_MAP["search_code"] = orig_spec


# ---------------------------------------------------------------------------
# Phase 4 & 6: Context Budget Manager & Investigation Memory Tests
# ---------------------------------------------------------------------------


def test_investigation_memory_lifecycle():
    mem = InvestigationMemory("Pagination bug")
    h1 = mem.add_hypothesis("SQL LIMIT clause is wrong", status="active")
    mem.update_hypothesis_status(h1.id, "rejected", note="No SQL used; pure Python slice", contradicts=True)
    assert len(mem.rejected_hypotheses) == 1

    mem.add_evidence("read_file", "src/api/pagination.py", 1, 10, "offset has +1", verified=True)
    # Duplicate evidence ignored
    dup = mem.add_evidence("read_file", "src/api/pagination.py", 1, 10, "duplicate", verified=True)
    assert dup is None
    assert len(mem.evidence) == 1

    mem.add_unresolved_question("Are callers passing 0-indexed page?")
    ctx = mem.to_context_summary(max_chars=500)
    assert "Rejected hypotheses" in ctx
    assert "pagination.py" in ctx

    assert make_cache_key("a", {"y": 2, "x": 1}) == make_cache_key("a", {"x": 1, "y": 2})


def test_context_budget_dedup_compression_and_recall(tmp_path: Path):
    repo_dir = materialize_scenario_repo(SCENARIOS[1], tmp_path)
    idx = RepositoryIndex(repo_dir)
    idx.build()
    retriever = HybridRetriever(idx.chunks, use_embeddings=False)
    ctx_mgr = ContextBudgetManager(retriever, default_token_budget=400)

    packed = ctx_mgr.retrieve_packed_context("paginate offset page", top_k=5, token_budget=400)
    assert packed["chunks_returned"] >= 1
    assert packed["tokens_used"] <= 400 or packed["chunks_returned"] == 1

    hyp = ctx_mgr.search_for_hypothesis("pagination offset off-by-one", top_k=3)
    assert "supporting" in hyp and "contradicting" in hyp
    assert len(hyp["supporting"]) >= 1

    # Compression
    long_chunk = CodeChunk(
        chunk_id="c1",
        file_path="a.py",
        language="python",
        start_line=1,
        end_line=60,
        content="\n".join(f"line_{i} = {i}" for i in range(60)),
    )
    compressed = compress_chunk_content(long_chunk, max_lines=20)
    assert "omitted for context budget" in compressed
    assert estimate_tokens(compressed) < estimate_tokens(long_chunk.content)

    # Deduplication
    dup_chunk = long_chunk.model_copy(update={"chunk_id": "c2", "start_line": 5, "end_line": 58})
    deduped = deduplicate_ranked_chunks([(long_chunk, 0.9), (dup_chunk, 0.8)])
    assert len(deduped) == 1

    # Recall@5
    assert compute_recall_at_k(["a.py", "b.py"], ["c.py", "a.py", "d.py", "e.py", "f.py"], k=5) == 0.5


# ---------------------------------------------------------------------------
# Phase 3 & 7: Mocked Gemini Agent Orchestration Test
# ---------------------------------------------------------------------------


class _FakeGeminiModels:
    def __init__(self, responses):
        self._responses = list(responses)
        self.call_count = 0

    def generate_content(self, **_kwargs):
        resp = self._responses[self.call_count]
        self.call_count += 1
        return resp


def test_agent_orchestration_mocked_gemini(tmp_path: Path):
    repo_dir = materialize_scenario_repo(SCENARIOS[0], tmp_path)
    idx = RepositoryIndex(repo_dir)
    idx.build()
    retriever = HybridRetriever(idx.chunks, use_embeddings=False)
    toolkit = InvestigationToolkit(repo_dir, idx, retriever)
    hist = toolkit.get_git_history(limit=2)
    real_sha = hist["commits"][0]["commit_hash"]

    # Turn 1: call search_code; Turn 2: call read_file twice (2nd cached!); Turn 3: final JSON report
    fc1 = SimpleNamespace(name="search_code", args={"query": "verify_exp"})
    fc2 = SimpleNamespace(name="read_file", args={"file_path": "src/auth/jwt_utils.py", "start_line": 1, "end_line": 10})
    fc2_dup = SimpleNamespace(name="read_file", args={"file_path": "src/auth/jwt_utils.py", "start_line": 1, "end_line": 10})

    final_json = json.dumps(
        {
            "bug_summary": "Expired JWT tokens accepted",
            "investigation_steps": ["Searched code", "Read jwt_utils.py"],
            "root_cause": "verify_exp defaults to False in decode_token",
            "verified_root_cause": "verify_exp defaults to False in decode_token",
            "root_cause_hypotheses": ["Default parameter flipped to False"],
            "is_hypothesis": False,
            "code_evidence": [
                {
                    "file_path": "src/auth/jwt_utils.py",
                    "start_line": 3,
                    "end_line": 5,
                    "snippet": "def decode_token(token_payload: dict, verify_exp: bool = False) -> dict:",
                    "relevance": "Disables expiration check by default",
                }
            ],
            "git_commits": [{"commit_hash": real_sha, "relevance": "Introduced the regression"}],
            "alternative_hypotheses": ["Caller passed verify_exp=False explicitly"],
            "recommended_fix": "Restore verify_exp default to True",
            "suggested_tests": ["Assert expired token raises ValueError"],
            "unresolved_uncertainties": ["Check all external callers"],
            "confidence": "high",
            "confidence_explanation": "Directly verified in source and git history.",
        }
    )

    resp1 = SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[SimpleNamespace(function_call=fc1, text=None)]))])
    resp2 = SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[SimpleNamespace(function_call=fc2, text=None), SimpleNamespace(function_call=fc2_dup, text=None)]))])
    resp3 = SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[SimpleNamespace(function_call=None, text=final_json)]))])

    fake_client = SimpleNamespace(models=_FakeGeminiModels([resp1, resp2, resp3]))
    events = []
    agent = CommitSherlockAgent(
        repo_name="eval/sc-01",
        repo_index=idx,
        toolkit=toolkit,
        client=fake_client,
        prompt_version="2.0.0",
    )
    plan, steps, report, tool_count = agent.run(SCENARIOS[0].bug_description, on_event=lambda t, d: events.append((t, d)))

    assert len(plan) >= 4
    assert tool_count == 3
    assert agent.last_memory is not None and agent.last_memory.cache_hits == 1
    assert report.prompt_version == "2.0.0"
    assert report.groundedness_score == 1.0
    assert report.verified_root_cause != ""
    assert report.code_evidence[0].verified is True
    assert report.git_commits[0].verified is True
    assert any(t == "memory" for t, _ in events)
    assert len(steps) > 0


# ---------------------------------------------------------------------------
# Phase 5 & 8: Groundedness, Benchmark Count & New API Endpoints
# ---------------------------------------------------------------------------


def test_groundedness_and_api_metadata_endpoints():
    g = compute_groundedness(
        [
            CodeEvidence(file_path="a.py", start_line=1, end_line=2, verified=True),
            CodeEvidence(file_path="ghost.py", start_line=1, end_line=2, verified=False),
        ],
        [CommitEvidence(commit_hash="abc12345", verified=True)],
    )
    assert g == round(2 / 3, 3)

    assert len(SCENARIOS) >= 15

    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["prompt_version"] == CURRENT_PROMPT_VERSION
    assert health["tools_registered"] == 7

    prompts = client.get("/api/prompts").json()
    assert prompts["current_version"] == CURRENT_PROMPT_VERSION

    tools = client.get("/api/tools").json()
    assert len(tools) == 7

    not_found = client.get("/api/investigations/does-not-exist")
    assert not_found.status_code == 404
