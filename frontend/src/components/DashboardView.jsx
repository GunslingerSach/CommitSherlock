import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  GitBranch,
  Loader2,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react';

function StatusBadge({ status }) {
  const styles = {
    completed: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    failed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    investigating: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
    synthesizing: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
    cloning: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    indexing: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    pending: 'bg-slate-500/15 text-slate-300 border-slate-500/30',
  };
  const cls = styles[status] || styles.pending;
  const Icon =
    status === 'completed'
      ? CheckCircle2
      : status === 'failed'
      ? XCircle
      : Loader2;
  const spin = !['completed', 'failed'].includes(status);

  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}>
      <Icon className={`h-3 w-3 ${spin ? 'animate-spin' : ''}`} />
      {status}
    </span>
  );
}

export default function DashboardView({
  health,
  investigations,
  onStartInvestigation,
  onOpenInvestigation,
  onDeleteInvestigation,
}) {
  const [repoUrl, setRepoUrl] = useState('');
  const [bugDescription, setBugDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (!repoUrl.trim() || !bugDescription.trim()) {
      setError('Please enter both a public GitHub repository URL and a bug description.');
      return;
    }
    setSubmitting(true);
    try {
      await onStartInvestigation(repoUrl.trim(), bugDescription.trim());
      setRepoUrl('');
      setBugDescription('');
    } catch (err) {
      setError(err.message || 'Failed to start investigation.');
    } finally {
      setSubmitting(false);
    }
  };

  const fillExample = (url, desc) => {
    setRepoUrl(url);
    setBugDescription(desc);
    setError('');
  };

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Investigate a Repository Bug
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Provide a public GitHub repository and describe the unexpected behavior. CommitSherlock clones it securely, indexes source code with hybrid FAISS + BM25 search, and runs an autonomous Gemini debugging agent.
          </p>
        </div>
        {health && (
          <div className="flex items-center gap-2 rounded-lg border border-surface-700 bg-surface-900 px-3 py-2 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${
                health.gemini_api_key_configured ? 'bg-emerald-400' : 'bg-amber-400'
              }`}
            />
            <span className="text-slate-300">
              {health.gemini_api_key_configured
                ? `Gemini ready (${health.gemini_model})`
                : 'GEMINI_API_KEY not set in .env'}
            </span>
          </div>
        )}
      </div>

      {/* Warning if API key missing */}
      {health && !health.gemini_api_key_configured && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <p className="font-medium text-amber-100">Gemini API key required for live investigations</p>
            <p className="mt-0.5 text-amber-200/80">
              Copy <code className="rounded bg-amber-950/60 px-1.5 py-0.5 font-mono text-xs">.env.example</code> to{' '}
              <code className="rounded bg-amber-950/60 px-1.5 py-0.5 font-mono text-xs">.env</code>, add your{' '}
              <code className="rounded bg-amber-950/60 px-1.5 py-0.5 font-mono text-xs">GEMINI_API_KEY</code>, and restart the backend. You can still run the real retrieval &amp; citation benchmark in the Evaluation Dashboard.
            </p>
          </div>
        </div>
      )}

      {/* New Investigation Form */}
      <form
        onSubmit={handleSubmit}
        className="rounded-2xl border border-surface-700 bg-surface-900/90 p-6 shadow-xl shadow-black/20"
      >
        <div className="space-y-5">
          <div>
            <label htmlFor="repo-url" className="block text-sm font-medium text-slate-200">
              Public GitHub Repository URL
            </label>
            <div className="relative mt-2">
              <GitBranch className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
              <input
                id="repo-url"
                type="url"
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                placeholder="https://github.com/owner/repository"
                className="w-full rounded-xl border border-surface-700 bg-surface-950 py-2.5 pl-10 pr-4 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                required
              />
            </div>
          </div>

          <div>
            <label htmlFor="bug-desc" className="block text-sm font-medium text-slate-200">
              Bug or Unexpected Behavior Description
            </label>
            <textarea
              id="bug-desc"
              rows={4}
              value={bugDescription}
              onChange={(e) => setBugDescription(e.target.value)}
              placeholder="Describe the error message, reproduction steps, affected endpoint/function, or regression you want CommitSherlock to investigate..."
              className="mt-2 w-full rounded-xl border border-surface-700 bg-surface-950 p-3.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500"
              required
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span>Quick examples:</span>
              <button
                type="button"
                onClick={() =>
                  fillExample(
                    'https://github.com/pallets/flask',
                    'Investigate how Flask resolves URL routes when trailing slashes differ and where strict_slashes redirects are constructed.'
                  )
                }
                className="rounded-md border border-surface-700 bg-surface-800 px-2.5 py-1 text-slate-300 transition hover:border-emerald-500/50 hover:text-emerald-300"
              >
                pallets/flask
              </button>
              <button
                type="button"
                onClick={() =>
                  fillExample(
                    'https://github.com/psf/requests',
                    'Trace how HTTP timeouts and retry behavior are handled in Session.send and HTTPAdapter.'
                  )
                }
                className="rounded-md border border-surface-700 bg-surface-800 px-2.5 py-1 text-slate-300 transition hover:border-emerald-500/50 hover:text-emerald-300"
              >
                psf/requests
              </button>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-2.5 text-sm font-semibold text-surface-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Starting Investigation...
                </>
              ) : (
                <>
                  <Search className="h-4 w-4" />
                  Start Investigation
                </>
              )}
            </button>
          </div>
        </div>
      </form>

      {/* Capabilities Strip */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-surface-700/80 bg-surface-900/60 p-4">
          <div className="flex items-center gap-2 text-sm font-medium text-emerald-300">
            <Sparkles className="h-4 w-4" />
            7 Autonomous Tools
          </div>
          <p className="mt-1.5 text-xs text-slate-400">
            Code search, file reading, symbol lookup, Git history, commit diffs, dependency tracing, and test discovery (max 12 calls).
          </p>
        </div>
        <div className="rounded-xl border border-surface-700/80 bg-surface-900/60 p-4">
          <div className="flex items-center gap-2 text-sm font-medium text-sky-300">
            <Search className="h-4 w-4" />
            Hybrid Code Retrieval
          </div>
          <p className="mt-1.5 text-xs text-slate-400">
            Filters build artifacts and binaries, chunks source code via AST, and combines FAISS embeddings with BM25 ranking.
          </p>
        </div>
        <div className="rounded-xl border border-surface-700/80 bg-surface-900/60 p-4">
          <div className="flex items-center gap-2 text-sm font-medium text-violet-300">
            <ShieldCheck className="h-4 w-4" />
            Read-Only &amp; Verified
          </div>
          <p className="mt-1.5 text-xs text-slate-400">
            Never executes repo code, prevents path traversal, cleans temp clones automatically, and verifies every cited file and commit.
          </p>
        </div>
      </div>

      {/* Recent Investigations */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Recent Investigations</h2>
          <span className="text-xs text-slate-500">{investigations.length} recorded</span>
        </div>

        {investigations.length === 0 ? (
          <div className="rounded-xl border border-dashed border-surface-700 bg-surface-900/40 px-6 py-10 text-center">
            <Clock className="mx-auto h-6 w-6 text-slate-600" />
            <p className="mt-2 text-sm text-slate-400">No investigations yet.</p>
            <p className="mt-1 text-xs text-slate-500">
              Submit a public GitHub repository above to start your first root-cause investigation.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-surface-800 overflow-hidden rounded-xl border border-surface-700 bg-surface-900">
            {investigations.map((inv) => (
              <div
                key={inv.id}
                className="flex flex-col gap-3 p-4 transition hover:bg-surface-800/50 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="font-mono text-sm font-medium text-white">
                      {inv.repo_name}
                    </span>
                    <StatusBadge status={inv.status} />
                    <span className="text-xs text-slate-500">
                      {inv.tool_call_count}/{inv.max_tool_calls} tools
                    </span>
                  </div>
                  <p className="mt-1 truncate text-xs text-slate-400">
                    {inv.bug_description}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {new Date(inv.created_at).toLocaleString()}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenInvestigation(inv.id, inv.report ? 'report' : 'workspace')}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-surface-700 bg-surface-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-emerald-500/50 hover:text-emerald-300"
                  >
                    {inv.report ? 'View Report' : 'Open Workspace'}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteInvestigation(inv.id)}
                    title="Delete investigation"
                    className="rounded-lg border border-surface-700 p-1.5 text-slate-400 transition hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
