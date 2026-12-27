"""Secure GitHub repository cloning and path safety utilities."""

from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Tuple
from urllib.parse import urlparse

from backend.config import get_settings

logger = logging.getLogger(__name__)

# Only allow standard public GitHub HTTPS URLs: https://github.com/owner/repo(.git)?
GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$"
)


class RepoValidationError(ValueError):
    """Raised when a repository URL or path fails security validation."""


def validate_github_url(url: str) -> Tuple[str, str, str]:
    """Validate and normalize a GitHub repository URL.

    Returns:
        (normalized_clone_url, owner, repo_name)
    """
    if not url or not isinstance(url, str):
        raise RepoValidationError("Repository URL is required.")

    cleaned = url.strip()
    parsed = urlparse(cleaned)

    if parsed.scheme != "https":
        raise RepoValidationError("Only HTTPS GitHub URLs (https://github.com/owner/repo) are allowed.")
    if parsed.netloc.lower() != "github.com":
        raise RepoValidationError("Only public github.com repository URLs are accepted.")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise RepoValidationError("Repository URL must not contain credentials, query strings, or fragments.")

    match = GITHUB_URL_PATTERN.match(cleaned)
    if not match:
        raise RepoValidationError(
            "Invalid GitHub repository URL format. Expected: https://github.com/owner/repo"
        )

    owner, repo = match.group(1), match.group(2)
    if owner in (".", "..") or repo in (".", ".."):
        raise RepoValidationError("Invalid owner or repository name.")

    normalized_url = f"https://github.com/{owner}/{repo}.git"
    return normalized_url, owner, repo


def resolve_safe_path(repo_root: Path, relative_path: str) -> Path:
    """Resolve a relative path inside repo_root and prevent path traversal."""
    if not relative_path:
        raise RepoValidationError("File path cannot be empty.")

    # Normalize backslashes and reject absolute or drive-prefixed paths
    normalized = relative_path.replace("\\", "/").lstrip()
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise RepoValidationError(f"Absolute paths are not allowed: {relative_path}")

    if "\x00" in normalized:
        raise RepoValidationError("Invalid null byte in file path.")

    root_resolved = repo_root.resolve()
    candidate = (root_resolved / normalized).resolve()

    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise RepoValidationError(f"Path traversal detected: {relative_path}") from exc

    return candidate


def _get_directory_size_bytes(directory: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(directory):
        for fname in filenames:
            fpath = os.path.join(dirpath, fname)
            try:
                if not os.path.islink(fpath):
                    total += os.path.getsize(fpath)
            except OSError:
                continue
    return total


def _remove_readonly(func, path, _exc_info):
    """Windows helper to delete read-only .git pack files."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def cleanup_directory(path: Path | None) -> None:
    """Safely remove a temporary repository directory."""
    if not path:
        return
    try:
        if path.exists():
            shutil.rmtree(path, onerror=_remove_readonly)
            logger.info("Cleaned up temporary workspace: %s", path)
    except Exception as exc:
        logger.warning("Failed to clean up %s: %s", path, exc)


def clone_repository(repo_url: str, target_base_dir: Path | None = None) -> Tuple[Path, str]:
    """Clone a public GitHub repository into a temporary workspace.

    Uses shallow read-only clone with strict timeout and size enforcement.
    Does not execute any repository hooks or arbitrary code.

    Returns:
        (repo_path, repo_display_name)
    """
    settings = get_settings()
    normalized_url, owner, repo = validate_github_url(repo_url)
    repo_display_name = f"{owner}/{repo}"

    base_dir = target_base_dir or settings.resolved_temp_dir
    base_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=f"cs_{repo}_", dir=str(base_dir)))

    env = os.environ.copy()
    # Disable interactive credential prompts and git hooks
    env["GIT_TERMINAL_PROMPT"] = "0"

    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "protocol.file.allow=never",
        "clone",
        "--no-tags",
        "--depth",
        str(settings.max_git_depth),
        "--single-branch",
        normalized_url,
        str(temp_dir),
    ]

    logger.info("Cloning %s into %s", normalized_url, temp_dir)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.max_clone_timeout_seconds,
            env=env,
            check=False,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            cleanup_directory(temp_dir)
            if "not found" in stderr.lower() or "repository" in stderr.lower():
                raise RuntimeError(f"Repository could not be cloned: {stderr[:300]}")
            raise RuntimeError(f"Git clone failed (exit {result.returncode}): {stderr[:300]}")

        size_bytes = _get_directory_size_bytes(temp_dir)
        max_bytes = settings.max_repo_size_mb * 1024 * 1024
        if size_bytes > max_bytes:
            cleanup_directory(temp_dir)
            raise RuntimeError(
                f"Repository exceeds size limit ({size_bytes / (1024*1024):.1f} MB > {settings.max_repo_size_mb} MB)."
            )

        logger.info("Cloned %s (%.2f MB)", repo_display_name, size_bytes / (1024 * 1024))
        return temp_dir, repo_display_name

    except subprocess.TimeoutExpired as exc:
        cleanup_directory(temp_dir)
        raise RuntimeError(
            f"Cloning repository timed out after {settings.max_clone_timeout_seconds} seconds."
        ) from exc
    except Exception:
        cleanup_directory(temp_dir)
        raise
