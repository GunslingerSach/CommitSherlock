"""Automated backend test suite for CommitSherlock."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.evaluation.runner import run_evaluation_suite
from backend.evaluation.scenarios import SCENARIOS
from backend.main import app
from backend.repository.cloner import RepoValidationError, resolve_safe_path, validate_github_url
from backend.repository.indexer import RepositoryIndex
from backend.retrieval.hybrid_retriever import HybridRetriever
from backend.tools.toolkit import InvestigationToolkit


def _init_sample_git_repo(repo_dir: Path) -> tuple[str, str]:
    """Create a real local Git repo with 2 commits and return (first_hash, second_hash)."""
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "Test Dev"
    env["GIT_AUTHOR_EMAIL"] = "dev@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Dev"
    env["GIT_COMMITTER_EMAIL"] = "dev@example.com"

    def git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

    git("init")
    git("config", "user.name", "Test Dev")
    git("config", "user.email", "dev@example.com")

    (repo_dir / "src").mkdir()
    (repo_dir / "tests").mkdir()
    (repo_dir / "node_modules" / "pkg").mkdir(parents=True)
    (repo_dir / "dist").mkdir()

    # Ignored files
    (repo_dir / "node_modules" / "pkg" / "index.js").write_text("module.exports = 1;\n", encoding="utf-8")
    (repo_dir / "dist" / "bundle.js").write_text("console.log('built');\n", encoding="utf-8")
    (repo_dir / "src" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

    # Source files
    (repo_dir / "src" / "pricing.py").write_text(
        "def apply_discount(total: float, discount: float) -> float:\n"
        "    return max(0.0, total - discount)\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "checkout.py").write_text(
        "from src.pricing import apply_discount\n\n"
        "def checkout_total(subtotal: float, coupon: float) -> float:\n"
        "    return apply_discount(subtotal, coupon)\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_pricing.py").write_text(
        "from src.pricing import apply_discount\n\n"
        "def test_apply_discount_never_negative():\n"
        "    assert apply_discount(10.0, 25.0) == 0.0\n",
        encoding="utf-8",
    )

    git("add", ".")
    git("commit", "-m", "Initial pricing implementation")
    first_hash = git("rev-parse", "HEAD").stdout.strip()

    # Introduce bug
    (repo_dir / "src" / "pricing.py").write_text(
        "def apply_discount(total: float, discount: float) -> float:\n"
        "    return total - discount\n",
        encoding="utf-8",
    )
    git("add", "src/pricing.py")
    git("commit", "-m", "Simplify discount calculation")
    second_hash = git("rev-parse", "HEAD").stdout.strip()

    return first_hash, second_hash


# ---------------------------------------------------------------------------
# Security & URL Validation Tests
# ---------------------------------------------------------------------------


def test_validate_github_url_valid():
    url, owner, repo = validate_github_url("https://github.com/fastapi/fastapi")
    assert url == "https://github.com/fastapi/fastapi.git"
    assert owner == "fastapi"
    assert repo == "fastapi"

    url2, owner2, repo2 = validate_github_url("https://github.com/psf/requests.git")
    assert url2 == "https://github.com/psf/requests.git"
    assert owner2 == "psf"
    assert repo2 == "requests"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/owner/repo",
        "https://gitlab.com/owner/repo",
        "https://user:pass@github.com/owner/repo",
        "https://github.com/owner/repo?foo=bar",
        "https://github.com/owner",
        "file:///etc/passwd",
        "git@github.com:owner/repo.git",
        "",
    ],
)
def test_validate_github_url_rejects_invalid(bad_url: str):
    with pytest.raises(RepoValidationError):
        validate_github_url(bad_url)


def test_resolve_safe_path_blocks_traversal(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    target = repo_root / "src" / "app.py"
    target.parent.mkdir()
    target.write_text("print('ok')\n", encoding="utf-8")

    assert resolve_safe_path(repo_root, "src/app.py") == target.resolve()

    for bad in ["../secret.txt", "../../etc/passwd", "/etc/passwd", "C:\\Windows\\System32\\cmd.exe", "src/../../x"]:
        with pytest.raises(RepoValidationError):
            resolve_safe_path(repo_root, bad)


# ---------------------------------------------------------------------------
# Repository Indexing & Hybrid Retrieval Tests
# ---------------------------------------------------------------------------


def test_indexer_filters_and_chunks(tmp_path: Path):
    _init_sample_git_repo(tmp_path)
    idx = RepositoryIndex(tmp_path)
    idx.build()

    assert "src/pricing.py" in idx.files
    assert "src/checkout.py" in idx.files
    assert "tests/test_pricing.py" in idx.files

    # Ignored dirs and binaries must not be indexed
    assert not any("node_modules" in p for p in idx.files)
    assert not any("dist/" in p for p in idx.files)
    assert "src/logo.png" not in idx.files
    assert "apply_discount" in idx.files["src/pricing.py"].symbols


def test_all_seven_toolkit_tools(tmp_path: Path):
    _first, second = _init_sample_git_repo(tmp_path)
    idx = RepositoryIndex(tmp_path)
    idx.build()
    retriever = HybridRetriever(idx.chunks, use_embeddings=False)
    toolkit = InvestigationToolkit(tmp_path, idx, retriever)

    # 1. search_code
    sc = toolkit.search_code("apply_discount", file_pattern="*.py")
    assert sc["total_matches"] >= 1
    assert any(m["file_path"] == "src/pricing.py" for m in sc["matches"])

    # 2. read_file
    rf = toolkit.read_file("src/pricing.py", 1, 10)
    assert rf["total_lines"] == 2
    assert "total - discount" in rf["content"]

    # Path traversal blocked in read_file
    rf_bad = toolkit.read_file("../../etc/passwd")
    assert "error" in rf_bad

    # 3. search_symbol
    ss = toolkit.search_symbol("apply_discount")
    assert ss["total_definitions"] >= 1
    assert ss["total_references"] >= 1

    # 4. get_git_history
    gh = toolkit.get_git_history("src/pricing.py", limit=5)
    assert gh["count"] == 2
    assert gh["commits"][0]["commit_hash"] == second

    # 5. get_commit_diff
    gd = toolkit.get_commit_diff(second)
    assert "-    return max(0.0, total - discount)" in gd["diff"]
    assert "+    return total - discount" in gd["diff"]

    # Invalid commit hash rejected
    gd_bad = toolkit.get_commit_diff("not-a-hash; rm -rf /")
    assert "error" in gd_bad

    # 6. find_dependencies
    fd = toolkit.find_dependencies("src/pricing.py")
    assert "src/checkout.py" in fd["dependents"]
    fd_checkout = toolkit.find_dependencies("src/checkout.py")
    assert any("pricing" in imp for imp in fd_checkout["imports"])

    # 7. search_tests
    st = toolkit.search_tests("discount")
    assert len(st["matches"]) >= 1
    assert st["matches"][0]["file_path"] == "tests/test_pricing.py"

    # Verification helpers
    assert toolkit.verify_citation("src/pricing.py", 1, 2) is True
    assert toolkit.verify_citation("src/nonexistent.py", 1, 5) is False
    assert toolkit.verify_commit(second) is True
    assert toolkit.verify_commit("deadbeefdeadbeef") is False


# ---------------------------------------------------------------------------
# FastAPI Endpoint Tests
# ---------------------------------------------------------------------------


def test_api_health_and_validation():
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["max_tool_calls"] == 12
    assert "gemini_api_key_configured" in body

    bad = client.post(
        "/api/investigations",
        json={"repo_url": "https://evil.com/owner/repo", "bug_description": "Something broke in production"},
    )
    assert bad.status_code == 400

    sc = client.get("/api/evaluation/scenarios")
    assert sc.status_code == 200
    assert len(sc.json()) >= 10


# ---------------------------------------------------------------------------
# Evaluation Suite Test
# ---------------------------------------------------------------------------


def test_evaluation_suite_runs_honestly():
    assert len(SCENARIOS) >= 10
    summary = run_evaluation_suite(mode="retrieval_only", use_embeddings=False, persist=False)
    assert summary.scenarios_tested == len(SCENARIOS)
    assert 0.0 <= summary.file_identification_accuracy <= 1.0
    assert 0.0 <= summary.citation_validity <= 1.0
    assert 0.0 <= summary.unsupported_claim_rate <= 1.0
    assert summary.citation_validity == 1.0  # All retrieved citations must exist on disk
    assert summary.file_identification_accuracy >= 0.8
