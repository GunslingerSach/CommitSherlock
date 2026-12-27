# CommitSherlock — Production-Quality Agentic GitHub Repository Investigator

CommitSherlock is an autonomous, evidence-backed debugging agent that investigates public GitHub repositories using **Google Gemini native function calling**, a **formal Tool Registry**, **versioned prompt engineering**, **short-term Investigation Memory**, **hybrid FAISS + BM25 code retrieval with token-budget compression**, and a **16-scenario reproducible evaluation framework**.

## Why CommitSherlock Is an Agentic AI System (Not an LLM Wrapper)

Unlike a single-prompt chatbot that pastes source code into one completion call, CommitSherlock:
1. Creates an explicit investigation plan and maintains a structured state (`InvestigationMemory`).
2. Uses **native Gemini function calling** to decide which read-only tool to invoke next based on prior observations.
3. Validates, caches, times, and sanitizes every tool call through a `ToolRegistry` (preventing duplicate calls and infinite loops with a hard 12-call budget).
4. Tracks and revises hypotheses (`active`, `supported`, `rejected`) as new evidence supports or contradicts them.
5. Verifies every cited file path, line range, and commit SHA against the real cloned repository before producing a grounded report.

## Architecture Diagram

```mermaid
flowchart LR
    UI["React + Vite + Tailwind\n(Workspace / Report / Eval)"] -- "REST + SSE Stream" --> API["FastAPI Backend\n(SQLite + JSON Artifacts)"]
    API --> CLONE["Secure Cloner\n(URL Check + Temp Dir)"]
    CLONE --> IDX["AST Indexer & Chunker\n(Filters + Metadata)"]
    IDX --> RET["Hybrid Retriever\n(FAISS + BM25)"]
    RET --> CTX["ContextBudgetManager\n(Dedup + Compression)"]
    API --> AGENT["CommitSherlockAgent\n(Gemini Native Tools, max 12)"]
    PROMPTS["Prompt Registry\n(v1.0.0 / v2.0.0 + Few-Shot)"] --> AGENT
    AGENT <--> MEM["InvestigationMemory\n(Hypotheses + Evidence + Cache)"]
    AGENT <--> REG["ToolRegistry\n(Validation + Timeouts + Limits)"]
    REG --> TOOLS["7 Read-Only Tools"]
    TOOLS --> RET
    TOOLS --> GIT["GitPython History & Diff"]
    AGENT --> VERIFY["Citation & Groundedness Verifier"]
    VERIFY --> API
```

## Agentic Workflow

1. **Validate & Clone:** Public `https://github.com/owner/repo` URL is validated and shallow-cloned into an isolated temp directory with `core.hooksPath=/dev/null`.
2. **Index & Filter:** `RepositoryIndex` skips `node_modules`, `.git`, `dist`, `build`, lockfiles, and binaries; chunks Python via AST and other languages via overlapping windows while preserving paths, line numbers, and symbols.
3. **Plan & Initialize Memory:** `InvestigationMemory` stores the problem statement, plan, initial hypothesis, and tool cache.
4. **Iterative Tool Loop (max 12 calls):** Gemini selects tools natively -> `ToolRegistry` validates args, checks cache, runs with timeout, sanitizes output, updates memory -> SSE pushes live `step`, `files`, and `memory` events to the UI.
5. **Synthesize & Verify:** Every citation and commit hash is verified against the repository on disk. Groundedness is computed, and unproven explanations stay marked `is_hypothesis: true`.
6. **Persist & Clean Up:** Final report + memory state are saved to SQLite; temp clone is deleted in `finally`.

## Prompt Engineering (`backend/agent/prompts.py`)

- **Versioned Prompt Registry:** Supports `1.0.0` (baseline) and `2.0.0` (current production prompt). Every investigation and evaluation run records its `prompt_version`.
- **Few-Shot Debugging Examples:** Includes 3 representative examples (JWT default-parameter regression, pagination off-by-one with hypothesis revision, cache-key collision).
- **Explicit Fact vs. Hypothesis Separation:** Strict instructions requiring `VERIFIED FACTS`, `HYPOTHESES`, and `RECOMMENDATIONS` separation and anti-fabrication rules.
- **Stopping Criteria & Tool Selection Rubric:** Guides strategic tool usage and prevents pointless budget exhaustion.

## Tool Calling & Registry (`backend/tools/registry.py`, `backend/tools/toolkit.py`)

Single source of truth (`TOOL_SPECS`) generates native Gemini `FunctionDeclaration` schemas for all 7 read-only tools:
- `search_code(query, file_pattern)` — Hybrid FAISS + BM25 code search.
- `read_file(file_path, start_line, end_line)` — Path-safe numbered line reader (max 220 lines/call).
- `search_symbol(symbol_name)` — Function/class definitions and references.
- `get_git_history(file_path, limit)` — Read-only commit history via GitPython.
- `get_commit_diff(commit_hash)` — Unified diff with SHA format validation.
- `find_dependencies(file_path)` — Imports and reverse dependents.
- `search_tests(query)` — Discovers relevant test files and test cases.

Protections: parameter coercion/validation, per-tool `ThreadPoolExecutor` timeouts, duplicate-call caching, output truncation/sanitization, and zero shell execution.

## Context Engineering & Retrieval (`backend/retrieval/`)

- `hybrid_retriever.py`: Dense `sentence-transformers` (`all-MiniLM-L6-v2`) + `FAISS` combined with BM25 keyword search (with automatic graceful fallback to BM25 when embeddings are unavailable).
- `context_manager.py`: Token estimation, chunk deduplication (overlap threshold), line-preserving compression, token-budget packing, **hypothesis-aware retrieval** (searching for both supporting and contradicting evidence), and `compute_recall_at_k`.

## Investigation Memory (`backend/agent/memory.py`)

Tracks short-term state within an investigation and persists it in SQLite:
- Problem statement and plan
- Hypotheses (`active`, `supported`, `rejected`) with supporting/contradicting notes
- Inspected files and line ranges
- Deduplicated evidence items
- Tool execution log with timings and cache hits
- Unresolved questions
- Compressed `to_context_summary(max_chars=...)` injected into synthesis prompts

## Evaluation Framework & Actual Results (`backend/evaluation/`)

Contains **16 reproducible synthetic Git debugging scenarios** (each materialized into a real temporary Git repo with an initial working commit and a bug-introducing commit).

Automated metrics are saved both to SQLite and as machine-readable JSON under `data/eval_results/<run_id>.json` and `data/eval_results/latest.json`.

**Latest Actual Evaluation Run (`ae84ec7d-f2b`, `mode=retrieval_only`, `prompt_version=2.0.0`, `use_embeddings=False`):**

| Metric | Type | Actual Result |
|---|---|---|
| Scenarios Tested | Automated | **16** (13 passed / 3 failed) |
| Root Cause Accuracy | Automated | **81.2%** (`0.812`) |
| File Identification Accuracy | Automated | **100.0%** (`1.0`) |
| Retrieval Recall@5 | Automated | **100.0%** (`1.0`) |
| Retrieval Relevance | Automated | **88.5%** (`0.885`) |
| Citation Validity | Automated | **100.0%** (`1.0`) |
| Groundedness | Automated | **100.0%** (`1.0`) |
| Tool Selection Accuracy | Automated | **100.0%** (`1.0`) |
| Unsupported Claim Rate | Automated | **0.0%** (`0.0`) |
| Avg Tool Calls | Automated | **4.0** |
| Avg Investigation Time | Automated | **2.292s** |
| Fix Quality & Hypothesis Plausibility | Human-Reviewed | `pending_review` |

**Live Gemini Agent Verification (`sc-01-auth-expiry`, `gemini-3.5-flash-lite`):**
- File recall: `100%`, Root cause match: `100%`, Citation validity: `100%` (`1/1`), Unsupported claim rate: `0.0%`, Duration: `23.9s`.

## Installation & Setup

### 1. Environment Configuration
Copy `.env.example` to `.env` (or place your settings in `key.env`, both are loaded automatically and ignored by Git):
```env
GEMINI_API_KEY=<your_gemini_api_key>
GEMINI_MODEL=gemini-3.5-flash-lite
MAX_TOOL_CALLS=12
```

### 2. Run Backend
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

### 3. Run Frontend
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. API docs are at `http://127.0.0.1:8000/docs`.

### 4. Run Automated Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### 5. Run Evaluation Suite
Use the **Evaluation** tab in the UI, or run directly:
```powershell
.\.venv\Scripts\python.exe -c "from backend.evaluation.runner import run_evaluation_suite; print(run_evaluation_suite(mode='retrieval_only', use_embeddings=False, persist=True).model_dump_json(indent=2))"
```

## API Endpoints

- `GET /api/health` — Status, model, key readiness, prompt version, registered tool count
- `GET /api/prompts` — Prompt registry versions and descriptions
- `GET /api/tools` — Formal tool registry schemas
- `POST /api/investigations` — Start a live investigation
- `GET /api/investigations` / `GET /api/investigations/{id}` / `DELETE /api/investigations/{id}`
- `GET /api/investigations/{id}/stream` — SSE live stream (`snapshot`, `status`, `indexed`, `plan`, `step`, `files`, `memory`, `report`, `error`, `done`)
- `GET /api/evaluation/scenarios` / `GET /api/evaluation/latest` / `GET /api/evaluation/runs` / `POST /api/evaluation/run`

## Known Limitations

- The 16-scenario benchmark uses compact synthetic Git repositories for fast deterministic reproducibility; full multi-thousand-file production repos may take longer to clone and embed.
- `root_cause_accuracy` in automated evaluation uses keyword matching rather than an LLM-as-judge or human grading; `fix_quality_review` and `hypothesis_plausibility_review` are explicitly marked `pending_review`.
- Sentence-transformer embeddings (`all-MiniLM-L6-v2`) require downloading the model on first online use; otherwise retrieval gracefully falls back to BM25 keyword search.
- Hypothesis updates are currently tracked automatically from plan/synthesis plus tool outputs; live mid-loop structured hypothesis-mutation tool calls can be added in a future iteration.
- Repository cloning supports public `https://github.com/owner/repo` URLs only (no private repo auth flow in the UI).
