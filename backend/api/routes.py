"""REST and SSE API routes for CommitSherlock."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.agent.investigator import CommitSherlockAgent
from backend.agent.prompts import CURRENT_PROMPT_VERSION, list_prompt_versions
from backend.api.events import broker
from backend.tools.registry import list_tool_schemas
from backend.config import get_settings
from backend.database.db import (
    delete_investigation,
    get_investigation,
    get_latest_evaluation_run,
    list_evaluation_runs,
    list_investigations,
    save_investigation,
)
from backend.evaluation.runner import run_evaluation_suite
from backend.evaluation.scenarios import SCENARIOS
from backend.models import (
    EvaluationRunSummary,
    InvestigationRecord,
    InvestigationRequest,
    InvestigationStatus,
    InvestigationStep,
    utc_now_iso,
)
from backend.repository.cloner import RepoValidationError, cleanup_directory, clone_repository, validate_github_url
from backend.repository.indexer import RepositoryIndex
from backend.retrieval.hybrid_retriever import HybridRetriever
from backend.tools.toolkit import InvestigationToolkit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


class RunEvaluationRequest(BaseModel):
    mode: str = "retrieval_only"  # "retrieval_only" | "agent"
    use_embeddings: bool = True


def _run_investigation_worker(investigation_id: str, repo_url: str, bug_description: str) -> None:
    """Background worker executing the full clone -> index -> investigate -> cleanup pipeline."""
    record = get_investigation(investigation_id)
    if not record:
        return

    settings = get_settings()
    cloned_path = None

    def set_status(status: InvestigationStatus, message: str = "") -> None:
        record.status = status
        save_investigation(record)
        broker.publish(
            investigation_id,
            "status",
            {"status": status.value, "message": message, "updated_at": record.updated_at},
        )

    try:
        # Step 1: Clone repository into temporary directory
        set_status(InvestigationStatus.CLONING, f"Cloning {repo_url}...")
        cloned_path, repo_display_name = clone_repository(repo_url)
        record.repo_name = repo_display_name
        save_investigation(record)

        # Step 2: Index files and build hybrid retriever (FAISS + BM25)
        set_status(InvestigationStatus.INDEXING, "Filtering files, extracting symbols, and indexing code chunks...")
        repo_index = RepositoryIndex(cloned_path)
        repo_index.build()
        record.indexed_files_count = len(repo_index.files)
        record.indexed_chunks_count = len(repo_index.chunks)
        save_investigation(record)

        if len(repo_index.files) == 0:
            raise RuntimeError("No supported source files were found in this repository.")

        retriever = HybridRetriever(repo_index.chunks, use_embeddings=True)
        toolkit = InvestigationToolkit(cloned_path, repo_index, retriever)

        broker.publish(
            investigation_id,
            "indexed",
            {
                "indexed_files_count": record.indexed_files_count,
                "indexed_chunks_count": record.indexed_chunks_count,
                "vector_index_ready": retriever.has_vector_index,
            },
        )

        # Step 3: Run autonomous Gemini investigation agent
        set_status(InvestigationStatus.INVESTIGATING, "Gemini agent is investigating the codebase...")
        agent = CommitSherlockAgent(
            repo_name=repo_display_name,
            repo_index=repo_index,
            toolkit=toolkit,
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            max_tool_calls=settings.max_tool_calls,
        )

        def on_event(event_type: str, data: Dict[str, Any]) -> None:
            if event_type == "plan":
                record.plan = data.get("plan", [])
            elif event_type == "step":
                try:
                    step = InvestigationStep.model_validate(data)
                    record.steps.append(step)
                    if step.type == "tool_call":
                        record.tool_call_count += 1
                    if step.type == "synthesis":
                        record.status = InvestigationStatus.SYNTHESIZING
                except Exception:
                    pass
            elif event_type == "files":
                record.files_inspected = data.get("files_inspected", [])
            elif event_type == "memory":
                record.memory_state = data
                record.tool_cache_hits = int(data.get("cache_hits", 0) or 0)
            save_investigation(record)
            broker.publish(investigation_id, event_type, data)

        plan, steps, report, tool_count = agent.run(bug_description, on_event=on_event)

        record.plan = plan
        record.steps = steps
        record.files_inspected = sorted(toolkit.files_inspected)
        record.report = report
        record.tool_call_count = tool_count
        record.prompt_version = agent.prompt_version
        if agent.last_memory:
            record.memory_state = agent.last_memory.to_dict()
            record.tool_cache_hits = agent.last_memory.cache_hits
        record.status = InvestigationStatus.COMPLETED
        record.completed_at = utc_now_iso()
        save_investigation(record)

        broker.publish(investigation_id, "report", report.model_dump())
        broker.publish(investigation_id, "status", {"status": InvestigationStatus.COMPLETED.value})
        broker.publish(investigation_id, "done", {"id": investigation_id, "status": "completed"})

    except Exception as exc:
        logger.exception("Investigation %s failed", investigation_id)
        record.status = InvestigationStatus.FAILED
        record.error_message = str(exc)
        record.completed_at = utc_now_iso()
        record.steps.append(
            InvestigationStep(
                step_number=len(record.steps) + 1,
                type="error",
                title=f"Investigation failed: {str(exc)[:200]}",
            )
        )
        save_investigation(record)
        broker.publish(investigation_id, "error", {"message": str(exc)})
        broker.publish(investigation_id, "status", {"status": InvestigationStatus.FAILED.value})
        broker.publish(investigation_id, "done", {"id": investigation_id, "status": "failed"})
    finally:
        cleanup_directory(cloned_path)


@router.get("/health")
def health_check() -> Dict[str, Any]:
    settings = get_settings()
    key_configured = bool(
        settings.gemini_api_key and settings.gemini_api_key.strip() not in ("", "your_gemini_api_key_here")
    )
    return {
        "status": "ok",
        "service": "CommitSherlock",
        "gemini_model": settings.gemini_model,
        "gemini_api_key_configured": key_configured,
        "max_tool_calls": settings.max_tool_calls,
        "embedding_model": settings.embedding_model,
        "prompt_version": CURRENT_PROMPT_VERSION,
        "tools_registered": len(list_tool_schemas()),
    }


@router.get("/prompts")
def get_prompts() -> Dict[str, Any]:
    return {
        "current_version": CURRENT_PROMPT_VERSION,
        "versions": list_prompt_versions(),
    }


@router.get("/tools")
def get_tools() -> List[Dict[str, Any]]:
    return list_tool_schemas()


@router.post("/investigations", response_model=InvestigationRecord)
def create_investigation(payload: InvestigationRequest) -> InvestigationRecord:
    try:
        normalized_url, owner, repo = validate_github_url(payload.repo_url)
    except RepoValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    settings = get_settings()
    inv_id = str(uuid.uuid4())[:12]
    record = InvestigationRecord(
        id=inv_id,
        repo_url=normalized_url,
        repo_name=f"{owner}/{repo}",
        bug_description=payload.bug_description.strip(),
        status=InvestigationStatus.PENDING,
        max_tool_calls=settings.max_tool_calls,
    )
    save_investigation(record)

    worker = threading.Thread(
        target=_run_investigation_worker,
        args=(inv_id, normalized_url, payload.bug_description.strip()),
        daemon=True,
    )
    worker.start()
    return record


@router.get("/investigations", response_model=List[InvestigationRecord])
def get_investigations(limit: int = Query(default=30, ge=1, le=100)) -> List[InvestigationRecord]:
    return list_investigations(limit=limit)


@router.get("/investigations/{investigation_id}", response_model=InvestigationRecord)
def get_investigation_by_id(investigation_id: str) -> InvestigationRecord:
    record = get_investigation(investigation_id)
    if not record:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    return record


@router.delete("/investigations/{investigation_id}")
def remove_investigation(investigation_id: str) -> Dict[str, Any]:
    deleted = delete_investigation(investigation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    return {"deleted": True, "id": investigation_id}


@router.get("/investigations/{investigation_id}/stream")
async def stream_investigation(investigation_id: str):
    record = get_investigation(investigation_id)
    if not record:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    async def event_generator():
        loop = asyncio.get_running_loop()
        history, queue = broker.subscribe(investigation_id, loop)
        try:
            # Send full initial snapshot so reconnecting clients stay in sync
            yield broker.format_sse("snapshot", record.model_dump())

            if record.status in (InvestigationStatus.COMPLETED, InvestigationStatus.FAILED):
                yield broker.format_sse("done", {"id": investigation_id, "status": record.status.value})
                return

            # Replay any buffered events not yet reflected
            for evt in history:
                yield broker.format_sse(evt["type"], evt["data"])
                if evt["type"] == "done":
                    return

            # Stream live updates with keepalive comments
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield broker.format_sse(evt["type"], evt["data"])
                    if evt["type"] == "done":
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            broker.unsubscribe(investigation_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/evaluation/scenarios")
def get_evaluation_scenarios() -> List[Dict[str, Any]]:
    return [
        {
            "id": s.id,
            "title": s.title,
            "bug_description": s.bug_description,
            "expected_files": s.expected_files,
            "expected_root_cause_keywords": s.expected_root_cause_keywords,
            "expected_tools": s.expected_tools,
            "expected_outcome": s.expected_outcome,
            "tags": s.tags,
        }
        for s in SCENARIOS
    ]


@router.get("/evaluation/latest", response_model=Optional[EvaluationRunSummary])
def get_latest_evaluation() -> Optional[EvaluationRunSummary]:
    return get_latest_evaluation_run()


@router.get("/evaluation/runs", response_model=List[EvaluationRunSummary])
def get_evaluation_runs(limit: int = Query(default=10, ge=1, le=50)) -> List[EvaluationRunSummary]:
    return list_evaluation_runs(limit=limit)


@router.post("/evaluation/run", response_model=EvaluationRunSummary)
def trigger_evaluation_run(payload: RunEvaluationRequest) -> EvaluationRunSummary:
    mode = payload.mode if payload.mode in ("retrieval_only", "agent") else "retrieval_only"
    if mode == "agent":
        settings = get_settings()
        if not settings.gemini_api_key or settings.gemini_api_key.strip() in ("", "your_gemini_api_key_here"):
            raise HTTPException(
                status_code=400,
                detail="GEMINI_API_KEY is required to run agent-mode evaluations. Use retrieval_only mode otherwise.",
            )
    return run_evaluation_suite(mode=mode, use_embeddings=payload.use_embeddings, persist=True)
