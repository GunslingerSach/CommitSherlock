import React, { useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileCode2,
  FileText,
  GitCommitHorizontal,
  Loader2,
  Search,
  Wrench,
  XCircle,
} from 'lucide-react';

function ToolIcon({ name }) {
  const map = {
    search_code: Search,
    read_file: FileText,
    search_symbol: FileCode2,
    get_git_history: GitCommitHorizontal,
    get_commit_diff: GitCommitHorizontal,
    find_dependencies: Wrench,
    search_tests: CheckCircle2,
  };
  const Icon = map[name] || Wrench;
  return <Icon className="h-4 w-4 text-emerald-400" />;
}

export default function WorkspaceView({ investigation, statusMessage, onViewReport }) {
  const [expandedSteps, setExpandedSteps] = useState({});

  if (!investigation) {
    return (
      <div className="rounded-2xl border border-dashed border-surface-700 bg-surface-900/40 p-12 text-center">
        <Search className="mx-auto h-8 w-8 text-slate-600" />
        <h2 className="mt-3 text-base font-semibold text-slate-200">No Active Investigation</h2>
        <p className="mt-1 text-sm text-slate-400">
          Start a new investigation from the Dashboard or select a previous run to inspect its live trace.
        </p>
      </div>
    );
  }

  const toggleStep = (num) => {
    setExpandedSteps((prev) => ({ ...prev, [num]: !prev[num] }));
  };

  const isRunning = !['completed', 'failed'].includes(investigation.status);
  const progressPct = Math.min(
    100,
    Math.round(((investigation.tool_call_count || 0) / (investigation.max_tool_calls || 12)) * 100)
  );

  return (
    <div className="space-y-6">
      {/* Top Summary Banner */}
      <div className="rounded-2xl border border-surface-700 bg-surface-900 p-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-base font-semibold text-white">
                {investigation.repo_name}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${
                  investigation.status === 'completed'
                    ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300'
                    : investigation.status === 'failed'
                    ? 'border-rose-500/30 bg-rose-500/15 text-rose-300'
                    : 'border-sky-500/30 bg-sky-500/15 text-sky-300'
                }`}
              >
                {isRunning ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : investigation.status === 'completed' ? (
                  <CheckCircle2 className="h-3 w-3" />
                ) : (
                  <XCircle className="h-3 w-3" />
                )}
                {investigation.status}
              </span>
            </div>
            <p className="mt-1.5 text-sm text-slate-300">{investigation.bug_description}</p>
            {statusMessage && isRunning && (
              <p className="mt-2 text-xs text-sky-300">{statusMessage}</p>
            )}
          </div>

          {investigation.report && (
            <button
              type="button"
              onClick={onViewReport}
              className="shrink-0 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-surface-950 transition hover:bg-emerald-400"
            >
              Open Final Report
            </button>
          )}
        </div>

        {/* Metrics strip */}
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-surface-800 bg-surface-950/70 p-3">
            <div className="text-[11px] uppercase tracking-wider text-slate-500">Tool Budget</div>
            <div className="mt-1 font-mono text-sm font-semibold text-white">
              {investigation.tool_call_count} / {investigation.max_tool_calls}
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-surface-800">
              <div
                className="h-full rounded-full bg-emerald-500 transition-all"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
          <div className="rounded-lg border border-surface-800 bg-surface-950/70 p-3">
            <div className="text-[11px] uppercase tracking-wider text-slate-500">Indexed Files</div>
            <div className="mt-1 font-mono text-sm font-semibold text-white">
              {investigation.indexed_files_count || 0}
            </div>
          </div>
          <div className="rounded-lg border border-surface-800 bg-surface-950/70 p-3">
            <div className="text-[11px] uppercase tracking-wider text-slate-500">Code Chunks</div>
            <div className="mt-1 font-mono text-sm font-semibold text-white">
              {investigation.indexed_chunks_count || 0}
            </div>
          </div>
          <div className="rounded-lg border border-surface-800 bg-surface-950/70 p-3">
            <div className="text-[11px] uppercase tracking-wider text-slate-500">Files Inspected</div>
            <div className="mt-1 font-mono text-sm font-semibold text-white">
              {(investigation.files_inspected || []).length}
            </div>
            <div className="mt-1 text-[10px] text-slate-500">
              prompt v{investigation.prompt_version || '2.0.0'} · cache hits: {investigation.tool_cache_hits || 0}
            </div>
          </div>
        </div>

        {investigation.error_message && (
          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <div>
              <p className="font-medium text-rose-100">Investigation Error</p>
              <p className="mt-0.5 break-words">{investigation.error_message}</p>
            </div>
          </div>
        )}
      </div>

      {/* Main Split Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Live Steps Timeline */}
        <div className="space-y-3 lg:col-span-2">
          <h2 className="text-sm font-semibold text-white">Live Investigation Steps</h2>

          {(investigation.steps || []).length === 0 ? (
            <div className="rounded-xl border border-surface-700 bg-surface-900 p-8 text-center text-sm text-slate-400">
              {isRunning ? (
                <div className="flex flex-col items-center gap-2">
                  <Loader2 className="h-5 w-5 animate-spin text-emerald-400" />
                  <span>Preparing repository workspace and index...</span>
                </div>
              ) : (
                'No investigation steps recorded.'
              )}
            </div>
          ) : (
            <div className="space-y-2.5">
              {investigation.steps.map((step) => {
                const isExpanded = !!expandedSteps[step.step_number];
                const hasDetails = step.tool_args || step.tool_result;
                return (
                  <div
                    key={`${step.step_number}-${step.type}`}
                    className="overflow-hidden rounded-xl border border-surface-700 bg-surface-900"
                  >
                    <button
                      type="button"
                      onClick={() => hasDetails && toggleStep(step.step_number)}
                      className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left ${
                        hasDetails ? 'hover:bg-surface-800/60 cursor-pointer' : 'cursor-default'
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface-800 font-mono text-[11px] text-slate-400">
                          {step.step_number}
                        </span>
                        {step.tool_name ? (
                          <ToolIcon name={step.tool_name} />
                        ) : step.type === 'error' ? (
                          <XCircle className="h-4 w-4 text-rose-400" />
                        ) : (
                          <CheckCircle2 className="h-4 w-4 text-sky-400" />
                        )}
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-slate-100">
                            {step.title}
                          </div>
                          {step.tool_name && (
                            <div className="text-[11px] font-mono text-slate-500">
                              {step.type === 'tool_call' ? 'invoke' : 'result'} · {step.tool_name}
                            </div>
                          )}
                        </div>
                      </div>

                      {hasDetails && (
                        <span className="text-slate-500">
                          {isExpanded ? (
                            <ChevronDown className="h-4 w-4" />
                          ) : (
                            <ChevronRight className="h-4 w-4" />
                          )}
                        </span>
                      )}
                    </button>

                    {isExpanded && hasDetails && (
                      <div className="border-t border-surface-800 bg-surface-950/90 p-4 space-y-3">
                        {step.tool_args && Object.keys(step.tool_args).length > 0 && (
                          <div>
                            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                              Arguments
                            </div>
                            <pre className="overflow-x-auto rounded-lg bg-surface-900 p-2.5 font-mono text-xs text-sky-300">
                              {JSON.stringify(step.tool_args, null, 2)}
                            </pre>
                          </div>
                        )}
                        {step.tool_result && (
                          <div>
                            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                              Output
                            </div>
                            <pre className="max-h-72 overflow-auto rounded-lg bg-surface-900 p-2.5 font-mono text-xs text-slate-300">
                              {typeof step.tool_result === 'string'
                                ? step.tool_result
                                : JSON.stringify(step.tool_result, null, 2)}
                            </pre>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Sidebar: Plan & Inspected Files */}
        <div className="space-y-5">
          <div className="rounded-xl border border-surface-700 bg-surface-900 p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Investigation Plan
            </h3>
            {(investigation.plan || []).length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">Waiting for plan...</p>
            ) : (
              <ol className="mt-3 space-y-2 text-xs text-slate-300">
                {investigation.plan.map((item, idx) => (
                  <li key={idx} className="flex gap-2">
                    <span className="font-mono text-emerald-400">{idx + 1}.</span>
                    <span>{item}</span>
                  </li>
                ))}
              </ol>
            )}
          </div>

          <div className="rounded-xl border border-surface-700 bg-surface-900 p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Files Inspected ({(investigation.files_inspected || []).length})
            </h3>
            {(investigation.files_inspected || []).length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">No files inspected yet.</p>
            ) : (
              <ul className="mt-3 max-h-60 space-y-1.5 overflow-y-auto">
                {investigation.files_inspected.map((file) => (
                  <li
                    key={file}
                    className="flex items-center gap-2 rounded-md bg-surface-950/70 px-2.5 py-1.5 font-mono text-xs text-slate-300"
                  >
                    <FileCode2 className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                    <span className="truncate">{file}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Investigation Memory Panel */}
          <div className="rounded-xl border border-surface-700 bg-surface-900 p-4 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Investigation Memory
            </h3>
            {(() => {
              const mem = investigation.memory_state || {};
              const hyps = mem.hypotheses || [];
              const evs = mem.evidence || [];
              const unresolved = mem.unresolved_questions || [];
              return (
                <div className="space-y-3 text-xs">
                  <div>
                    <div className="font-medium text-slate-300">Hypotheses ({hyps.length})</div>
                    {hyps.length === 0 ? (
                      <p className="mt-1 text-slate-500">None tracked yet.</p>
                    ) : (
                      <ul className="mt-1.5 space-y-1.5">
                        {hyps.slice(-5).map((h) => (
                          <li key={h.id} className="rounded-md bg-surface-950/70 p-2 text-slate-300">
                            <span
                              className={`mr-1.5 rounded px-1 py-0.5 font-mono text-[10px] uppercase ${
                                h.status === 'supported'
                                  ? 'bg-emerald-500/20 text-emerald-300'
                                  : h.status === 'rejected'
                                  ? 'bg-rose-500/20 text-rose-300'
                                  : 'bg-sky-500/20 text-sky-300'
                              }`}
                            >
                              {h.id}:{h.status}
                            </span>
                            {h.statement}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <div className="font-medium text-slate-300">Evidence Timeline ({evs.length})</div>
                    {evs.length === 0 ? (
                      <p className="mt-1 text-slate-500">No evidence collected yet.</p>
                    ) : (
                      <ul className="mt-1.5 max-h-40 space-y-1 overflow-y-auto">
                        {evs.slice(-8).map((ev) => (
                          <li key={ev.id} className="font-mono text-[11px] text-slate-400">
                            <span className={ev.verified ? 'text-emerald-400' : 'text-amber-400'}>
                              [{ev.id}]
                            </span>{' '}
                            {ev.file_path}:{ev.start_line}-{ev.end_line}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {unresolved.length > 0 && (
                    <div>
                      <div className="font-medium text-amber-300">Unresolved ({unresolved.length})</div>
                      <ul className="mt-1 space-y-1 text-slate-400">
                        {unresolved.slice(0, 4).map((q, i) => (
                          <li key={i}>• {q}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              );
            })()}
          </div>
        </div>
      </div>
    </div>
  );
}
