import React, { useState } from 'react';
import {
  AlertCircle,
  Brain,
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

const STAGES = [
  { id: 'cloning', label: 'Clone repo' },
  { id: 'indexing', label: 'Index code' },
  { id: 'investigating', label: 'Investigate' },
  { id: 'completed', label: 'Report ready' },
];

const TOOL_LABELS = {
  search_code: 'Search Code',
  read_file: 'Read File',
  search_symbol: 'Find Symbol',
  get_git_history: 'Git History',
  get_commit_diff: 'Commit Diff',
  find_dependencies: 'Dependencies',
  search_tests: 'Search Tests',
};

function stageIndex(status) {
  if (status === 'completed') return 4;
  if (status === 'synthesizing') return 3;
  if (status === 'investigating') return 2;
  if (status === 'indexing') return 1;
  if (status === 'cloning' || status === 'pending') return 0;
  return -1;
}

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
  const [railTab, setRailTab] = useState('files');

  if (!investigation) return null;

  const isRunning = !['completed', 'failed'].includes(investigation.status);
  const currentStage = stageIndex(investigation.status);
  const progressPct = Math.min(
    100,
    Math.round(((investigation.tool_call_count || 0) / (investigation.max_tool_calls || 12)) * 100)
  );

  const toggleStep = (num) => {
    setExpandedSteps((prev) => ({ ...prev, [num]: !prev[num] }));
  };

  const mem = investigation.memory_state || {};
  const hyps = mem.hypotheses || [];
  const evs = mem.evidence || [];
  const unresolved = mem.unresolved_questions || [];
  const files = investigation.files_inspected || [];

  return (
    <div className="space-y-6">
      {/* Header + 4-Step Progress Stepper */}
      <div className="card p-6 space-y-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-mono text-lg font-semibold text-white">
                {investigation.repo_name}
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize ${
                  investigation.status === 'completed'
                    ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                    : investigation.status === 'failed'
                    ? 'border-rose-500/25 bg-rose-500/10 text-rose-300'
                    : 'border-sky-500/25 bg-sky-500/10 text-sky-300'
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
            <button type="button" onClick={onViewReport} className="btn-primary shrink-0 text-xs px-4 py-2">
              View Final Report
            </button>
          )}
        </div>

        {/* Visual Stepper */}
        {investigation.status !== 'failed' && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 pt-1">
            {STAGES.map((stage, idx) => {
              const done = currentStage > idx || investigation.status === 'completed';
              const active = !done && currentStage === idx;
              return (
                <div
                  key={stage.id}
                  className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-xs transition ${
                    done
                      ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
                      : active
                      ? 'border-sky-500/30 bg-sky-500/10 text-sky-200'
                      : 'border-white/[0.06] bg-surface-950/60 text-slate-500'
                  }`}
                >
                  {done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  ) : active ? (
                    <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-sky-400" />
                  ) : (
                    <span className="h-3.5 w-3.5 shrink-0 rounded-full border border-slate-600" />
                  )}
                  <span className="font-medium truncate">{stage.label}</span>
                </div>
              );
            })}
          </div>
        )}

        {/* Compact Stats Bar */}
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-white/[0.06] pt-4 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <span>Tool budget:</span>
            <span className="font-mono font-semibold text-white">
              {investigation.tool_call_count}/{investigation.max_tool_calls}
            </span>
            <div className="h-1.5 w-20 overflow-hidden rounded-full bg-surface-800">
              <div
                className="h-full rounded-full bg-emerald-500 transition-all"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
          <div>
            Indexed: <span className="font-mono text-slate-200">{investigation.indexed_files_count || 0}</span> files
          </div>
          <div>
            Inspected: <span className="font-mono text-slate-200">{files.length}</span> files
          </div>
          <div>
            Cache hits: <span className="font-mono text-slate-200">{investigation.tool_cache_hits || 0}</span>
          </div>
        </div>

        {investigation.error_message && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/25 bg-rose-500/10 p-3.5 text-xs text-rose-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <div>
              <p className="font-semibold text-rose-100">Investigation failed</p>
              <p className="mt-0.5 break-words">{investigation.error_message}</p>
            </div>
          </div>
        )}
      </div>

      {/* Activity Feed + Compact Right Rail */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Steps Timeline */}
        <div className="space-y-3 lg:col-span-2">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-sm font-semibold text-white">Agent Activity</h2>
            <span className="text-xs text-slate-500">
              {(investigation.steps || []).length} steps
            </span>
          </div>

          {(investigation.steps || []).length === 0 ? (
            <div className="card p-10 text-center text-sm text-slate-400">
              {isRunning ? (
                <div className="flex flex-col items-center gap-2.5">
                  <Loader2 className="h-5 w-5 animate-spin text-emerald-400" />
                  <span>Preparing workspace and indexing files...</span>
                </div>
              ) : (
                'No steps recorded.'
              )}
            </div>
          ) : (
            <div className="space-y-2">
              {investigation.steps.map((step) => {
                const isExpanded = !!expandedSteps[step.step_number];
                const hasDetails = !!(step.tool_args || step.tool_result);
                return (
                  <div
                    key={`${step.step_number}-${step.type}`}
                    className="card overflow-hidden"
                  >
                    <button
                      type="button"
                      onClick={() => hasDetails && toggleStep(step.step_number)}
                      className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition ${
                        hasDetails ? 'hover:bg-white/[0.03] cursor-pointer' : 'cursor-default'
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-surface-800 font-mono text-[11px] text-slate-400">
                          {step.step_number}
                        </span>
                        {step.tool_name ? (
                          <ToolIcon name={step.tool_name} />
                        ) : step.type === 'error' ? (
                          <XCircle className="h-4 w-4 shrink-0 text-rose-400" />
                        ) : (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-sky-400" />
                        )}
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-slate-100">
                            {step.title}
                          </div>
                          {step.tool_name && (
                            <div className="text-[11px] text-slate-500">
                              {TOOL_LABELS[step.tool_name] || step.tool_name} ·{' '}
                              {step.type === 'tool_call' ? 'requested' : 'completed'}
                            </div>
                          )}
                        </div>
                      </div>

                      {hasDetails && (
                        <span className="shrink-0 text-slate-500">
                          {isExpanded ? (
                            <ChevronDown className="h-4 w-4" />
                          ) : (
                            <ChevronRight className="h-4 w-4" />
                          )}
                        </span>
                      )}
                    </button>

                    {isExpanded && hasDetails && (
                      <div className="space-y-3 border-t border-white/[0.06] bg-surface-950/90 p-4">
                        {step.tool_args && Object.keys(step.tool_args).length > 0 && (
                          <div>
                            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                              Input
                            </div>
                            <pre className="overflow-x-auto rounded-xl bg-surface-900 p-3 font-mono text-xs text-sky-300">
                              {JSON.stringify(step.tool_args, null, 2)}
                            </pre>
                          </div>
                        )}
                        {step.tool_result && (
                          <div>
                            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                              Output
                            </div>
                            <pre className="max-h-72 overflow-auto rounded-xl bg-surface-900 p-3 font-mono text-xs text-slate-300">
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

        {/* Clean Tabbed Context Rail */}
        <div className="space-y-3">
          <div className="flex items-center gap-1 rounded-xl border border-white/[0.08] bg-surface-900 p-1">
            <button
              type="button"
              onClick={() => setRailTab('files')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition ${
                railTab === 'files'
                  ? 'bg-white/[0.1] text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <FileCode2 className="h-3.5 w-3.5" />
              Files ({files.length})
            </button>
            <button
              type="button"
              onClick={() => setRailTab('memory')}
              className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition ${
                railTab === 'memory'
                  ? 'bg-white/[0.1] text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Brain className="h-3.5 w-3.5" />
              Memory ({hyps.length + evs.length})
            </button>
          </div>

          <div className="card p-4">
            {railTab === 'files' ? (
              files.length === 0 ? (
                <p className="py-6 text-center text-xs text-slate-500">
                  No files inspected yet.
                </p>
              ) : (
                <ul className="max-h-[420px] space-y-1.5 overflow-y-auto">
                  {files.map((file) => (
                    <li
                      key={file}
                      className="flex items-center gap-2 rounded-lg bg-surface-950/70 px-3 py-2 font-mono text-xs text-slate-300"
                    >
                      <FileCode2 className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                      <span className="truncate">{file}</span>
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <div className="space-y-4 text-xs">
                <div>
                  <div className="mb-1.5 font-medium text-slate-300">
                    Hypotheses ({hyps.length})
                  </div>
                  {hyps.length === 0 ? (
                    <p className="text-slate-500">None recorded yet.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {hyps.slice(-5).map((h) => (
                        <li key={h.id} className="rounded-lg bg-surface-950/70 p-2.5 text-slate-300 leading-relaxed">
                          <span
                            className={`mr-1.5 rounded px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                              h.status === 'supported'
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : h.status === 'rejected'
                                ? 'bg-rose-500/20 text-rose-300'
                                : 'bg-sky-500/20 text-sky-300'
                            }`}
                          >
                            {h.status}
                          </span>
                          {h.statement}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 font-medium text-slate-300">
                    Evidence ({evs.length})
                  </div>
                  {evs.length === 0 ? (
                    <p className="text-slate-500">No evidence collected yet.</p>
                  ) : (
                    <ul className="max-h-48 space-y-1 overflow-y-auto">
                      {evs.slice(-10).map((ev) => (
                        <li key={ev.id} className="truncate font-mono text-[11px] text-slate-400">
                          <span className={ev.verified ? 'text-emerald-400' : 'text-amber-400'}>
                            {ev.id}
                          </span>{' '}
                          {ev.file_path}:{ev.start_line}-{ev.end_line}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {unresolved.length > 0 && (
                  <div>
                    <div className="mb-1.5 font-medium text-amber-300">
                      Open questions
                    </div>
                    <ul className="space-y-1 text-slate-400">
                      {unresolved.slice(0, 4).map((q, i) => (
                        <li key={i}>• {q}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
