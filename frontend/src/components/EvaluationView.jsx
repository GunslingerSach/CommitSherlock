import React, { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Loader2,
  Play,
  ShieldCheck,
  Target,
  XCircle,
} from 'lucide-react';
import {
  fetchEvaluationScenarios,
  fetchLatestEvaluation,
  runEvaluationSuite,
} from '../api.js';

function pct(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return `${(val * 100).toFixed(1)}%`;
}

function MetricCard({ label, value, subtext, accent = 'emerald' }) {
  const accentMap = {
    emerald: 'text-emerald-300 border-emerald-500/20',
    sky: 'text-sky-300 border-sky-500/20',
    violet: 'text-violet-300 border-violet-500/20',
    amber: 'text-amber-300 border-amber-500/20',
    rose: 'text-rose-300 border-rose-500/20',
  };
  return (
    <div className={`rounded-xl border bg-surface-900 p-4 ${accentMap[accent] || accentMap.emerald}`}>
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
        {label}
      </div>
      <div className={`mt-2 font-mono text-2xl font-bold ${accentMap[accent]?.split(' ')[0]}`}>
        {value}
      </div>
      {subtext && <div className="mt-1 text-[11px] text-slate-500">{subtext}</div>}
    </div>
  );
}

export default function EvaluationView({ health }) {
  const [scenarios, setScenarios] = useState([]);
  const [latestRun, setLatestRun] = useState(null);
  const [mode, setMode] = useState('retrieval_only');
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([fetchEvaluationScenarios(), fetchLatestEvaluation()])
      .then(([sc, latest]) => {
        if (!active) return;
        setScenarios(sc || []);
        setLatestRun(latest || null);
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message || 'Failed to load evaluation data.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleRun = async () => {
    setError('');
    setRunning(true);
    try {
      const summary = await runEvaluationSuite(mode, true);
      setLatestRun(summary);
    } catch (err) {
      setError(err.message || 'Evaluation run failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Evaluation Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Real benchmark metrics computed against {scenarios.length || 12} reproducible Git debugging scenarios. Zero fabricated scores.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="rounded-xl border border-surface-700 bg-surface-900 px-3 py-2 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
          >
            <option value="retrieval_only">Retrieval + Git Diff Benchmark (Fast)</option>
            <option value="agent" disabled={!health?.gemini_api_key_configured}>
              Full Gemini Agent Benchmark {!health?.gemini_api_key_configured ? '(Needs API Key)' : ''}
            </option>
          </select>

          <button
            type="button"
            onClick={handleRun}
            disabled={running}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-surface-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {running ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Running {scenarios.length} Scenarios...
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" />
                Run Evaluation Suite
              </>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Automated Metrics Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          label="Scenarios (Pass / Fail)"
          value={
            latestRun
              ? `${latestRun.scenarios_tested} (${latestRun.passed_scenarios ?? 0}/${latestRun.failed_scenarios ?? 0})`
              : '0'
          }
          subtext={latestRun ? `Mode: ${latestRun.mode} · v${latestRun.prompt_version || '2.0.0'}` : 'Not run yet'}
          accent="sky"
        />
        <MetricCard
          label="Root Cause Accuracy"
          value={latestRun ? pct(latestRun.root_cause_accuracy) : '—'}
          subtext="Automated keyword/file check"
          accent="emerald"
        />
        <MetricCard
          label="Retrieval Recall@5"
          value={latestRun ? pct(latestRun.recall_at_5 ?? latestRun.file_identification_accuracy) : '—'}
          subtext="Expected file in top 5"
          accent="violet"
        />
        <MetricCard
          label="Citation Validity"
          value={latestRun ? pct(latestRun.citation_validity) : '—'}
          subtext="Verified on disk"
          accent="emerald"
        />
        <MetricCard
          label="Groundedness"
          value={latestRun ? pct(latestRun.groundedness ?? latestRun.citation_validity) : '—'}
          subtext="Verified claims / total"
          accent="emerald"
        />
        <MetricCard
          label="Tool Selection Acc."
          value={latestRun ? pct(latestRun.tool_selection_accuracy) : '—'}
          subtext="Expected tools invoked"
          accent="sky"
        />
        <MetricCard
          label="Unsupported Claims"
          value={latestRun ? pct(latestRun.unsupported_claim_rate) : '—'}
          subtext="Lower is better"
          accent={latestRun && latestRun.unsupported_claim_rate > 0 ? 'rose' : 'amber'}
        />
        <MetricCard
          label="Avg Efficiency"
          value={
            latestRun
              ? `${(latestRun.avg_tool_calls ?? 0).toFixed(1)} calls`
              : '—'
          }
          subtext={
            latestRun
              ? `Avg time: ${(latestRun.avg_investigation_time ?? 0).toFixed(2)}s`
              : 'No runs yet'
          }
          accent="violet"
        />
      </div>

      {/* Automated vs Human-Reviewed Note */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-surface-700 bg-surface-900/60 px-4 py-2.5 text-xs text-slate-400">
        <span>
          <strong className="text-emerald-300">Automated Metrics:</strong> Root cause accuracy, Recall@5, citation validity, groundedness, tool selection accuracy, unsupported claims, tool calls, and latency.
        </span>
        <span>
          <strong className="text-amber-300">Human-Reviewed:</strong> Fix quality &amp; hypothesis plausibility (marked <code className="font-mono">pending_review</code>).
        </span>
      </div>

      {/* Results Table */}
      {loading ? (
        <div className="rounded-xl border border-surface-700 bg-surface-900 p-10 text-center text-sm text-slate-400">
          <Loader2 className="mx-auto h-5 w-5 animate-spin text-emerald-400" />
          <p className="mt-2">Loading benchmark scenarios...</p>
        </div>
      ) : latestRun ? (
        <div className="overflow-hidden rounded-2xl border border-surface-700 bg-surface-900">
          <div className="flex items-center justify-between border-b border-surface-800 px-5 py-3.5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Activity className="h-4 w-4 text-emerald-400" />
              Latest Evaluation Run ({latestRun.id})
            </h2>
            <span className="text-xs text-slate-500">
              {new Date(latestRun.created_at).toLocaleString()}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-surface-950/70 text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-4 py-3">Scenario</th>
                  <th className="px-4 py-3">Expected File</th>
                  <th className="px-4 py-3">File Hit</th>
                  <th className="px-4 py-3">RC Match</th>
                  <th className="px-4 py-3">Relevance</th>
                  <th className="px-4 py-3">Citations</th>
                  <th className="px-4 py-3">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-800 text-slate-300">
                {(latestRun.results || []).map((r) => (
                  <tr key={r.scenario_id} className="hover:bg-surface-800/40">
                    <td className="px-4 py-3">
                      <div className="font-medium text-white">{r.title}</div>
                      <div className="font-mono text-[10px] text-slate-500">{r.scenario_id}</div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-sky-300">
                      {r.expected_files.join(', ')}
                    </td>
                    <td className="px-4 py-3">
                      {r.file_hit ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      ) : (
                        <XCircle className="h-4 w-4 text-rose-400" />
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {r.root_cause_match ? (
                        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
                          Match ({pct(r.root_cause_score)})
                        </span>
                      ) : (
                        <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                          Partial ({pct(r.root_cause_score)})
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono">{pct(r.retrieval_relevance)}</td>
                    <td className="px-4 py-3 font-mono">
                      {r.valid_citations}/{r.total_citations} ({pct(r.citation_validity)})
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-400">
                      {r.duration_seconds.toFixed(2)}s
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-surface-700 bg-surface-900/40 p-10 text-center">
          <Target className="mx-auto h-8 w-8 text-slate-600" />
          <p className="mt-2 text-sm text-slate-300">No evaluation runs recorded yet.</p>
          <p className="mt-1 text-xs text-slate-500">
            Click &ldquo;Run Evaluation Suite&rdquo; above to execute all {scenarios.length} scenarios and measure real metrics.
          </p>
        </div>
      )}

      {/* Scenario Catalog */}
      <div className="rounded-2xl border border-surface-700 bg-surface-900 p-5">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldCheck className="h-4 w-4 text-sky-400" />
          Benchmark Dataset ({scenarios.length} Scenarios)
        </h2>
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
          {scenarios.map((s) => (
            <div
              key={s.id}
              className="rounded-xl border border-surface-800 bg-surface-950/70 p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-white">{s.title}</span>
                <span className="font-mono text-[10px] text-slate-500">{s.id}</span>
              </div>
              <p className="mt-1 text-xs text-slate-400">{s.bug_description}</p>
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                {s.expected_files.map((f) => (
                  <span
                    key={f}
                    className="rounded bg-surface-800 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300"
                  >
                    {f}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
