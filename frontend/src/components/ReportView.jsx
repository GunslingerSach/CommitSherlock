import React from 'react';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/esm/styles/prism';
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  GitCommitHorizontal,
  Lightbulb,
  ShieldAlert,
  ShieldCheck,
  Wrench,
} from 'lucide-react';

function detectLang(path = '') {
  const ext = path.split('.').pop()?.toLowerCase();
  const map = {
    py: 'python',
    js: 'javascript',
    jsx: 'jsx',
    ts: 'typescript',
    tsx: 'tsx',
    go: 'go',
    rs: 'rust',
    java: 'java',
    c: 'c',
    cpp: 'cpp',
    cs: 'csharp',
    rb: 'ruby',
    php: 'php',
    json: 'json',
    yaml: 'yaml',
    yml: 'yaml',
    sql: 'sql',
    sh: 'bash',
  };
  return map[ext] || 'text';
}

export default function ReportView({ investigation }) {
  const report = investigation?.report;

  if (!report) {
    return (
      <div className="card p-12 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-slate-600" />
        <h2 className="mt-3 text-base font-semibold text-slate-200">Report not ready yet</h2>
        <p className="mt-1 text-xs text-slate-400">
          Switch to Live Activity to follow the investigation in real time.
        </p>
      </div>
    );
  }

  const confStyles = {
    high: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
    medium: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
    low: 'border-rose-500/30 bg-rose-500/10 text-rose-300',
  };

  const groundedPct = Math.round((report.groundedness_score || 0) * 100);

  return (
    <div className="space-y-6">
      {/* Executive Summary Hero */}
      <div className="card p-6 sm:p-7 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-slate-400">{investigation.repo_name}</span>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                confStyles[report.confidence] || confStyles.medium
              }`}
            >
              {report.confidence} confidence
            </span>
            <span className="rounded-full border border-white/[0.08] bg-surface-950 px-2.5 py-0.5 text-[11px] font-mono text-slate-300">
              {groundedPct}% grounded
            </span>
            {report.is_hypothesis && (
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/25 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
                <AlertTriangle className="h-3 w-3" />
                Hypothesis
              </span>
            )}
          </div>
          <span className="text-[11px] font-mono text-slate-500">
            prompt v{report.prompt_version || '2.0.0'}
          </span>
        </div>

        <h1 className="text-xl font-bold tracking-tight text-white sm:text-2xl">
          {report.bug_summary}
        </h1>

        {report.confidence_explanation && (
          <p className="text-xs leading-relaxed text-slate-400">
            {report.confidence_explanation}
          </p>
        )}
      </div>

      {/* Root Cause Highlight */}
      <div className="rounded-2xl border border-emerald-500/25 bg-gradient-to-br from-emerald-500/[0.08] to-surface-900 p-6">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
          <Lightbulb className="h-4 w-4" />
          {report.verified_root_cause ? 'Verified Root Cause' : 'Most Likely Root Cause'}
        </h2>
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-100">
          {report.verified_root_cause || report.root_cause}
        </p>

        {(report.unresolved_uncertainties || []).length > 0 && (
          <div className="mt-4 rounded-xl border border-amber-500/20 bg-amber-500/10 p-3.5 text-xs text-amber-200">
            <div className="font-semibold mb-1">Open uncertainties</div>
            <ul className="space-y-1 text-amber-200/90">
              {report.unresolved_uncertainties.map((u, i) => (
                <li key={i}>• {u}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Recommended Fix & Tests Side-by-Side */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="card p-6">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Wrench className="h-4 w-4 text-emerald-400" />
            Recommended Fix
          </h2>
          <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-300">
            {report.recommended_fix}
          </p>
        </div>

        <div className="card p-6">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <FlaskConical className="h-4 w-4 text-violet-400" />
            Suggested Tests
          </h2>
          {(report.suggested_tests || []).length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">None suggested.</p>
          ) : (
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              {report.suggested_tests.map((t, i) => (
                <li key={i} className="flex gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
                  <span>{t}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Code Evidence */}
      <section className="space-y-3">
        <h2 className="px-1 text-sm font-semibold text-white">
          Code Evidence ({(report.code_evidence || []).length})
        </h2>
        {(report.code_evidence || []).length === 0 ? (
          <div className="card p-5 text-xs text-slate-400">
            No code snippets were cited in this report.
          </div>
        ) : (
          report.code_evidence.map((ev, idx) => (
            <div key={`${ev.file_path}-${idx}`} className="card overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] bg-surface-950/70 px-4 py-2.5">
                <span className="font-mono text-xs text-slate-200">
                  {ev.file_path}{' '}
                  <span className="text-slate-500">
                    L{ev.start_line}–L{ev.end_line}
                  </span>
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    ev.verified
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-rose-500/15 text-rose-300'
                  }`}
                >
                  {ev.verified ? (
                    <>
                      <ShieldCheck className="h-3 w-3" /> Verified
                    </>
                  ) : (
                    <>
                      <ShieldAlert className="h-3 w-3" /> Unverified
                    </>
                  )}
                </span>
              </div>
              {ev.relevance && (
                <div className="border-b border-white/[0.06] px-4 py-2 text-xs text-slate-400">
                  {ev.relevance}
                </div>
              )}
              <SyntaxHighlighter
                language={detectLang(ev.file_path)}
                style={vscDarkPlus}
                customStyle={{
                  margin: 0,
                  padding: '1rem',
                  fontSize: '12px',
                  background: '#090c12',
                }}
              >
                {ev.snippet || '// Snippet unavailable'}
              </SyntaxHighlighter>
            </div>
          ))
        )}
      </section>

      {/* Git Commits */}
      {(report.git_commits || []).length > 0 && (
        <section className="card p-6 space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <GitCommitHorizontal className="h-4 w-4 text-sky-400" />
            Relevant Commits ({report.git_commits.length})
          </h2>
          <div className="space-y-2.5">
            {report.git_commits.map((c, idx) => (
              <div
                key={`${c.commit_hash}-${idx}`}
                className="rounded-xl border border-white/[0.06] bg-surface-950/70 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold text-sky-300">
                    {c.short_hash || c.commit_hash.slice(0, 8)}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      c.verified
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : 'bg-rose-500/15 text-rose-300'
                    }`}
                  >
                    {c.verified ? 'Verified' : 'Unverified'}
                  </span>
                </div>
                {c.message && <p className="mt-1 text-sm text-slate-200">{c.message}</p>}
                {c.relevance && <p className="mt-1 text-xs text-slate-400">{c.relevance}</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Secondary Details: Alternatives & Steps */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {(report.alternative_hypotheses || []).length > 0 && (
          <div className="card p-6">
            <h2 className="text-sm font-semibold text-white">Alternative Hypotheses</h2>
            <ul className="mt-3 space-y-2 text-xs leading-relaxed text-slate-300">
              {report.alternative_hypotheses.map((h, i) => (
                <li key={i} className="flex gap-2">
                  <span className="text-amber-400">•</span>
                  <span>{h}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {(report.investigation_steps || []).length > 0 && (
          <div className="card p-6">
            <h2 className="text-sm font-semibold text-white">Steps Performed</h2>
            <ol className="mt-3 space-y-1.5 text-xs leading-relaxed text-slate-400">
              {report.investigation_steps.map((s, i) => (
                <li key={i} className="flex gap-2">
                  <span className="font-mono text-slate-500">{i + 1}.</span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}
