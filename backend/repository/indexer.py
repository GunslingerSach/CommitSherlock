"""Repository file filtering, symbol extraction, and semantic chunking."""

from __future__ import annotations

import ast
import logging
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from backend.config import get_settings
from backend.models import CodeChunk, RepoFileMetadata

logger = logging.getLogger(__name__)

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "out",
    "coverage",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "vendor",
    "target",
    "bin",
    "obj",
    ".terraform",
    "eggs",
    ".eggs",
}

IGNORED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    ".DS_Store",
    "Thumbs.db",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg", ".tiff",
    ".mp3", ".mp4", ".wav", ".avi", ".mov", ".webm", ".flac",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".class", ".pyc", ".pyo",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".db", ".sqlite", ".sqlite3", ".parquet", ".pkl", ".pt", ".pth", ".onnx",
}

LANGUAGE_MAP: Dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cc": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".xml": "xml",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".md": "markdown",
    ".txt": "text",
    "Dockerfile": "dockerfile",
    "Makefile": "makefile",
}

# Generic regexes for symbol detection in non-Python languages
SYMBOL_PATTERNS = [
    re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\("),
    re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Za-z_]\w*)\b"),
    re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_]\w*)\b"),
    re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_]\w*)\s*=\s*(?:async\s+)?\(?[^)]*\)?\s*=>"),
    re.compile(r"^\s*func\s+(?:\([^)]+\)\s+)?([A-Za-z_]\w*)\s*\("),
    re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*[(<]"),
    re.compile(r"^\s*(?:pub(?:\([^)]+\))?\s+)?struct\s+([A-Za-z_]\w*)\b"),
    re.compile(r"^\s*(?:public|private|protected|static|final|\s)+[\w<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"),
    re.compile(r"^\s*def\s+([A-Za-z_]\w*)\b"),
]


def detect_language(path: Path) -> Optional[str]:
    if path.name in LANGUAGE_MAP:
        return LANGUAGE_MAP[path.name]
    ext = path.suffix.lower()
    if ext in BINARY_EXTENSIONS:
        return None
    return LANGUAGE_MAP.get(ext)


def is_binary_file(file_path: Path) -> bool:
    """Fast heuristic check for binary content."""
    try:
        with file_path.open("rb") as f:
            sample = f.read(4096)
        if b"\x00" in sample:
            return True
        return False
    except OSError:
        return True


def _extract_python_chunks(rel_path: str, content: str) -> Tuple[List[CodeChunk], List[str]]:
    """Use Python AST to split files into meaningful function/class chunks."""
    lines = content.splitlines()
    if not lines:
        return [], []

    try:
        tree = ast.parse(content)
    except SyntaxError:
        return _extract_generic_chunks(rel_path, "python", content)

    chunks: List[CodeChunk] = []
    symbols: List[str] = []
    covered_ranges: List[Tuple[int, int]] = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            name = node.name
            symbols.append(name)
            chunk_type = "class" if isinstance(node, ast.ClassDef) else "function"

            nested_names = [name]
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        symbols.append(f"{name}.{item.name}")
                        nested_names.append(item.name)

            # Split very large classes/functions into sub-chunks with overlap
            if end - start + 1 > 160:
                sub_start = start
                while sub_start <= end:
                    sub_end = min(sub_start + 120 - 1, end)
                    snippet = "\n".join(lines[sub_start - 1 : sub_end])
                    chunks.append(
                        CodeChunk(
                            chunk_id=f"{rel_path}:{sub_start}-{sub_end}",
                            file_path=rel_path,
                            language="python",
                            start_line=sub_start,
                            end_line=sub_end,
                            content=snippet,
                            symbol_names=nested_names,
                            chunk_type=chunk_type,
                        )
                    )
                    if sub_end == end:
                        break
                    sub_start = sub_end - 15
            else:
                snippet = "\n".join(lines[start - 1 : end])
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:{start}-{end}",
                        file_path=rel_path,
                        language="python",
                        start_line=start,
                        end_line=end,
                        content=snippet,
                        symbol_names=nested_names,
                        chunk_type=chunk_type,
                    )
                )
            covered_ranges.append((start, end))

    # Capture module-level code (imports, constants, config) if present
    if not covered_ranges:
        return _extract_generic_chunks(rel_path, "python", content)

    # Create a header chunk for top-level lines before the first def/class
    first_def = min(r[0] for r in covered_ranges)
    if first_def > 1:
        header_end = first_def - 1
        header_text = "\n".join(lines[:header_end]).strip()
        if header_text:
            chunks.insert(
                0,
                CodeChunk(
                    chunk_id=f"{rel_path}:1-{header_end}",
                    file_path=rel_path,
                    language="python",
                    start_line=1,
                    end_line=header_end,
                    content="\n".join(lines[:header_end]),
                    symbol_names=[],
                    chunk_type="block",
                ),
            )

    return chunks, symbols


def _extract_generic_chunks(
    rel_path: str, language: str, content: str, max_lines: int = 100, overlap: int = 15
) -> Tuple[List[CodeChunk], List[str]]:
    """Split non-Python files into overlapping chunks while extracting symbol names."""
    lines = content.splitlines()
    if not lines:
        return [], []

    all_symbols: List[str] = []
    line_symbols: Dict[int, List[str]] = {}
    for idx, line in enumerate(lines, start=1):
        for pat in SYMBOL_PATTERNS:
            m = pat.match(line)
            if m:
                sym = m.group(1)
                if sym not in ("if", "for", "while", "switch", "catch", "return"):
                    all_symbols.append(sym)
                    line_symbols.setdefault(idx, []).append(sym)
                break

    chunks: List[CodeChunk] = []
    total = len(lines)
    start = 1
    while start <= total:
        end = min(start + max_lines - 1, total)
        chunk_syms: List[str] = []
        for ln in range(start, end + 1):
            chunk_syms.extend(line_symbols.get(ln, []))

        snippet = "\n".join(lines[start - 1 : end])
        if snippet.strip():
            chunks.append(
                CodeChunk(
                    chunk_id=f"{rel_path}:{start}-{end}",
                    file_path=rel_path,
                    language=language,
                    start_line=start,
                    end_line=end,
                    content=snippet,
                    symbol_names=list(dict.fromkeys(chunk_syms)),
                    chunk_type="block",
                )
            )
        if end == total:
            break
        start = end - overlap + 1

    return chunks, list(dict.fromkeys(all_symbols))


class RepositoryIndex:
    """In-memory structured index of a cloned repository."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root.resolve()
        self.files: Dict[str, RepoFileMetadata] = {}
        self.file_contents: Dict[str, str] = {}
        self.chunks: List[CodeChunk] = []

    def build(self) -> None:
        settings = get_settings()
        max_file_size = settings.max_file_size_bytes
        max_file_count = settings.max_file_count

        file_count = 0
        for dirpath, dirnames, filenames in os.walk(self.repo_root):
            # Prune ignored directories in-place
            dirnames[:] = [
                d for d in sorted(dirnames) if d not in IGNORED_DIRS and not d.endswith(".egg-info")
            ]

            for filename in sorted(filenames):
                if file_count >= max_file_count:
                    logger.warning("Reached max_file_count=%d; stopping indexing.", max_file_count)
                    return

                if filename in IGNORED_FILES:
                    continue

                full_path = Path(dirpath) / filename
                if full_path.is_symlink():
                    continue

                language = detect_language(full_path)
                if not language:
                    continue

                try:
                    size_bytes = full_path.stat().st_size
                except OSError:
                    continue

                if size_bytes == 0 or size_bytes > max_file_size:
                    continue

                if is_binary_file(full_path):
                    continue

                try:
                    content = full_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                rel_path = full_path.relative_to(self.repo_root).as_posix()
                line_count = len(content.splitlines())

                if language == "python":
                    file_chunks, symbols = _extract_python_chunks(rel_path, content)
                else:
                    file_chunks, symbols = _extract_generic_chunks(rel_path, language, content)

                self.files[rel_path] = RepoFileMetadata(
                    file_path=rel_path,
                    language=language,
                    size_bytes=size_bytes,
                    line_count=line_count,
                    symbols=symbols,
                )
                self.file_contents[rel_path] = content
                self.chunks.extend(file_chunks)
                file_count += 1

        logger.info(
            "Indexed %d files and %d chunks from %s",
            len(self.files),
            len(self.chunks),
            self.repo_root,
        )

    def get_file_tree_summary(self, max_entries: int = 120) -> str:
        paths = sorted(self.files.keys())
        if len(paths) <= max_entries:
            return "\n".join(paths)
        shown = paths[:max_entries]
        return "\n".join(shown) + f"\n... and {len(paths) - max_entries} more files"
