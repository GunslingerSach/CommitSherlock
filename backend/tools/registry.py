"""Formal tool registry with parameter validation, timeouts, caching, and error recovery."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.agent.memory import InvestigationMemory, make_cache_key
from backend.tools.toolkit import InvestigationToolkit

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolParamSpec:
    name: str
    param_type: str  # "string" | "integer"
    description: str
    required: bool = False
    default: Any = None
    min_value: Optional[int] = None
    max_value: Optional[int] = None
    max_length: Optional[int] = 400


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: List[ToolParamSpec] = field(default_factory=list)
    read_only: bool = True
    timeout_seconds: float = 15.0


TOOL_SPECS: List[ToolSpec] = [
    ToolSpec(
        name="search_code",
        description="Search repository source code using hybrid semantic (FAISS) and keyword (BM25) search.",
        parameters=[
            ToolParamSpec("query", "string", "Natural language description or code keywords to search for.", required=True, max_length=300),
            ToolParamSpec("file_pattern", "string", "Optional filename substring or glob pattern (e.g. '*.py' or 'auth').", default=""),
        ],
        timeout_seconds=15.0,
    ),
    ToolSpec(
        name="read_file",
        description="Read specific numbered lines from a file inside the repository.",
        parameters=[
            ToolParamSpec("file_path", "string", "Relative POSIX path to the file inside the repository.", required=True, max_length=300),
            ToolParamSpec("start_line", "integer", "1-indexed starting line number.", default=1, min_value=1, max_value=100000),
            ToolParamSpec("end_line", "integer", "1-indexed ending line number (max 220 lines per call).", default=150, min_value=1, max_value=100000),
        ],
        timeout_seconds=10.0,
    ),
    ToolSpec(
        name="search_symbol",
        description="Find definitions and references for a function, class, method, or identifier.",
        parameters=[
            ToolParamSpec("symbol_name", "string", "Exact identifier name to search for.", required=True, max_length=150),
        ],
        timeout_seconds=12.0,
    ),
    ToolSpec(
        name="get_git_history",
        description="Retrieve recent Git commit history for the repository or a specific file.",
        parameters=[
            ToolParamSpec("file_path", "string", "Optional relative file path to filter commit history.", default=""),
            ToolParamSpec("limit", "integer", "Maximum number of commits to return (1-25).", default=10, min_value=1, max_value=25),
        ],
        timeout_seconds=12.0,
    ),
    ToolSpec(
        name="get_commit_diff",
        description="Inspect the unified diff and changed files introduced by a specific Git commit.",
        parameters=[
            ToolParamSpec("commit_hash", "string", "Commit SHA hash returned by get_git_history.", required=True, max_length=64),
        ],
        timeout_seconds=12.0,
    ),
    ToolSpec(
        name="find_dependencies",
        description="Identify imports made by a file and other repository files that depend on it.",
        parameters=[
            ToolParamSpec("file_path", "string", "Relative POSIX path to the file.", required=True, max_length=300),
        ],
        timeout_seconds=12.0,
    ),
    ToolSpec(
        name="search_tests",
        description="Find relevant test files and test cases matching a query.",
        parameters=[
            ToolParamSpec("query", "string", "Keywords or symbol names related to the bug.", required=True, max_length=200),
        ],
        timeout_seconds=12.0,
    ),
]

TOOL_SPEC_MAP: Dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


def validate_tool_args(tool_name: str, raw_args: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validate and coerce arguments against the tool registry schema."""
    spec = TOOL_SPEC_MAP.get(tool_name)
    if spec is None:
        return None, f"Unknown tool '{tool_name}'. Available tools: {', '.join(sorted(TOOL_SPEC_MAP.keys()))}"

    args_in = raw_args if isinstance(raw_args, dict) else {}
    validated: Dict[str, Any] = {}

    for param in spec.parameters:
        value = args_in.get(param.name, param.default)
        if param.required and (value is None or (isinstance(value, str) and not value.strip())):
            return None, f"Missing required parameter '{param.name}' for tool '{tool_name}'."

        if value is None:
            validated[param.name] = param.default
            continue

        if param.param_type == "string":
            coerced = str(value).strip()
            if param.max_length and len(coerced) > param.max_length:
                coerced = coerced[: param.max_length]
            validated[param.name] = coerced
        elif param.param_type == "integer":
            try:
                coerced = int(value)
            except (TypeError, ValueError):
                return None, f"Parameter '{param.name}' for tool '{tool_name}' must be an integer."
            if param.min_value is not None:
                coerced = max(param.min_value, coerced)
            if param.max_value is not None:
                coerced = min(param.max_value, coerced)
            validated[param.name] = coerced

    return validated, None


def sanitize_tool_result(result: Any, max_chars: int = 12000) -> Dict[str, Any]:
    """Validate and cap tool outputs before sending them back to the LLM."""
    if not isinstance(result, dict):
        return {"error": f"Tool returned unexpected non-dict payload of type {type(result).__name__}."}

    # Ensure long text fields do not blow up context window
    sanitized = dict(result)
    for key in ("content", "diff"):
        val = sanitized.get(key)
        if isinstance(val, str) and len(val) > max_chars:
            sanitized[key] = val[:max_chars] + "\n... [output truncated for context budget]"
            sanitized["truncated"] = True
    return sanitized


def build_gemini_tool_declarations():
    """Generate native Gemini FunctionDeclaration objects directly from TOOL_SPECS."""
    from google.genai import types

    declarations = []
    for spec in TOOL_SPECS:
        properties: Dict[str, Any] = {}
        required: List[str] = []
        for param in spec.parameters:
            g_type = types.Type.INTEGER if param.param_type == "integer" else types.Type.STRING
            properties[param.name] = types.Schema(type=g_type, description=param.description)
            if param.required:
                required.append(param.name)

        declarations.append(
            types.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties=properties,
                    required=required or None,
                ),
            )
        )
    return types.Tool(function_declarations=declarations)


def list_tool_schemas() -> List[Dict[str, Any]]:
    """Return serializable registry metadata for documentation/API exposure."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "read_only": spec.read_only,
            "timeout_seconds": spec.timeout_seconds,
            "parameters": [
                {
                    "name": p.name,
                    "type": p.param_type,
                    "required": p.required,
                    "default": p.default,
                    "description": p.description,
                }
                for p in spec.parameters
            ],
        }
        for spec in TOOL_SPECS
    ]


class ToolRegistry:
    """Executes validated, timeout-guarded, cached tool calls against InvestigationToolkit."""

    def __init__(
        self,
        toolkit: InvestigationToolkit,
        memory: Optional[InvestigationMemory] = None,
    ):
        self.toolkit = toolkit
        self.memory = memory

    def execute(
        self,
        tool_name: str,
        raw_args: Optional[Dict[str, Any]],
        summarizer: Optional[Callable[[str, Dict[str, Any]], str]] = None,
    ) -> Tuple[Dict[str, Any], bool, float, Optional[str]]:
        """Execute a tool safely.

        Returns:
            (sanitized_result, was_cached, duration_ms, error_message)
        """
        start = time.perf_counter()
        validated_args, validation_error = validate_tool_args(tool_name, raw_args)
        if validation_error or validated_args is None:
            elapsed = (time.perf_counter() - start) * 1000
            err_result = {"error": validation_error or "Invalid tool arguments."}
            if self.memory:
                self.memory.record_tool_execution(
                    tool_name=tool_name,
                    args=raw_args or {},
                    cache_key=make_cache_key(tool_name, raw_args or {}),
                    cached=False,
                    success=False,
                    duration_ms=elapsed,
                    result_summary=err_result["error"],
                    error=err_result["error"],
                )
            return err_result, False, elapsed, err_result["error"]

        cache_key = make_cache_key(tool_name, validated_args)
        if self.memory:
            cached_res = self.memory.get_cached_result(tool_name, validated_args)
            if cached_res is not None:
                elapsed = (time.perf_counter() - start) * 1000
                summary = summarizer(tool_name, cached_res) if summarizer else "Returned cached result"
                self.memory.record_tool_execution(
                    tool_name=tool_name,
                    args=validated_args,
                    cache_key=cache_key,
                    cached=True,
                    success=True,
                    duration_ms=elapsed,
                    result_summary=f"[CACHED] {summary}",
                )
                annotated = dict(cached_res)
                annotated["_cached"] = True
                return annotated, True, elapsed, None

        spec = TOOL_SPEC_MAP[tool_name]
        error_msg: Optional[str] = None
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(self.toolkit.execute_tool, tool_name, validated_args)
                raw_result = future.result(timeout=spec.timeout_seconds)
        except FuturesTimeoutError:
            error_msg = f"Tool '{tool_name}' timed out after {spec.timeout_seconds}s."
            raw_result = {"error": error_msg}
            logger.warning(error_msg)
        except Exception as exc:
            error_msg = f"Tool '{tool_name}' failed: {exc}"
            raw_result = {"error": error_msg}
            logger.exception("ToolRegistry execution error for %s", tool_name)

        sanitized = sanitize_tool_result(raw_result)
        if not error_msg and sanitized.get("error"):
            error_msg = str(sanitized["error"])

        elapsed = (time.perf_counter() - start) * 1000
        success = error_msg is None

        if self.memory:
            if success:
                self.memory.store_cached_result(tool_name, validated_args, sanitized)
            summary = summarizer(tool_name, sanitized) if summarizer else ("Completed" if success else error_msg or "Failed")
            self.memory.record_tool_execution(
                tool_name=tool_name,
                args=validated_args,
                cache_key=cache_key,
                cached=False,
                success=success,
                duration_ms=elapsed,
                result_summary=summary,
                error=error_msg,
            )
            self._extract_memory_from_result(tool_name, sanitized)

        return sanitized, False, elapsed, error_msg

    def _extract_memory_from_result(self, tool_name: str, result: Dict[str, Any]) -> None:
        if not self.memory or result.get("error"):
            return
        if tool_name == "read_file":
            fp = result.get("file_path")
            sl = int(result.get("start_line", 1) or 1)
            el = int(result.get("end_line", sl) or sl)
            if fp:
                self.memory.record_inspected_file(fp, sl, el)
                self.memory.add_evidence(
                    source_tool="read_file",
                    file_path=fp,
                    start_line=sl,
                    end_line=el,
                    summary=f"Read lines {sl}-{el} of {fp}",
                    verified=True,
                    snippet_preview=str(result.get("content", ""))[:260],
                )
        elif tool_name == "search_code":
            for m in (result.get("matches") or [])[:5]:
                fp = m.get("file_path")
                if not fp:
                    continue
                sl = int(m.get("start_line", 1) or 1)
                el = int(m.get("end_line", sl) or sl)
                self.memory.record_inspected_file(fp, sl, el)
                self.memory.add_evidence(
                    source_tool="search_code",
                    file_path=fp,
                    start_line=sl,
                    end_line=el,
                    summary=f"Matched query '{result.get('query', '')}' (score {m.get('score', 0)})",
                    verified=self.toolkit.verify_citation(fp, sl, el),
                    snippet_preview=str(m.get("snippet", ""))[:240],
                )
        elif tool_name == "find_dependencies":
            fp = result.get("file_path")
            if fp:
                self.memory.record_inspected_file(fp, 1, 1)
