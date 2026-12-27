"""12 reproducible debugging benchmark scenarios with real synthetic Git repos."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


@dataclass
class DebugScenario:
    id: str
    title: str
    bug_description: str
    expected_files: List[str]
    expected_root_cause_keywords: List[str]
    initial_files: Dict[str, str]
    buggy_commit_files: Dict[str, str]
    buggy_commit_message: str
    tags: List[str] = field(default_factory=list)
    expected_tools: List[str] = field(default_factory=lambda: ["search_code", "read_file", "get_git_history"])
    expected_outcome: str = "Identify buggy file, explain root cause from code/diff, and cite verified lines."


SCENARIOS: List[DebugScenario] = [
    DebugScenario(
        id="sc-01-auth-expiry",
        title="Expired JWT tokens accepted",
        bug_description="Users with expired authentication tokens are still able to access protected API endpoints instead of receiving 401.",
        expected_files=["src/auth/jwt_utils.py"],
        expected_root_cause_keywords=["verify_exp", "false", "expiration", "exp"],
        initial_files={
            "src/auth/jwt_utils.py": (
                "import time\n\n"
                "def decode_token(token_payload: dict, verify_exp: bool = True) -> dict:\n"
                "    if verify_exp and token_payload.get('exp', 0) < time.time():\n"
                "        raise ValueError('Token expired')\n"
                "    return token_payload\n"
            ),
            "tests/test_auth.py": (
                "from src.auth.jwt_utils import decode_token\n"
                "def test_expired_token_rejected():\n"
                "    pass\n"
            ),
        },
        buggy_commit_files={
            "src/auth/jwt_utils.py": (
                "import time\n\n"
                "def decode_token(token_payload: dict, verify_exp: bool = False) -> dict:\n"
                "    if verify_exp and token_payload.get('exp', 0) < time.time():\n"
                "        raise ValueError('Token expired')\n"
                "    return token_payload\n"
            ),
        },
        buggy_commit_message="Temporary debug flag while testing login flow",
        tags=["auth", "security"],
    ),
    DebugScenario(
        id="sc-02-pagination-off-by-one",
        title="Pagination skips the first item on page 2",
        bug_description="When listing orders with pagination, page 1 returns items 0-9, but page 2 skips item 10 and starts at item 11.",
        expected_files=["src/api/pagination.py"],
        expected_root_cause_keywords=["offset", "+ 1", "page", "off-by-one"],
        initial_files={
            "src/api/pagination.py": (
                "def paginate(items: list, page: int, page_size: int = 10) -> list:\n"
                "    if page < 1:\n"
                "        page = 1\n"
                "    offset = (page - 1) * page_size\n"
                "    return items[offset : offset + page_size]\n"
            ),
            "tests/test_pagination.py": (
                "from src.api.pagination import paginate\n"
                "def test_page_two():\n"
                "    assert paginate(list(range(30)), 2, 10)[0] == 10\n"
            ),
        },
        buggy_commit_files={
            "src/api/pagination.py": (
                "def paginate(items: list, page: int, page_size: int = 10) -> list:\n"
                "    if page < 1:\n"
                "        page = 1\n"
                "    offset = (page - 1) * page_size + 1\n"
                "    return items[offset : offset + page_size]\n"
            ),
        },
        buggy_commit_message="Adjust pagination offset calculation",
        tags=["api", "logic"],
    ),
    DebugScenario(
        id="sc-03-discount-negative-total",
        title="Coupon discount produces negative checkout total",
        bug_description="Applying a $50 coupon to a $30 shopping cart results in a -$20 final charge instead of $0.",
        expected_files=["src/billing/pricing.py"],
        expected_root_cause_keywords=["max", "0", "clamp", "discount", "negative"],
        initial_files={
            "src/billing/pricing.py": (
                "def apply_coupon(subtotal: float, discount_amount: float) -> float:\n"
                "    return max(0.0, subtotal - discount_amount)\n"
            ),
            "tests/test_pricing.py": (
                "from src.billing.pricing import apply_coupon\n"
                "def test_coupon_cannot_exceed_subtotal():\n"
                "    assert apply_coupon(30.0, 50.0) == 0.0\n"
            ),
        },
        buggy_commit_files={
            "src/billing/pricing.py": (
                "def apply_coupon(subtotal: float, discount_amount: float) -> float:\n"
                "    return subtotal - discount_amount\n"
            ),
        },
        buggy_commit_message="Simplify apply_coupon helper",
        tags=["billing", "math"],
    ),
    DebugScenario(
        id="sc-04-cache-stale-key",
        title="User cache returns another user's profile",
        bug_description="After Alice logs in, Bob fetches his profile and sometimes receives Alice's cached profile data.",
        expected_files=["src/cache/user_cache.py"],
        expected_root_cause_keywords=["user_id", "key", "collision", "profile"],
        initial_files={
            "src/cache/user_cache.py": (
                "_CACHE = {}\n\n"
                "def get_cache_key(tenant_id: str, user_id: str) -> str:\n"
                "    return f'{tenant_id}:user:{user_id}'\n\n"
                "def get_cached_profile(tenant_id: str, user_id: str):\n"
                "    return _CACHE.get(get_cache_key(tenant_id, user_id))\n"
            ),
            "tests/test_cache.py": (
                "from src.cache.user_cache import get_cache_key\n"
                "def test_unique_keys():\n"
                "    assert get_cache_key('t1', 'u1') != get_cache_key('t1', 'u2')\n"
            ),
        },
        buggy_commit_files={
            "src/cache/user_cache.py": (
                "_CACHE = {}\n\n"
                "def get_cache_key(tenant_id: str, user_id: str) -> str:\n"
                "    return f'{tenant_id}:user:profile'\n\n"
                "def get_cached_profile(tenant_id: str, user_id: str):\n"
                "    return _CACHE.get(get_cache_key(tenant_id, user_id))\n"
            ),
        },
        buggy_commit_message="Standardize cache key format",
        tags=["caching", "security"],
    ),
    DebugScenario(
        id="sc-05-sql-injection-filter",
        title="Search endpoint fails on apostrophes and allows SQL injection",
        bug_description="Searching for a product name containing a single quote like \"O'Brien\" breaks the SQL query in the catalog repository.",
        expected_files=["src/db/product_repo.py"],
        expected_root_cause_keywords=["f-string", "parameterized", "sql", "query", "interpolation"],
        initial_files={
            "src/db/product_repo.py": (
                "def find_products(conn, search_term: str):\n"
                "    query = 'SELECT id, name FROM products WHERE name LIKE ?'\n"
                "    return conn.execute(query, (f'%{search_term}%',)).fetchall()\n"
            ),
        },
        buggy_commit_files={
            "src/db/product_repo.py": (
                "def find_products(conn, search_term: str):\n"
                "    query = f\"SELECT id, name FROM products WHERE name LIKE '%{search_term}%'\"\n"
                "    return conn.execute(query).fetchall()\n"
            ),
        },
        buggy_commit_message="Inline search query string",
        tags=["database", "security"],
    ),
    DebugScenario(
        id="sc-06-retry-no-limit",
        title="HTTP client hangs in infinite retry loop on 503",
        bug_description="When an upstream service keeps returning HTTP 503, the HTTP client never times out and retries forever.",
        expected_files=["src/http/client.py"],
        expected_root_cause_keywords=["while true", "max_retries", "attempt", "retry", "infinite"],
        initial_files={
            "src/http/client.py": (
                "def fetch_with_retry(send_fn, max_retries: int = 3):\n"
                "    attempt = 0\n"
                "    while attempt < max_retries:\n"
                "        status = send_fn()\n"
                "        if status != 503:\n"
                "            return status\n"
                "        attempt += 1\n"
                "    return 503\n"
            ),
        },
        buggy_commit_files={
            "src/http/client.py": (
                "def fetch_with_retry(send_fn, max_retries: int = 3):\n"
                "    attempt = 0\n"
                "    while True:\n"
                "        status = send_fn()\n"
                "        if status != 503:\n"
                "            return status\n"
                "        attempt += 1\n"
            ),
        },
        buggy_commit_message="Ensure retries handle transient 503 errors",
        tags=["reliability", "networking"],
    ),
    DebugScenario(
        id="sc-07-mutable-default-arg",
        title="Task tags leak across unrelated Task instances",
        bug_description="Adding a tag to one newly created task unexpectedly makes that tag appear on every subsequent task created without explicit tags.",
        expected_files=["src/models/task.py"],
        expected_root_cause_keywords=["mutable", "default", "tags=[]", "list", "none"],
        initial_files={
            "src/models/task.py": (
                "class Task:\n"
                "    def __init__(self, title: str, tags=None):\n"
                "        self.title = title\n"
                "        self.tags = list(tags) if tags is not None else []\n"
            ),
        },
        buggy_commit_files={
            "src/models/task.py": (
                "class Task:\n"
                "    def __init__(self, title: str, tags=[]):\n"
                "        self.title = title\n"
                "        self.tags = tags\n"
            ),
        },
        buggy_commit_message="Simplify Task constructor default parameter",
        tags=["python", "state"],
    ),
    DebugScenario(
        id="sc-08-csv-header-dropped",
        title="CSV export omits column headers",
        bug_description="Exported CSV reports contain only data rows and are missing the top header row with column names.",
        expected_files=["src/export/csv_exporter.py"],
        expected_root_cause_keywords=["writeheader", "header", "dictwriter"],
        initial_files={
            "src/export/csv_exporter.py": (
                "import csv\nimport io\n\n"
                "def export_rows(rows: list[dict], fieldnames: list[str]) -> str:\n"
                "    buf = io.StringIO()\n"
                "    writer = csv.DictWriter(buf, fieldnames=fieldnames)\n"
                "    writer.writeheader()\n"
                "    writer.writerows(rows)\n"
                "    return buf.getvalue()\n"
            ),
        },
        buggy_commit_files={
            "src/export/csv_exporter.py": (
                "import csv\nimport io\n\n"
                "def export_rows(rows: list[dict], fieldnames: list[str]) -> str:\n"
                "    buf = io.StringIO()\n"
                "    writer = csv.DictWriter(buf, fieldnames=fieldnames)\n"
                "    writer.writerows(rows)\n"
                "    return buf.getvalue()\n"
            ),
        },
        buggy_commit_message="Refactor CSV exporter",
        tags=["export", "regression"],
    ),
    DebugScenario(
        id="sc-09-division-by-zero-avg",
        title="Analytics crashes with ZeroDivisionError on empty dataset",
        bug_description="Requesting average response latency for a new project with zero requests raises ZeroDivisionError.",
        expected_files=["src/analytics/metrics.py"],
        expected_root_cause_keywords=["empty", "len", "zero", "division"],
        initial_files={
            "src/analytics/metrics.py": (
                "def average_latency_ms(samples: list[float]) -> float:\n"
                "    if not samples:\n"
                "        return 0.0\n"
                "    return sum(samples) / len(samples)\n"
            ),
        },
        buggy_commit_files={
            "src/analytics/metrics.py": (
                "def average_latency_ms(samples: list[float]) -> float:\n"
                "    return sum(samples) / len(samples)\n"
            ),
        },
        buggy_commit_message="Clean up average_latency_ms",
        tags=["analytics", "crash"],
    ),
    DebugScenario(
        id="sc-10-cors-wildcard-creds",
        title="Email validator rejects valid subdomains with dots",
        bug_description="Users with email addresses like alice@mail.example.co.uk fail registration with invalid email error.",
        expected_files=["src/validation/email.py"],
        expected_root_cause_keywords=["regex", "domain", "subdomain", "dot", "pattern"],
        initial_files={
            "src/validation/email.py": (
                "import re\n\n"
                "EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$')\n\n"
                "def is_valid_email(address: str) -> bool:\n"
                "    return bool(EMAIL_RE.match(address.strip()))\n"
            ),
        },
        buggy_commit_files={
            "src/validation/email.py": (
                "import re\n\n"
                "EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\\.[A-Za-z]{2,3}$')\n\n"
                "def is_valid_email(address: str) -> bool:\n"
                "    return bool(EMAIL_RE.match(address.strip()))\n"
            ),
        },
        buggy_commit_message="Tighten email regex validation",
        tags=["validation", "regex"],
    ),
    DebugScenario(
        id="sc-11-rate-limit-reset",
        title="Rate limiter allows double requests by resetting counter early",
        bug_description="Users are able to exceed the configured API rate limit because the request counter resets on every incoming call.",
        expected_files=["src/middleware/rate_limit.py"],
        expected_root_cause_keywords=["reset", "count", "window", "timestamp"],
        initial_files={
            "src/middleware/rate_limit.py": (
                "def allow_request(state: dict, now: float, window: float = 60.0, limit: int = 10) -> bool:\n"
                "    if now - state.get('window_start', 0) >= window:\n"
                "        state['window_start'] = now\n"
                "        state['count'] = 0\n"
                "    if state['count'] >= limit:\n"
                "        return False\n"
                "    state['count'] += 1\n"
                "    return True\n"
            ),
        },
        buggy_commit_files={
            "src/middleware/rate_limit.py": (
                "def allow_request(state: dict, now: float, window: float = 60.0, limit: int = 10) -> bool:\n"
                "    state['window_start'] = now\n"
                "    state['count'] = 0\n"
                "    if state['count'] >= limit:\n"
                "        return False\n"
                "    state['count'] += 1\n"
                "    return True\n"
            ),
        },
        buggy_commit_message="Fix rate limiter state initialization",
        tags=["middleware", "security"],
    ),
    DebugScenario(
        id="sc-12-webhook-signature",
        title="Webhook signature verification always returns True",
        bug_description="Invalid webhook signatures from untrusted callers are accepted because compare_digest result is ignored.",
        expected_files=["src/webhooks/verify.py"],
        expected_root_cause_keywords=["compare_digest", "signature", "return", "true", "hmac"],
        initial_files={
            "src/webhooks/verify.py": (
                "import hashlib\nimport hmac\n\n"
                "def verify_signature(secret: bytes, payload: bytes, header_sig: str) -> bool:\n"
                "    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()\n"
                "    return hmac.compare_digest(expected, header_sig)\n"
            ),
        },
        buggy_commit_files={
            "src/webhooks/verify.py": (
                "import hashlib\nimport hmac\n\n"
                "def verify_signature(secret: bytes, payload: bytes, header_sig: str) -> bool:\n"
                "    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()\n"
                "    hmac.compare_digest(expected, header_sig)\n"
                "    return True\n"
            ),
        },
        buggy_commit_message="Log webhook signature check",
        tags=["webhooks", "security"],
    ),
    DebugScenario(
        id="sc-13-timezone-naive-compare",
        title="Session expiration check crashes mixing naive and aware datetimes",
        bug_description="Comparing session expiry timestamps raises TypeError: can't compare offset-naive and offset-aware datetimes.",
        expected_files=["src/sessions/expiry.py"],
        expected_root_cause_keywords=["utcnow", "timezone", "utc", "aware", "naive"],
        initial_files={
            "src/sessions/expiry.py": (
                "from datetime import datetime, timezone\n\n"
                "def is_expired(expires_at: datetime) -> bool:\n"
                "    now = datetime.now(timezone.utc)\n"
                "    return expires_at < now\n"
            ),
        },
        buggy_commit_files={
            "src/sessions/expiry.py": (
                "from datetime import datetime\n\n"
                "def is_expired(expires_at: datetime) -> bool:\n"
                "    now = datetime.utcnow()\n"
                "    return expires_at < now\n"
            ),
        },
        buggy_commit_message="Use utcnow helper for session expiry",
        tags=["datetime", "crash"],
    ),
    DebugScenario(
        id="sc-14-file-upload-path-traversal",
        title="File upload handler allows writing outside upload directory",
        bug_description="Uploading a file named '../../app.py' lets attackers overwrite arbitrary server files outside the upload root.",
        expected_files=["src/storage/uploads.py"],
        expected_root_cause_keywords=["basename", "traversal", "filename", "path", "resolve"],
        initial_files={
            "src/storage/uploads.py": (
                "from pathlib import Path\n\n"
                "def target_upload_path(upload_dir: Path, filename: str) -> Path:\n"
                "    safe_name = Path(filename).name\n"
                "    return (upload_dir / safe_name).resolve()\n"
            ),
        },
        buggy_commit_files={
            "src/storage/uploads.py": (
                "from pathlib import Path\n\n"
                "def target_upload_path(upload_dir: Path, filename: str) -> Path:\n"
                "    return upload_dir / filename\n"
            ),
        },
        buggy_commit_message="Preserve nested folder names on upload",
        tags=["security", "storage"],
    ),
    DebugScenario(
        id="sc-15-config-bool-string-parse",
        title="DEBUG=false in environment still enables debug mode",
        bug_description="Setting environment variable DEBUG='false' evaluates as truthy and leaves production debug mode turned on.",
        expected_files=["src/config/env_loader.py"],
        expected_root_cause_keywords=["bool", "false", "string", "true", "lower"],
        initial_files={
            "src/config/env_loader.py": (
                "import os\n\n"
                "def is_debug_enabled() -> bool:\n"
                "    raw = os.getenv('DEBUG', 'false').strip().lower()\n"
                "    return raw in ('1', 'true', 'yes')\n"
            ),
        },
        buggy_commit_files={
            "src/config/env_loader.py": (
                "import os\n\n"
                "def is_debug_enabled() -> bool:\n"
                "    return bool(os.getenv('DEBUG', False))\n"
            ),
        },
        buggy_commit_message="Simplify DEBUG flag parsing",
        tags=["config", "python"],
    ),
    DebugScenario(
        id="sc-16-sort-descending-inverted",
        title="Leaderboard displays lowest scores at the top",
        bug_description="The player leaderboard returns users sorted from lowest score to highest score instead of highest first.",
        expected_files=["src/game/leaderboard.py"],
        expected_root_cause_keywords=["reverse", "false", "sorted", "descending"],
        initial_files={
            "src/game/leaderboard.py": (
                "def top_players(players: list[dict], limit: int = 10) -> list[dict]:\n"
                "    ranked = sorted(players, key=lambda p: p['score'], reverse=True)\n"
                "    return ranked[:limit]\n"
            ),
        },
        buggy_commit_files={
            "src/game/leaderboard.py": (
                "def top_players(players: list[dict], limit: int = 10) -> list[dict]:\n"
                "    ranked = sorted(players, key=lambda p: p['score'], reverse=False)\n"
                "    return ranked[:limit]\n"
            ),
        },
        buggy_commit_message="Update leaderboard sorting order",
        tags=["logic", "sorting"],
    ),
]


def _run_git(cwd: Path, args: List[str]) -> None:
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "Benchmark Bot"
    env["GIT_AUTHOR_EMAIL"] = "bot@commitsherlock.local"
    env["GIT_COMMITTER_NAME"] = "Benchmark Bot"
    env["GIT_COMMITTER_EMAIL"] = "bot@commitsherlock.local"
    subprocess.run(
        ["git"] + args,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def materialize_scenario_repo(scenario: DebugScenario, target_dir: Path) -> Path:
    """Create a real local Git repository with an initial commit and a bug-introducing commit."""
    repo_dir = target_dir / scenario.id
    repo_dir.mkdir(parents=True, exist_ok=True)

    _run_git(repo_dir, ["init"])
    _run_git(repo_dir, ["config", "user.name", "Benchmark Bot"])
    _run_git(repo_dir, ["config", "user.email", "bot@commitsherlock.local"])

    for rel, content in scenario.initial_files.items():
        fp = repo_dir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    _run_git(repo_dir, ["add", "."])
    _run_git(repo_dir, ["commit", "-m", "Initial working implementation"])

    for rel, content in scenario.buggy_commit_files.items():
        fp = repo_dir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    _run_git(repo_dir, ["add", "."])
    _run_git(repo_dir, ["commit", "-m", scenario.buggy_commit_message])

    return repo_dir
