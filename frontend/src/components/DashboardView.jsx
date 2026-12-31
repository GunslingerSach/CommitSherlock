import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  GitBranch,
  Loader2,
  Search,
  Trash2,
  XCircle,
} from 'lucide-react';

function StatusBadge({ status }) {
  const styles = {
    completed: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
    failed: 'bg-rose-500/10 text-rose-300 border-rose-500/25',
    investigating: 'bg-sky-500/10 text-sky-300 border-sky-500/25',
    synthesizing: 'bg-violet-500/10 text-violet-300 border-violet-500/25',
    cloning: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
    indexing: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
    pending: 'bg-slate-500/10 text-slate-300 border-slate-500/25',
  };
  const labels = {
    completed: 'Done',
    failed: 'Failed',
    investigating: 'Investigating',
    synthesizing: 'Writing report',
    cloning: 'Cloning',
    indexing: 'Indexing',
    pending: 'Queued',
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
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${cls}`}>
      <Icon className={`h-3 w-3 ${spin ? 'animate-spin' : ''}`} />
      {labels[status] || status}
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
      setError('Enter both a GitHub repository URL and a description of the bug.');
      return;
    }
    setSubmitting(true);
    try {
      await onStartInvestigation(repoUrl.trim(), bugDescription.trim());
      setRepoUrl('');
      setBugDescription('');
    } catch (err) {
      setError(err.message || 'Could not start investigation.');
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
    <div className="mx-auto max-w-3xl space-y-10">
      {/* Focused Hero */}
      <div className="text-center space-y-3 pt-2">
        <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/20 bg-emerald-500/10 px-3 py-1 text-[11px] font-medium text-emerald-300">
          Autonomous Root-Cause Debugging
        </div>
        <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
          Find the real cause of any bug
        </h1>
        <p className="mx-auto max-w-xl text-sm leading-relaxed text-slate-400">
          Paste a public GitHub repo and describe what&apos;s broken. CommitSherlock reads the code, checks Git history, and gives you a verified report.
        </p>
      </div>

      {/* Warning if API key missing */}
      {health && !health.gemini_api_key_configured && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/25 bg-amber-500/10 p-4 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <span className="font-semibold text-amber-100">Gemini API key missing.</span>{' '}
            Add <code className="rounded bg-amber-950/60 px-1 py-0.5 font-mono">GEMINI_API_KEY</code> to{' '}
            <code className="rounded bg-amber-950/60 px-1 py-0.5 font-mono">key.env</code> or{' '}
            <code className="rounded bg-amber-950/60 px-1 py-0.5 font-mono">.env</code> and restart the backend to run live investigations.
          </div>
        </div>
      )}

      {/* Primary Form Card */}
      <form
        onSubmit={handleSubmit}
        className="card p-6 sm:p-7 shadow-2xl shadow-black/40 space-y-5"
      >
        <div>
          <label htmlFor="repo-url" className="block text-xs font-medium text-slate-300">
            GitHub Repository URL
          </label>
          <div className="relative mt-2">
            <GitBranch className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
            <input
              id="repo-url"
              type="url"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              placeholder="https://github.com/owner/repository"
              className="w-full rounded-xl border border-white/[0.1] bg-surface-950 py-2.5 pl-10 pr-4 text-sm text-white placeholder-slate-500 transition focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor="bug-desc" className="block text-xs font-medium text-slate-300">
            What&apos;s going wrong?
          </label>
          <textarea
            id="bug-desc"
            rows={4}
            value={bugDescription}
            onChange={(e) => setBugDescription(e.target.value)}
            placeholder="Paste an error message or describe the unexpected behavior..."
            className="mt-2 w-full rounded-xl border border-white/[0.1] bg-surface-950 p-3.5 text-sm text-white placeholder-slate-500 transition focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            required
          />
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/25 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="flex flex-col-reverse gap-3 pt-1 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>Try an example:</span>
            <button
              type="button"
              onClick={() =>
                fillExample(
                  'https://github.com/pallets/flask',
                  'Investigate how Flask resolves URL routes when trailing slashes differ and where strict_slashes redirects are constructed.'
                )
              }
              className="rounded-lg border border-white/[0.08] bg-surface-800/80 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:border-emerald-500/40 hover:text-emerald-300"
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
              className="rounded-lg border border-white/[0.08] bg-surface-800/80 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:border-emerald-500/40 hover:text-emerald-300"
            >
              psf/requests
            </button>
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full sm:w-auto">
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Starting...
              </>
            ) : (
              <>
                <Search className="h-4 w-4" />
                Start Investigation
              </>
            )}
          </button>
        </div>
      </form>

      {/* Clean Recent Investigations */}
      <section className="space-y-3">
        <div className="flex items-center justify-between px-1">
          <h2 className="text-sm font-semibold text-slate-200">Recent Investigations</h2>
          {investigations.length > 0 && (
            <span className="text-xs text-slate-500">{investigations.length} total</span>
          )}
        </div>

        {investigations.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/[0.1] bg-surface-900/30 px-6 py-10 text-center">
            <Clock className="mx-auto h-5 w-5 text-slate-600" />
            <p className="mt-2 text-xs text-slate-400">
              Your past investigations will appear here.
            </p>
          </div>
        ) : (
          <div className="card divide-y divide-white/[0.06] overflow-hidden">
            {investigations.map((inv) => (
              <div
                key={inv.id}
                onClick={() => onOpenInvestigation(inv.id, inv.report ? 'report' : 'activity')}
                className="group flex cursor-pointer items-center justify-between gap-4 px-5 py-4 transition hover:bg-white/[0.03]"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="font-mono text-sm font-medium text-white group-hover:text-emerald-300 transition">
                      {inv.repo_name}
                    </span>
                    <StatusBadge status={inv.status} />
                  </div>
                  <p className="mt-1 truncate text-xs text-slate-400">
                    {inv.bug_description}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span className="hidden text-[11px] text-slate-500 sm:inline">
                    {new Date(inv.created_at).toLocaleDateString()}
                  </span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteInvestigation(inv.id);
                    }}
                    title="Delete"
                    className="rounded-lg p-1.5 text-slate-500 opacity-70 transition hover:bg-rose-500/10 hover:text-rose-300 hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <ArrowRight className="h-4 w-4 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-emerald-400" />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
