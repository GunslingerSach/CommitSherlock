"""Google Gemini native function-calling agent with memory, registry, and versioned prompts."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional

from backend.agent.memory import InvestigationMemory
from backend.agent.prompts import (
    CURRENT_PROMPT_VERSION,
    build_investigation_user_message,
    get_prompt_template,
)
from backend.config import get_settings
from backend.models import (
    CodeEvidence,
    CommitEvidence,
    ConfidenceLevel,
    InvestigationReport,
    InvestigationStep,
)
from backend.repository.indexer import RepositoryIndex
from backend.tools.registry import ToolRegistry, build_gemini_tool_declarations
from backend.tools.toolkit import InvestigationToolkit

logger = logging.getLogger(__name__)

EventCallback = Callable[[str, Dict[str, Any]], None]


def _summarize_tool_result(tool_name: str, result: Dict[str, Any]) -> str:
    if "error" in result and result["error"]:
        return f"Error: {result['error']}"
    if tool_name == "search_code":
        return f"Found {result.get('total_matches', 0)} matches ({result.get('retrieval_mode', 'hybrid')})"
    if tool_name == "read_file":
        return (
            f"Read {result.get('file_path')} lines "
            f"{result.get('start_line')}-{result.get('end_line')} of {result.get('total_lines')}"
        )
    if tool_name == "search_symbol":
        return (
            f"{result.get('total_definitions', 0)} definitions, "
            f"{result.get('total_references', 0)} references"
        )
    if tool_name == "get_git_history":
        return f"Retrieved {result.get('count', 0)} commits"
    if tool_name == "get_commit_diff":
        return f"Diff for {result.get('short_hash')}: {len(result.get('files_changed', []))} files changed"
    if tool_name == "find_dependencies":
        return (
            f"{len(result.get('imports', []))} imports, "
            f"{len(result.get('dependents', []))} dependents"
        )
    if tool_name == "search_tests":
        return f"Found {len(result.get('matches', []))} matching test files"
    return "Completed"


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return None

    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def compute_groundedness(
    code_evidence: List[CodeEvidence],
    git_commits: List[CommitEvidence],
) -> float:
    """Compute groundedness as the fraction of cited items verified against the repository."""
    total = len(code_evidence) + len(git_commits)
    if total == 0:
        return 0.0
    verified = sum(1 for c in code_evidence if c.verified) + sum(1 for g in git_commits if g.verified)
    return round(verified / total, 3)


def _verify_and_build_report(
    parsed: Dict[str, Any],
    toolkit: InvestigationToolkit,
    memory: InvestigationMemory,
    bug_description: str,
    step_summaries: List[str],
    prompt_version: str,
) -> InvestigationReport:
    """Validate all LLM citations against real repository files and commits."""
    verified_code: List[CodeEvidence] = []
    for item in parsed.get("code_evidence", []) or []:
        if not isinstance(item, dict):
            continue
        fp = str(item.get("file_path", "")).strip()
        try:
            sl = max(1, int(item.get("start_line", 1) or 1))
            el = max(sl, int(item.get("end_line", sl) or sl))
        except (TypeError, ValueError):
            sl, el = 1, 1

        is_valid = toolkit.verify_citation(fp, sl, el)
        snippet = str(item.get("snippet", ""))
        if is_valid and not snippet.strip():
            read_res = toolkit.read_file(fp, sl, min(el, sl + 40))
            snippet = read_res.get("content", "")

        verified_code.append(
            CodeEvidence(
                file_path=fp,
                start_line=sl,
                end_line=el,
                snippet=snippet[:2500],
                relevance=str(item.get("relevance", "")),
                verified=is_valid,
            )
        )

    verified_commits: List[CommitEvidence] = []
    for item in parsed.get("git_commits", []) or []:
        if not isinstance(item, dict):
            continue
        ch = str(item.get("commit_hash", "")).strip()
        if not ch:
            continue
        is_valid = toolkit.verify_commit(ch)
        info = toolkit.verified_commits.get(ch, {})
        if not info and len(ch) >= 8:
            info = toolkit.verified_commits.get(ch[:8], {})
        verified_commits.append(
            CommitEvidence(
                commit_hash=info.get("commit_hash", ch),
                short_hash=info.get("short_hash", ch[:8]),
                author=info.get("author", str(item.get("author", ""))),
                date=info.get("date", str(item.get("date", ""))),
                message=info.get("message", str(item.get("message", ""))),
                relevance=str(item.get("relevance", "")),
                verified=is_valid,
            )
        )

    raw_conf = str(parsed.get("confidence", "medium")).lower().strip()
    if raw_conf not in ("high", "medium", "low"):
        raw_conf = "medium"

    has_verified_code = any(c.verified for c in verified_code)
    if verified_code and not has_verified_code:
        raw_conf = "low"

    is_hyp = bool(parsed.get("is_hypothesis", True))
    if not has_verified_code:
        # Never present an unverified explanation as a confirmed root cause
        is_hyp = True

    root_cause_text = str(
        parsed.get("root_cause") or "Insufficient verified evidence to determine root cause."
    )
    verified_rc = str(parsed.get("verified_root_cause") or "").strip()
    if is_hyp:
        verified_rc = ""
    elif not verified_rc and has_verified_code:
        verified_rc = root_cause_text

    hypotheses = [str(h) for h in (parsed.get("root_cause_hypotheses") or [])]
    if not hypotheses and is_hyp:
        hypotheses = [root_cause_text]
    for h in hypotheses:
        memory.add_hypothesis(h, status="supported" if has_verified_code and not is_hyp else "active")

    alt_hyps = [str(h) for h in (parsed.get("alternative_hypotheses") or [])]
    unresolved = [str(u) for u in (parsed.get("unresolved_uncertainties") or [])]
    for u in unresolved:
        memory.add_unresolved_question(u)

    tools_used = list(dict.fromkeys(t.tool_name for t in memory.tool_history))
    groundedness = compute_groundedness(verified_code, verified_commits)

    return InvestigationReport(
        bug_summary=str(parsed.get("bug_summary") or bug_description[:300]),
        investigation_steps=[str(s) for s in (parsed.get("investigation_steps") or step_summaries)],
        root_cause=root_cause_text,
        verified_root_cause=verified_rc,
        root_cause_hypotheses=hypotheses,
        is_hypothesis=is_hyp,
        code_evidence=verified_code,
        git_commits=verified_commits,
        alternative_hypotheses=alt_hyps,
        recommended_fix=str(parsed.get("recommended_fix") or "Further targeted debugging is recommended."),
        suggested_tests=[str(t) for t in (parsed.get("suggested_tests") or [])],
        unresolved_uncertainties=unresolved,
        confidence=ConfidenceLevel(raw_conf),
        confidence_explanation=str(parsed.get("confidence_explanation") or ""),
        prompt_version=prompt_version,
        tools_used=tools_used,
        files_inspected=sorted(toolkit.files_inspected),
        groundedness_score=groundedness,
    )


def _call_gemini_with_retry(client, model: str, contents, config, max_retries: int = 3):
    """Call Gemini generate_content with exponential backoff for transient rate limits."""
    delay = 2.0
    last_exc = None
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            last_exc = exc
            msg = str(exc).lower()
            is_transient = any(k in msg for k in ("429", "rate", "quota", "503", "unavailable", "deadline"))
            if is_transient and attempt < max_retries - 1:
                logger.warning(
                    "Transient Gemini error (attempt %d/%d): %s. Retrying in %.1fs",
                    attempt + 1,
                    max_retries,
                    exc,
                    delay,
                )
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise last_exc  # pragma: no cover


class CommitSherlockAgent:
    """Autonomous multi-step debugging agent backed by Gemini function calling."""

    def __init__(
        self,
        repo_name: str,
        repo_index: RepositoryIndex,
        toolkit: InvestigationToolkit,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        max_tool_calls: Optional[int] = None,
        prompt_version: Optional[str] = None,
        client: Any = None,
    ):
        settings = get_settings()
        self.repo_name = repo_name
        self.repo_index = repo_index
        self.toolkit = toolkit
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model_name = model_name or settings.gemini_model
        self.max_tool_calls = max_tool_calls or settings.max_tool_calls
        self.prompt_template = get_prompt_template(prompt_version or CURRENT_PROMPT_VERSION)
        self.prompt_version = self.prompt_template.version
        self._injected_client = client
        self.last_memory: Optional[InvestigationMemory] = None

    def run(
        self,
        bug_description: str,
        on_event: Optional[EventCallback] = None,
    ) -> tuple[List[str], List[InvestigationStep], InvestigationReport, int]:
        """Run full investigation loop and return (plan, steps, report, tool_call_count)."""
        if self._injected_client is None:
            if not self.api_key or self.api_key.strip() in ("", "your_gemini_api_key_here"):
                raise RuntimeError(
                    "GEMINI_API_KEY is not configured. Set a valid Gemini API key in key.env or .env to run live AI investigations."
                )

        from google import genai
        from google.genai import types

        client = self._injected_client or genai.Client(api_key=self.api_key)
        gemini_tools = build_gemini_tool_declarations()

        memory = InvestigationMemory(problem_statement=bug_description)
        self.last_memory = memory
        registry = ToolRegistry(toolkit=self.toolkit, memory=memory)

        steps: List[InvestigationStep] = []
        step_counter = 0

        def emit(event_type: str, data: Dict[str, Any]) -> None:
            if on_event:
                try:
                    on_event(event_type, data)
                except Exception as exc:
                    logger.debug("Event callback failed: %s", exc)

        def add_step(
            stype: str,
            title: str,
            tool_name: Optional[str] = None,
            tool_args: Optional[Dict[str, Any]] = None,
            tool_result_summary: Optional[str] = None,
            tool_result: Optional[Any] = None,
        ) -> InvestigationStep:
            nonlocal step_counter
            step_counter += 1
            step = InvestigationStep(
                step_number=step_counter,
                type=stype,
                title=title,
                tool_name=tool_name,
                tool_args=tool_args,
                tool_result_summary=tool_result_summary,
                tool_result=tool_result,
            )
            steps.append(step)
            emit("step", step.model_dump())
            return step

        # Structured initial investigation plan
        file_tree = self.repo_index.get_file_tree_summary(max_entries=100)
        plan = [
            "Search the repository using hybrid semantic + keyword retrieval for code relevant to the bug.",
            "Read suspicious source files and verify exact line numbers before forming conclusions.",
            "Trace symbols, callers, and dependencies to test and revise hypotheses.",
            "Inspect recent Git commit history and diffs for potentially introducing changes.",
            "Locate relevant test cases to verify expected behavior and coverage gaps.",
            "Synthesize a grounded report separating verified facts, hypotheses, and recommendations.",
        ]
        memory.set_plan(plan)
        memory.add_hypothesis(f"Initial inquiry: code handling '{bug_description[:120]}' contains the defect.", status="active")

        add_step("plan", f"Created investigation plan (prompt v{self.prompt_version})", tool_result=plan)
        emit("plan", {"plan": plan, "prompt_version": self.prompt_version})
        emit("memory", memory.to_dict())

        system_prompt = self.prompt_template.render_system_prompt(max_tools=self.max_tool_calls)
        initial_user_message = build_investigation_user_message(
            repo_name=self.repo_name,
            total_indexed_files=len(self.repo_index.files),
            file_tree_summary=file_tree,
            bug_description=bug_description,
            max_tool_calls=self.max_tool_calls,
            memory_summary=memory.to_context_summary(max_chars=800),
        )

        contents: List[types.Content] = [
            types.Content(role="user", parts=[types.Part.from_text(text=initial_user_message)])
        ]

        tool_call_count = 0
        final_text = ""
        step_summaries: List[str] = []

        config_with_tools = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=[gemini_tools],
            temperature=0.1,
        )

        max_turns = self.max_tool_calls + 3
        for _turn in range(max_turns):
            remaining = self.max_tool_calls - tool_call_count
            if remaining <= 0:
                break

            response = _call_gemini_with_retry(
                client=client,
                model=self.model_name,
                contents=contents,
                config=config_with_tools,
            )

            candidate = response.candidates[0] if response.candidates else None
            if not candidate or not candidate.content:
                break

            contents.append(candidate.content)

            function_calls = []
            text_parts = []
            for part in candidate.content.parts or []:
                if getattr(part, "function_call", None):
                    function_calls.append(part.function_call)
                elif getattr(part, "text", None):
                    text_parts.append(part.text)

            if not function_calls:
                final_text = "\n".join(text_parts).strip()
                break

            response_parts: List[types.Part] = []
            for fc in function_calls:
                if tool_call_count >= self.max_tool_calls:
                    response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"error": "Tool call budget reached. Please synthesize the final JSON report now."},
                        )
                    )
                    continue

                tool_call_count += 1
                args_dict = dict(fc.args) if fc.args else {}
                add_step(
                    "tool_call",
                    f"Calling {fc.name}",
                    tool_name=fc.name,
                    tool_args=args_dict,
                )

                result, was_cached, duration_ms, error_msg = registry.execute(
                    tool_name=fc.name,
                    raw_args=args_dict,
                    summarizer=_summarize_tool_result,
                )
                summary = _summarize_tool_result(fc.name, result)
                if was_cached:
                    summary = f"[CACHED] {summary}"
                logger.info(
                    "Tool %s executed in %.1fms (cached=%s, error=%s)",
                    fc.name,
                    duration_ms,
                    was_cached,
                    bool(error_msg),
                )
                step_summaries.append(f"{fc.name}({json.dumps(args_dict)}) -> {summary}")

                add_step(
                    "tool_result",
                    summary,
                    tool_name=fc.name,
                    tool_args=args_dict,
                    tool_result_summary=summary,
                    tool_result=result,
                )
                emit("files", {"files_inspected": sorted(self.toolkit.files_inspected)})
                emit("memory", memory.to_dict())

                response_parts.append(
                    types.Part.from_function_response(
                        name=fc.name,
                        response=result,
                    )
                )

            contents.append(types.Content(role="user", parts=response_parts))

        # Request structured synthesis if needed
        parsed = _extract_json_object(final_text)
        if parsed is None:
            add_step("synthesis", "Synthesizing final evidence-backed investigation report")
            mem_ctx = memory.to_context_summary(max_chars=1600)
            synth_prompt = (
                "Investigation tool budget is complete or tool calls finished.\n"
                f"Compressed Investigation Memory:\n{mem_ctx}\n\n"
                "Using ONLY verified tool outputs from this session, output the final JSON report matching the schema. "
                "Do not invent any file paths, line numbers, or commit hashes. Output ONLY valid JSON."
            )
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=synth_prompt)]))
            synth_config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
                response_mime_type="application/json",
            )
            synth_response = _call_gemini_with_retry(
                client=client,
                model=self.model_name,
                contents=contents,
                config=synth_config,
            )
            final_text = (synth_response.text or "").strip()
            parsed = _extract_json_object(final_text)

        if parsed is None:
            report = InvestigationReport(
                bug_summary=bug_description[:300],
                investigation_steps=step_summaries,
                root_cause=final_text[:2000] if final_text else "Agent could not produce a structured root-cause report.",
                verified_root_cause="",
                root_cause_hypotheses=[final_text[:400]] if final_text else [],
                is_hypothesis=True,
                code_evidence=[],
                git_commits=[],
                alternative_hypotheses=[],
                recommended_fix="Review the raw investigation steps and re-run with a more specific bug description.",
                suggested_tests=[],
                unresolved_uncertainties=["Structured JSON report parsing failed; findings are unverified."],
                confidence=ConfidenceLevel.LOW,
                confidence_explanation="Structured JSON report parsing failed; findings are unverified.",
                prompt_version=self.prompt_version,
                tools_used=list(dict.fromkeys(t.tool_name for t in memory.tool_history)),
                files_inspected=sorted(self.toolkit.files_inspected),
                groundedness_score=0.0,
            )
        else:
            report = _verify_and_build_report(
                parsed=parsed,
                toolkit=self.toolkit,
                memory=memory,
                bug_description=bug_description,
                step_summaries=step_summaries,
                prompt_version=self.prompt_version,
            )

        emit("memory", memory.to_dict())
        add_step("synthesis", f"Report finalized (confidence: {report.confidence.value}, groundedness: {report.groundedness_score:.0%})")
        return plan, steps, report, tool_call_count
