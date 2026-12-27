"""Actual execution runner for the CommitSherlock 16-scenario evaluation suite."""

from __future__ import annotations

import logging
import tempfile
import time
import uuid
from pathlib import Path
from typing import List

from backend.agent.investigator import CommitSherlockAgent, compute_groundedness
from backend.agent.prompts import CURRENT_PROMPT_VERSION
from backend.config import get_settings
from backend.database.db import save_evaluation_run
from backend.evaluation.scenarios import SCENARIOS, DebugScenario, materialize_scenario_repo
from backend.models import EvaluationRunSummary, ScenarioEvaluationResult
from backend.repository.cloner import cleanup_directory
from backend.repository.indexer import RepositoryIndex
from backend.retrieval.context_manager import compute_recall_at_k
from backend.retrieval.hybrid_retriever import HybridRetriever
from backend.tools.toolkit import InvestigationToolkit

logger = logging.getLogger(__name__)


def _keyword_score(text: str, keywords: List[str]) -> float:
    if not keywords:
        return 1.0
    text_low = (text or "").lower()
    hits = sum(1 for kw in keywords if kw.lower() in text_low)
    return hits / len(keywords)


def _tool_selection_accuracy(expected_tools: List[str], tools_called: List[str]) -> float:
    if not expected_tools:
        return 1.0
    called_set = set(tools_called)
    hits = sum(1 for t in expected_tools if t in called_set)
    return round(hits / len(expected_tools), 3)


def _save_json_artifact(summary: EvaluationRunSummary) -> Path:
    """Persist evaluation run in machine-readable JSON format under data/eval_results/."""
    out_dir = Path("data") / "eval_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    run_path = out_dir / f"{summary.id}.json"
    latest_path = out_dir / "latest.json"
    payload = summary.model_dump_json(indent=2)
    run_path.write_text(payload, encoding="utf-8")
    latest_path.write_text(payload, encoding="utf-8")
    return run_path


def evaluate_scenario(
    scenario: DebugScenario,
    use_agent: bool = False,
    use_embeddings: bool = True,
) -> ScenarioEvaluationResult:
    """Run a single real benchmark scenario and compute honest automated metrics."""
    start_time = time.perf_counter()
    tmp_root = Path(tempfile.mkdtemp(prefix=f"cs_eval_{scenario.id}_"))
    mode = "agent" if use_agent else "retrieval_only"

    try:
        repo_dir = materialize_scenario_repo(scenario, tmp_root)
        repo_index = RepositoryIndex(repo_dir)
        repo_index.build()

        retriever = HybridRetriever(repo_index.chunks, use_embeddings=use_embeddings)
        toolkit = InvestigationToolkit(repo_dir, repo_index, retriever)

        if use_agent:
            settings = get_settings()
            agent = CommitSherlockAgent(
                repo_name=f"eval/{scenario.id}",
                repo_index=repo_index,
                toolkit=toolkit,
                api_key=settings.gemini_api_key,
                max_tool_calls=min(8, settings.max_tool_calls),
            )
            _plan, _steps, report, tool_count = agent.run(scenario.bug_description)

            ranked_files = [c.file_path for c in report.code_evidence] + sorted(toolkit.files_inspected)
            identified_files = list(dict.fromkeys(ranked_files))
            expected_set = set(scenario.expected_files)
            matched_files = expected_set & set(identified_files)
            file_hit = len(matched_files) > 0
            file_recall = len(matched_files) / max(1, len(expected_set))
            recall_at_5 = compute_recall_at_k(scenario.expected_files, ranked_files, k=5)

            total_cites = len(report.code_evidence)
            valid_cites = sum(1 for c in report.code_evidence if c.verified)
            relevant_cites = sum(1 for c in report.code_evidence if c.file_path in expected_set)
            retrieval_relevance = relevant_cites / max(1, total_cites) if total_cites else 0.0

            rc_score = _keyword_score(report.root_cause, scenario.expected_root_cause_keywords)
            rc_match = rc_score >= 0.5 and file_hit
            citation_validity = valid_cites / max(1, total_cites) if total_cites else 0.0
            groundedness = compute_groundedness(report.code_evidence, report.git_commits)
            unsupported_claims = total_cites - valid_cites
            unsupported_rate = unsupported_claims / max(1, total_cites) if total_cites else 0.0
            tools_called = report.tools_used
            tool_acc = _tool_selection_accuracy(scenario.expected_tools, tools_called)
            passed = file_hit and rc_match and citation_validity >= 0.8
            notes = report.root_cause[:180]
        else:
            # Deterministic retrieval + read_file + git history/diff pipeline benchmark
            tools_called: List[str] = ["search_code"]
            search_res = toolkit.search_code(scenario.bug_description)
            matches = search_res.get("matches", [])
            ranked_files = [m["file_path"] for m in matches]
            identified_files = list(dict.fromkeys(ranked_files))

            expected_set = set(scenario.expected_files)
            matched_files = expected_set & set(identified_files)
            file_hit = len(matched_files) > 0
            file_recall = len(matched_files) / max(1, len(expected_set))
            recall_at_5 = compute_recall_at_k(scenario.expected_files, ranked_files, k=5)

            total_cites = len(matches)
            valid_cites = sum(
                1
                for m in matches
                if toolkit.verify_citation(m["file_path"], m["start_line"], m["end_line"])
            )
            relevant_cites = sum(1 for m in matches if m["file_path"] in expected_set)
            retrieval_relevance = relevant_cites / max(1, total_cites) if total_cites else 0.0

            evidence_blob = "\n".join(m.get("snippet", "") for m in matches)
            tool_count = 1

            # Read top matched file directly to verify end-to-end citation flow
            if identified_files:
                tools_called.append("read_file")
                toolkit.read_file(identified_files[0], 1, 80)
                tool_count += 1

            tools_called.append("get_git_history")
            hist = toolkit.get_git_history(limit=2)
            tool_count += 1
            commits = hist.get("commits", [])
            if commits:
                tools_called.append("get_commit_diff")
                diff_res = toolkit.get_commit_diff(commits[0]["commit_hash"])
                evidence_blob += "\n" + diff_res.get("diff", "")
                tool_count += 1

            rc_score = _keyword_score(evidence_blob, scenario.expected_root_cause_keywords)
            rc_match = file_hit and rc_score >= 0.5
            citation_validity = valid_cites / max(1, total_cites) if total_cites else 0.0
            groundedness = citation_validity
            unsupported_claims = total_cites - valid_cites
            unsupported_rate = unsupported_claims / max(1, total_cites) if total_cites else 0.0
            tool_acc = _tool_selection_accuracy(scenario.expected_tools, tools_called)
            passed = file_hit and rc_match and citation_validity == 1.0
            notes = (
                f"Retrieved via {search_res.get('retrieval_mode', 'bm25')}; "
                f"top file: {identified_files[0] if identified_files else 'none'}"
            )

        elapsed = time.perf_counter() - start_time
        return ScenarioEvaluationResult(
            scenario_id=scenario.id,
            title=scenario.title,
            repo_path_or_url=f"synthetic-git://{scenario.id}",
            expected_files=scenario.expected_files,
            identified_files=identified_files[:6],
            file_hit=file_hit,
            file_recall=round(file_recall, 3),
            recall_at_5=recall_at_5,
            retrieval_relevance=round(retrieval_relevance, 3),
            root_cause_match=rc_match,
            root_cause_score=round(rc_score, 3),
            groundedness=groundedness,
            tool_selection_accuracy=tool_acc,
            tool_calls_used=tool_count,
            expected_tools=scenario.expected_tools,
            tools_called=tools_called,
            total_citations=total_cites,
            valid_citations=valid_cites,
            citation_validity=round(citation_validity, 3),
            unsupported_claims=unsupported_claims,
            unsupported_claim_rate=round(unsupported_rate, 3),
            passed=passed,
            duration_seconds=round(elapsed, 3),
            notes=notes,
            mode=mode,
            human_review_status="pending_review",
        )
    except Exception as exc:
        elapsed = time.perf_counter() - start_time
        logger.exception("Evaluation scenario %s failed", scenario.id)
        return ScenarioEvaluationResult(
            scenario_id=scenario.id,
            title=scenario.title,
            repo_path_or_url=f"synthetic-git://{scenario.id}",
            expected_files=scenario.expected_files,
            identified_files=[],
            file_hit=False,
            file_recall=0.0,
            recall_at_5=0.0,
            retrieval_relevance=0.0,
            root_cause_match=False,
            root_cause_score=0.0,
            groundedness=0.0,
            tool_selection_accuracy=0.0,
            tool_calls_used=0,
            expected_tools=scenario.expected_tools,
            tools_called=[],
            total_citations=0,
            valid_citations=0,
            citation_validity=0.0,
            unsupported_claims=0,
            unsupported_claim_rate=0.0,
            passed=False,
            duration_seconds=round(elapsed, 3),
            mode=mode,
            human_review_status="pending_review",
            error=str(exc),
        )
    finally:
        cleanup_directory(tmp_root)


def run_evaluation_suite(
    mode: str = "retrieval_only",
    use_embeddings: bool = True,
    persist: bool = True,
) -> EvaluationRunSummary:
    """Run all benchmark scenarios and persist metrics to SQLite and JSON."""
    use_agent = mode == "agent"
    results: List[ScenarioEvaluationResult] = []
    for scenario in SCENARIOS:
        res = evaluate_scenario(scenario, use_agent=use_agent, use_embeddings=use_embeddings)
        results.append(res)

    n = max(1, len(results))
    passed_count = sum(1 for r in results if r.passed)
    summary = EvaluationRunSummary(
        id=str(uuid.uuid4())[:12],
        mode=mode,
        prompt_version=CURRENT_PROMPT_VERSION,
        scenarios_tested=len(results),
        passed_scenarios=passed_count,
        failed_scenarios=len(results) - passed_count,
        root_cause_accuracy=round(sum(1 for r in results if r.root_cause_match) / n, 3),
        file_identification_accuracy=round(sum(1 for r in results if r.file_hit) / n, 3),
        recall_at_5=round(sum(r.recall_at_5 for r in results) / n, 3),
        retrieval_relevance=round(sum(r.retrieval_relevance for r in results) / n, 3),
        citation_validity=round(sum(r.citation_validity for r in results) / n, 3),
        groundedness=round(sum(r.groundedness for r in results) / n, 3),
        tool_selection_accuracy=round(sum(r.tool_selection_accuracy for r in results) / n, 3),
        unsupported_claim_rate=round(sum(r.unsupported_claim_rate for r in results) / n, 3),
        avg_tool_calls=round(sum(r.tool_calls_used for r in results) / n, 2),
        avg_investigation_time=round(sum(r.duration_seconds for r in results) / n, 3),
        results=results,
    )
    if persist:
        save_evaluation_run(summary)
        try:
            _save_json_artifact(summary)
        except OSError as exc:
            logger.warning("Failed to save JSON eval artifact: %s", exc)
    return summary
