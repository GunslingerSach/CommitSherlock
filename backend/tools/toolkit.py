"""Implementation of all 7 read-only investigation tools."""

from __future__ import annotations

import ast
import fnmatch
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from git import InvalidGitRepositoryError, Repo
from git.exc import BadName, GitCommandError

from backend.repository.cloner import RepoValidationError, resolve_safe_path
from backend.repository.indexer import RepositoryIndex
from backend.retrieval.hybrid_retriever import HybridRetriever

logger = logging.getLogger(__name__)

COMMIT_HASH_RE = re.compile(r"^[0-9a-fA-F]{4,40}$")
TEST_FILE_RE = re.compile(
    r"(^|/)(tests?|__tests__|specs?)/|(_test\.py$|^test_.*\.py$|\.(test|spec)\.(js|jsx|ts|tsx|mjs)$|_test\.go$|Test\.java$)",
    re.IGNORECASE,
)


def _matches_file_pattern(file_path: str, file_pattern: Optional[str]) -> bool:
    if not file_pattern or not file_pattern.strip():
        return True
    pat = file_pattern.strip().replace("\\", "/")
    if "*" in pat or "?" in pat:
        return fnmatch.fnmatch(file_path.lower(), pat.lower()) or fnmatch.fnmatch(
            Path(file_path).name.lower(), pat.lower()
        )
    return pat.lower() in file_path.lower()


def _extract_imports(file_path: str, language: str, content: str) -> List[str]:
    """Extract imported modules/packages from source code without executing it."""
    imports: List[str] = []
    if language == "python":
        try:
            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    prefix = "." * (node.level or 0)
                    module = node.module or ""
                    if module:
                        imports.append(f"{prefix}{module}")
                    for alias in node.names[:5]:
                        if alias.name != "*":
                            imports.append(f"{prefix}{module}.{alias.name}" if module else f"{prefix}{alias.name}")
        except SyntaxError:
            for m in re.finditer(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.,\s]+))", content, re.M):
                raw = m.group(1) or m.group(2) or ""
                for part in raw.split(","):
                    name = part.strip().split(" as ")[0].strip()
                    if name:
                        imports.append(name)
    elif language in ("javascript", "typescript"):
        patterns = [
            re.compile(r"""(?:import|export)\s+(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]"""),
            re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)"""),
        ]
        for pat in patterns:
            for m in pat.finditer(content):
                imports.append(m.group(1))
    elif language == "go":
        for m in re.finditer(r'"([^"]+)"', content):
            val = m.group(1)
            if "/" in val or val in ("fmt", "os", "io", "net", "http", "context", "errors", "strings", "time"):
                imports.append(val)
    elif language == "java":
        for m in re.finditer(r"^\s*import\s+(?:static\s+)?([\w.*]+);", content, re.M):
            imports.append(m.group(1))
    elif language == "rust":
        for m in re.finditer(r"^\s*(?:use|mod)\s+([\w:]+)", content, re.M):
            imports.append(m.group(1))

    # Deduplicate while preserving order
    return list(dict.fromkeys(imports))


class InvestigationToolkit:
    """Read-only toolset bound to a single cloned repository workspace."""

    def __init__(
        self,
        repo_root: Path,
        repo_index: RepositoryIndex,
        retriever: HybridRetriever,
    ):
        self.repo_root = repo_root.resolve()
        self.index = repo_index
        self.retriever = retriever
        self.files_inspected: Set[str] = set()
        self.verified_commits: Dict[str, Dict[str, str]] = {}

        try:
            self._git_repo: Optional[Repo] = Repo(self.repo_root)
        except InvalidGitRepositoryError:
            self._git_repo = None
            logger.warning("No .git repository found at %s; git tools will return empty info.", self.repo_root)

    def _record_file(self, rel_path: str) -> None:
        self.files_inspected.add(rel_path)

    def search_code(self, query: str, file_pattern: str = "") -> Dict[str, Any]:
        """Search source code using hybrid semantic + keyword retrieval."""
        if not query or not query.strip():
            return {"error": "Query cannot be empty.", "matches": []}

        # Hybrid semantic + keyword retrieval (broad candidate set if file_pattern is glob)
        has_glob = bool(file_pattern and ("*" in file_pattern or "?" in file_pattern))
        candidates = self.retriever.search(
            query=query.strip(),
            top_k=24 if has_glob else 8,
            file_pattern=None if has_glob else (file_pattern or None),
        )

        matches = []
        for chunk, score in candidates:
            if not _matches_file_pattern(chunk.file_path, file_pattern):
                continue
            self._record_file(chunk.file_path)
            snippet_lines = chunk.content.splitlines()
            if len(snippet_lines) > 35:
                snippet = "\n".join(snippet_lines[:35]) + f"\n... ({len(snippet_lines) - 35} more lines)"
            else:
                snippet = chunk.content
            matches.append(
                {
                    "file_path": chunk.file_path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "score": score,
                    "symbols": chunk.symbol_names[:10],
                    "snippet": snippet,
                }
            )
            if len(matches) >= 8:
                break

        # If hybrid search returned fewer than 3 matches, also do a direct substring scan
        if len(matches) < 3:
            q_low = query.strip().lower()
            seen = {(m["file_path"], m["start_line"]) for m in matches}
            for rel_path, content in self.index.file_contents.items():
                if not _matches_file_pattern(rel_path, file_pattern):
                    continue
                if q_low in content.lower():
                    lines = content.splitlines()
                    for idx, line in enumerate(lines, start=1):
                        if q_low in line.lower():
                            start = max(1, idx - 3)
                            end = min(len(lines), idx + 5)
                            if (rel_path, start) in seen:
                                continue
                            seen.add((rel_path, start))
                            self._record_file(rel_path)
                            matches.append(
                                {
                                    "file_path": rel_path,
                                    "start_line": start,
                                    "end_line": end,
                                    "score": 0.5,
                                    "symbols": [],
                                    "snippet": "\n".join(lines[start - 1 : end]),
                                }
                            )
                            break
                        if len(matches) >= 8:
                            break
                if len(matches) >= 8:
                    break

        return {
            "query": query,
            "file_pattern": file_pattern or None,
            "retrieval_mode": "hybrid_faiss_bm25" if self.retriever.has_vector_index else "bm25_keyword",
            "total_matches": len(matches),
            "matches": matches,
        }

    def read_file(self, file_path: str, start_line: int = 1, end_line: int = 150) -> Dict[str, Any]:
        """Read specific line ranges from a repository file safely."""
        try:
            safe_path = resolve_safe_path(self.repo_root, file_path)
        except RepoValidationError as exc:
            return {"error": str(exc)}

        if not safe_path.exists() or not safe_path.is_file():
            # Suggest close matches
            lower_target = file_path.lower()
            suggestions = [p for p in self.index.files if lower_target in p.lower()][:5]
            return {
                "error": f"File not found: {file_path}",
                "suggestions": suggestions,
            }

        rel_path = safe_path.relative_to(self.repo_root).as_posix()
        content = self.index.file_contents.get(rel_path)
        if content is None:
            try:
                content = safe_path.read_text(encoding="utf-8", errors="ignore")
            except OSError as exc:
                return {"error": f"Unable to read file {rel_path}: {exc}"}

        lines = content.splitlines()
        total_lines = len(lines)
        start = max(1, int(start_line or 1))
        end = min(total_lines, max(start, int(end_line or (start + 149))))
        # Cap read window to 220 lines per tool call to keep context focused
        if end - start + 1 > 220:
            end = start + 219

        numbered = [f"{ln}: {lines[ln - 1]}" for ln in range(start, end + 1)]
        self._record_file(rel_path)

        return {
            "file_path": rel_path,
            "start_line": start,
            "end_line": end,
            "total_lines": total_lines,
            "content": "\n".join(numbered),
        }

    def search_symbol(self, symbol_name: str) -> Dict[str, Any]:
        """Find definitions and references to a function, class, or identifier."""
        sym = (symbol_name or "").strip()
        if not sym:
            return {"error": "symbol_name cannot be empty.", "definitions": [], "references": []}

        # Escape for safe regex word-boundary matching
        pat = re.compile(rf"\b{re.escape(sym)}\b")
        def_patterns = [
            re.compile(rf"^\s*(?:async\s+)?def\s+{re.escape(sym)}\b"),
            re.compile(rf"^\s*class\s+{re.escape(sym)}\b"),
            re.compile(rf"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+{re.escape(sym)}\b"),
            re.compile(rf"^\s*(?:export\s+)?(?:abstract\s+)?(?:class|interface|type)\s+{re.escape(sym)}\b"),
            re.compile(rf"^\s*(?:export\s+)?(?:const|let|var)\s+{re.escape(sym)}\s*="),
            re.compile(rf"^\s*func\s+(?:\([^)]+\)\s+)?{re.escape(sym)}\b"),
            re.compile(rf"^\s*(?:pub(?:\([^)]+\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait)\s+{re.escape(sym)}\b"),
        ]

        definitions = []
        references = []

        for rel_path, content in self.index.file_contents.items():
            if not pat.search(content):
                continue
            lines = content.splitlines()
            for idx, line in enumerate(lines, start=1):
                if not pat.search(line):
                    continue
                is_def = any(dp.match(line) for dp in def_patterns)
                entry = {
                    "file_path": rel_path,
                    "line": idx,
                    "code": line.strip()[:200],
                }
                if is_def and len(definitions) < 12:
                    self._record_file(rel_path)
                    definitions.append(entry)
                elif not is_def and len(references) < 20:
                    self._record_file(rel_path)
                    references.append(entry)

        return {
            "symbol_name": sym,
            "definitions": definitions,
            "references": references,
            "total_definitions": len(definitions),
            "total_references": len(references),
        }

    def get_git_history(self, file_path: str = "", limit: int = 10) -> Dict[str, Any]:
        """Retrieve read-only commit history for the repository or a specific file."""
        if self._git_repo is None:
            return {"error": "Git history is unavailable for this workspace.", "commits": []}

        safe_limit = max(1, min(int(limit or 10), 25))
        rel_path: Optional[str] = None
        if file_path and file_path.strip():
            try:
                resolved = resolve_safe_path(self.repo_root, file_path)
                rel_path = resolved.relative_to(self.repo_root).as_posix()
            except RepoValidationError as exc:
                return {"error": str(exc), "commits": []}

        try:
            kwargs: Dict[str, Any] = {"max_count": safe_limit}
            if rel_path:
                kwargs["paths"] = rel_path
            commits_iter = self._git_repo.iter_commits(**kwargs)

            commits = []
            for c in commits_iter:
                full_hash = c.hexsha
                info = {
                    "commit_hash": full_hash,
                    "short_hash": full_hash[:8],
                    "author": str(c.author.name) if c.author else "unknown",
                    "date": c.committed_datetime.isoformat(),
                    "message": (c.message or "").strip().splitlines()[0][:200],
                    "files_changed": len(c.stats.files) if c.stats else 0,
                }
                self.verified_commits[full_hash] = info
                self.verified_commits[full_hash[:8]] = info
                commits.append(info)

            if rel_path:
                self._record_file(rel_path)

            return {
                "file_path": rel_path,
                "count": len(commits),
                "commits": commits,
            }
        except (GitCommandError, ValueError) as exc:
            logger.warning("get_git_history failed: %s", exc)
            return {"error": f"Could not retrieve git history: {exc}", "commits": []}

    def get_commit_diff(self, commit_hash: str) -> Dict[str, Any]:
        """Inspect changes introduced by a specific commit (read-only)."""
        if self._git_repo is None:
            return {"error": "Git repository unavailable."}

        ch = (commit_hash or "").strip()
        if not COMMIT_HASH_RE.match(ch):
            return {"error": f"Invalid commit hash format: {commit_hash}"}

        try:
            commit = self._git_repo.commit(ch)
        except (BadName, ValueError) as exc:
            return {"error": f"Commit not found: {ch} ({exc})"}

        full_hash = commit.hexsha
        info = {
            "commit_hash": full_hash,
            "short_hash": full_hash[:8],
            "author": str(commit.author.name) if commit.author else "unknown",
            "date": commit.committed_datetime.isoformat(),
            "message": (commit.message or "").strip()[:500],
        }
        self.verified_commits[full_hash] = info
        self.verified_commits[full_hash[:8]] = info

        # Produce unified diff safely via GitPython
        try:
            if commit.parents:
                diff_text = self._git_repo.git.diff(commit.parents[0].hexsha, full_hash, "--unified=3")
            else:
                diff_text = self._git_repo.git.show(full_hash, "--stat", "--patch", "--unified=2")
        except GitCommandError as exc:
            return {"error": f"Could not compute diff for {ch}: {exc}"}

        max_chars = 10000
        truncated = len(diff_text) > max_chars
        if truncated:
            diff_text = diff_text[:max_chars] + "\n... [diff truncated]"

        changed_files = list(commit.stats.files.keys())[:30]
        for cf in changed_files:
            if cf in self.index.files:
                self._record_file(cf)

        return {
            **info,
            "files_changed": changed_files,
            "diff": diff_text,
            "truncated": truncated,
        }

    def find_dependencies(self, file_path: str) -> Dict[str, Any]:
        """Identify imports in file_path and other repo files that depend on it."""
        try:
            safe_path = resolve_safe_path(self.repo_root, file_path)
        except RepoValidationError as exc:
            return {"error": str(exc)}

        if not safe_path.exists() or not safe_path.is_file():
            return {"error": f"File not found: {file_path}"}

        rel_path = safe_path.relative_to(self.repo_root).as_posix()
        meta = self.index.files.get(rel_path)
        content = self.index.file_contents.get(rel_path, "")
        language = meta.language if meta else "text"
        imports = _extract_imports(rel_path, language, content)

        # Find reverse dependents inside the repo
        stem = Path(rel_path).stem
        module_dotted = rel_path.replace("/", ".").rsplit(".", 1)[0]
        dependents: List[str] = []
        for other_path, other_content in self.index.file_contents.items():
            if other_path == rel_path:
                continue
            other_meta = self.index.files.get(other_path)
            if not other_meta:
                continue
            other_imports = _extract_imports(other_path, other_meta.language, other_content)
            for imp in other_imports:
                if (
                    stem in imp.split(".")
                    or stem in imp.split("/")
                    or module_dotted in imp
                    or Path(rel_path).name in imp
                ):
                    dependents.append(other_path)
                    break
            if len(dependents) >= 20:
                break

        self._record_file(rel_path)
        return {
            "file_path": rel_path,
            "language": language,
            "imports": imports,
            "dependents": dependents,
        }

    def search_tests(self, query: str) -> Dict[str, Any]:
        """Find relevant test files and test functions matching the query."""
        q = (query or "").strip()
        if not q:
            return {"error": "Query cannot be empty.", "test_matches": []}

        q_low = q.lower()
        q_tokens = [t for t in re.split(r"\W+", q_low) if len(t) > 2]

        test_files = [p for p in sorted(self.index.files.keys()) if TEST_FILE_RE.search(p)]
        matches = []

        for tf in test_files:
            content = self.index.file_contents.get(tf, "")
            content_low = content.lower()
            score = 0
            if q_low in tf.lower():
                score += 5
            if q_low in content_low:
                score += 4
            for tok in q_tokens:
                if tok in tf.lower():
                    score += 2
                if tok in content_low:
                    score += 1

            if score == 0:
                continue

            # Extract matching test function/describe lines
            lines = content.splitlines()
            snippets = []
            for idx, line in enumerate(lines, start=1):
                line_low = line.lower()
                if (
                    re.match(r"^\s*(?:async\s+)?def\s+test_|^\s*(?:it|test|describe)\s*\(", line)
                    and (any(t in line_low for t in q_tokens) or q_low in line_low or score >= 3)
                ):
                    snippets.append({"line": idx, "code": line.strip()[:160]})
                    if len(snippets) >= 6:
                        break

            self._record_file(tf)
            matches.append(
                {
                    "file_path": tf,
                    "relevance_score": score,
                    "test_cases": snippets,
                }
            )

        matches.sort(key=lambda m: m["relevance_score"], reverse=True)
        return {
            "query": query,
            "total_test_files_in_repo": len(test_files),
            "matches": matches[:8],
        }

    def execute_tool(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch a validated tool call by name."""
        dispatch = {
            "search_code": lambda a: self.search_code(
                query=str(a.get("query", "")),
                file_pattern=str(a.get("file_pattern", "")),
            ),
            "read_file": lambda a: self.read_file(
                file_path=str(a.get("file_path", "")),
                start_line=int(a.get("start_line", 1) or 1),
                end_line=int(a.get("end_line", 150) or 150),
            ),
            "search_symbol": lambda a: self.search_symbol(
                symbol_name=str(a.get("symbol_name", "")),
            ),
            "get_git_history": lambda a: self.get_git_history(
                file_path=str(a.get("file_path", "")),
                limit=int(a.get("limit", 10) or 10),
            ),
            "get_commit_diff": lambda a: self.get_commit_diff(
                commit_hash=str(a.get("commit_hash", "")),
            ),
            "find_dependencies": lambda a: self.find_dependencies(
                file_path=str(a.get("file_path", "")),
            ),
            "search_tests": lambda a: self.search_tests(
                query=str(a.get("query", "")),
            ),
        }
        handler = dispatch.get(tool_name)
        if handler is None:
            return {"error": f"Unknown tool: {tool_name}"}
        try:
            return handler(args or {})
        except Exception as exc:
            logger.exception("Tool %s failed", tool_name)
            return {"error": f"Tool {tool_name} raised error: {exc}"}

    def verify_citation(self, file_path: str, start_line: int, end_line: int) -> bool:
        """Verify that a cited file path and line range actually exist in the repo."""
        try:
            safe_path = resolve_safe_path(self.repo_root, file_path)
            if not safe_path.exists() or not safe_path.is_file():
                return False
            rel = safe_path.relative_to(self.repo_root).as_posix()
            content = self.index.file_contents.get(rel)
            if content is None:
                content = safe_path.read_text(encoding="utf-8", errors="ignore")
            total = len(content.splitlines())
            return total > 0 and 1 <= start_line <= total and start_line <= end_line <= total + 2
        except Exception:
            return False

    def verify_commit(self, commit_hash: str) -> bool:
        """Verify that a cited commit hash exists in the repo."""
        ch = (commit_hash or "").strip()
        if not COMMIT_HASH_RE.match(ch):
            return False
        if ch in self.verified_commits:
            return True
        if self._git_repo is None:
            return False
        try:
            commit = self._git_repo.commit(ch)
            self.verified_commits[commit.hexsha] = {
                "commit_hash": commit.hexsha,
                "short_hash": commit.hexsha[:8],
                "author": str(commit.author.name) if commit.author else "unknown",
                "date": commit.committed_datetime.isoformat(),
                "message": (commit.message or "").strip().splitlines()[0][:200],
            }
            return True
        except Exception:
            return False
