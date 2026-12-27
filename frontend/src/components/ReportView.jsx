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
      <div className="rounded-2xl border border-dashed border-surface-700 bg-surface-900/40 p-12 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-slate-600" />
        <h2 className="mt-3 text-base font-semibold text-slate-200">No Final Report Available</h2>
        <p className="mt-1 text-sm text-slate-400">
          Complete an investigation to inspect its verified root-cause report, code citations, and recommended fixes.
        </p>
      </div>
    );
  }

  const confStyles = {
    high: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    medium: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    low: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  };

  return (
    <div className="space-y-6">
      {/* Header Card */}
      <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-sm text-slate-400">{investigation.repo_name}</span>
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
                  confStyles[report.confidence] || confStyles.medium
                }`}
              >
                {report.confidence} confidence
              </span>
              {report.is_hypothesis && (
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-300">
                  <AlertTriangle className="h-3 w-3" />
                  Unverified Hypothesis
                </span>
              )}
            </div>
            <h1 className="mt-2 text-xl font-bold text-white">{report.bug_summary}</h1>
          </div>
        </div>

        {report.confidence_explanation && (
          <p className="mt-3 text-xs text-slate-400">
            <strong className="text-slate-300">Confidence rationale:</strong>{' '}
            {report.confidence_explanation}
          </p>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
          <span className="rounded-md border border-surface-700 bg-surface-950 px-2 py-0.5 font-mono">
            prompt v{report.prompt_version || '2.0.0'}
          </span>
          <span className="rounded-md border border-surface-700 bg-surface-950 px-2 py-0.5 font-mono">
            groundedness: {Math.round((report.groundedness_score || 0) * 100)}%
          </span>
          {(report.tools_used || []).length > 0 && (
            <span className="rounded-md border border-surface-700 bg-surface-950 px-2 py-0.5 font-mono">
              tools: {report.tools_used.join(', ')}
            </span>
          )}
        </div>
      </div>

      {/* Verified Root Cause vs Hypotheses */}
      <div className="rounded-2xl border border-emerald-500/30 bg-surface-900 p-6">
        <h2 className="flex items-center gap-2 text-base font-semibold text-emerald-300">
          <Lightbulb className="h-5 w-5" />
          {report.verified_root_cause ? 'Verified Root Cause' : 'Most Likely Root Cause (Hypothesis)'}
        </h2>
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-200">
          {report.verified_root_cause || report.root_cause}
        </p>
        {(report.unresolved_uncertainties || []).length > 0 && (
          <div className="mt-4 rounded-xl border border-amber-500/25 bg-amber-500/10 p-3 text-xs text-amber-200">
            <div className="font-semibold">Unresolved Uncertainties</div>
            <ul className="mt-1 space-y-1">
              {report.unresolved_uncertainties.map((u, i) => (
                <li key={i}>• {u}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Supporting Code Evidence */}
      <div className="space-y-3">
        <h2 className="text-base font-semibold text-white">
          Supporting Code Evidence ({(report.code_evidence || []).length})
        </h2>
        {(report.code_evidence || []).length === 0 ? (
          <p className="rounded-xl border border-surface-700 bg-surface-900 p-4 text-sm text-slate-400">
            No code snippets were cited in this report.
          </p>
        ) : (
          report.code_evidence.map((ev, idx) => (
            <div
              key={`${ev.file_path}-${idx}`}
              className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-surface-800 bg-surface-950/80 px-4 py-2.5">
                <div className="font-mono text-xs text-slate-200">
                  {ev.file_path}{' '}
                  <span className="text-slate-500">
                    (lines {ev.start_line}–{ev.end_line})
                  </span>
                </div>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    ev.verified
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-rose-500/15 text-rose-300'
                  }`}
                >
                  {ev.verified ? (
                    <>
                      <ShieldCheck className="h-3 w-3" /> Verified Citation
                    </>
                  ) : (
                    <>
                      <ShieldAlert className="h-3 w-3" /> Unverified
                    </>
                  )}
                </span>
              </div>
              {ev.relevance && (
                <div className="border-b border-surface-800 px-4 py-2 text-xs text-slate-400">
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
                  background: '#090d16',
                }}
              >
                {ev.snippet || '// Snippet unavailable'}
              </SyntaxHighlighter>
            </div>
          ))
        )}
      </div>

      {/* Git Commit References */}
      <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
        <h2 className="flex items-center gap-2 text-base font-semibold text-white">
          <GitCommitHorizontal className="h-5 w-5 text-sky-400" />
          Relevant Git Commits ({(report.git_commits || []).length})
        </h2>
        {(report.git_commits || []).length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">
            No specific Git commits were linked to this issue.
          </p>
        ) : (
          <div className="mt-4 space-y-3">
            {report.git_commits.map((c, idx) => (
              <div
                key={`${c.commit_hash}-${idx}`}
                className="rounded-xl border border-surface-800 bg-surface-950/70 p-4"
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
                    {c.verified ? 'Verified Commit' : 'Unverified'}
                  </span>
                </div>
                {c.message && <p className="mt-1 text-sm text-slate-200">{c.message}</p>}
                <p className="mt-1 text-xs text-slate-500">
                  {c.author && `${c.author} · `}
                  {c.date && new Date(c.date).toLocaleString()}
                </p>
                {c.relevance && <p className="mt-2 text-xs text-slate-400">{c.relevance}</p>}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recommended Fix & Alternative Hypotheses */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Wrench className="h-5 w-5 text-emerald-400" />
            Recommended Fix
          </h2>
          <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-slate-300">
            {report.recommended_fix}
          </p>
        </div>

        <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <AlertTriangle className="h-5 w-5 text-amber-400" />
            Alternative Hypotheses
          </h2>
          {(report.alternative_hypotheses || []).length === 0 ? (
            <p className="mt-3 text-sm text-slate-400">None reported.</p>
          ) : (
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              {report.alternative_hypotheses.map((h, i) => (
                <li key={i} className="flex gap-2">
                  <span className="text-amber-400">•</span>
                  <span>{h}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Suggested Tests & Steps Taken */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <FlaskConical className="h-5 w-5 text-violet-400" />
            Suggested Test Cases
          </h2>
          {(report.suggested_tests || []).length === 0 ? (
            <p className="mt-3 text-sm text-slate-400">None reported.</p>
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

        <div className="rounded-2xl border border-surface-700 bg-surface-900 p-6">
          <h2 className="text-base font-semibold text-white">Investigation Steps Performed</h2>
          {(report.investigation_steps || []).length === 0 ? (
            <p className="mt-3 text-sm text-slate-400">No step summary recorded.</p>
          ) : (
            <ol className="mt-3 space-y-2 text-xs text-slate-300">
              {report.investigation_steps.map((s, i) => (
                <li key={i} className="flex gap-2">
                  <span className="font-mono text-slate-500">{i + 1}.</span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
