import React, { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Loader2,
  Play,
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

function MetricCard({ label, value, ratio, hint, barColor = 'bg-emerald-500' }) {
  return (
    <div className="card p-4 space-y-2.5">
      <div className="text-xs font-medium text-slate-400">{label}</div>
      <div className="font-mono text-2xl font-bold tracking-tight text-white">
        {value}
      </div>
      {typeof ratio === 'number' && !Number.isNaN(ratio) && (
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-800">
          <div
            className={`h-full rounded-full transition-all ${barColor}`}
            style={{ width: `${Math.max(0, Math.min(100, ratio * 100))}%` }}
          />
        </div>
      )}
      {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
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
        setError(err.message || 'Failed to load benchmark data.');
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
      setError(err.message || 'Benchmark run failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Benchmarks</h1>
          <p className="mt-1 text-sm text-slate-400">
            Real scores measured against {scenarios.length || 16} reproducible Git bug scenarios.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="rounded-xl border border-white/[0.1] bg-surface-900 px-3 py-2.5 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
          >
            <option value="retrieval_only">Fast Retrieval Benchmark</option>
            <option value="agent" disabled={!health?.gemini_api_key_configured}>
              Full Gemini Agent {!health?.gemini_api_key_configured ? '(Needs API Key)' : ''}
            </option>
          </select>

          <button type="button" onClick={handleRun} disabled={running} className="btn-primary text-xs px-4 py-2.5">
            {running ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Running...
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" />
                Run Benchmark
              </>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/25 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Clean KPI Grid */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          label="Passed Scenarios"
          value={
            latestRun ? `${latestRun.passed_scenarios ?? 0}/${latestRun.scenarios_tested}` : '—'
          }
          ratio={
            latestRun ? (latestRun.passed_scenarios ?? 0) / Math.max(1, latestRun.scenarios_tested) : undefined
          }
          hint={latestRun ? `Mode: ${latestRun.mode}` : 'Not run yet'}
          barColor="bg-emerald-500"
        />
        <MetricCard
          label="Root Cause Accuracy"
          value={latestRun ? pct(latestRun.root_cause_accuracy) : '—'}
          ratio={latestRun?.root_cause_accuracy}
          hint="Automated check"
          barColor="bg-emerald-500"
        />
        <MetricCard
          label="Retrieval Recall@5"
          value={latestRun ? pct(latestRun.recall_at_5 ?? latestRun.file_identification_accuracy) : '—'}
          ratio={latestRun?.recall_at_5 ?? latestRun?.file_identification_accuracy}
          hint="Right file in top 5"
          barColor="bg-sky-500"
        />
        <MetricCard
          label="Groundedness"
          value={latestRun ? pct(latestRun.groundedness ?? latestRun.citation_validity) : '—'}
          ratio={latestRun?.groundedness ?? latestRun?.citation_validity}
          hint={`Citations valid: ${latestRun ? pct(latestRun.citation_validity) : '—'}`}
          barColor="bg-violet-500"
        />
      </div>

      {/* Secondary Stats Strip */}
      {latestRun && (
        <div className="card flex flex-wrap items-center justify-between gap-4 px-5 py-3.5 text-xs text-slate-400">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
            <span>
              Tool accuracy:{' '}
              <strong className="font-mono text-white">{pct(latestRun.tool_selection_accuracy)}</strong>
            </span>
            <span>
              Unsupported claims:{' '}
              <strong className="font-mono text-emerald-300">{pct(latestRun.unsupported_claim_rate)}</strong>
            </span>
            <span>
              Avg calls:{' '}
              <strong className="font-mono text-white">{(latestRun.avg_tool_calls ?? 0).toFixed(1)}</strong>
            </span>
            <span>
              Avg time:{' '}
              <strong className="font-mono text-white">{(latestRun.avg_investigation_time ?? 0).toFixed(2)}s</strong>
            </span>
          </div>
          <span className="text-[11px] text-amber-300/90">
            Human review: pending_review
          </span>
        </div>
      )}

      {/* Results Table */}
      {loading ? (
        <div className="card p-12 text-center text-sm text-slate-400">
          <Loader2 className="mx-auto h-5 w-5 animate-spin text-emerald-400" />
          <p className="mt-2">Loading benchmarks...</p>
        </div>
      ) : latestRun ? (
        <div className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-3.5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Activity className="h-4 w-4 text-emerald-400" />
              Latest Run · <span className="font-mono text-xs text-slate-400">{latestRun.id}</span>
            </h2>
            <span className="text-[11px] text-slate-500">
              {new Date(latestRun.created_at).toLocaleString()}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-surface-950/60 text-[11px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Scenario</th>
                  <th className="px-4 py-3">Target File</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Recall@5</th>
                  <th className="px-4 py-3">Citations</th>
                  <th className="px-4 py-3 text-right">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05] text-slate-300">
                {(latestRun.results || []).map((r) => (
                  <tr key={r.scenario_id} className="transition hover:bg-white/[0.02]">
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-white">{r.title}</div>
                      <div className="font-mono text-[10px] text-slate-500">{r.scenario_id}</div>
                    </td>
                    <td className="px-4 py-3.5 font-mono text-[11px] text-sky-300">
                      {r.expected_files.join(', ')}
                    </td>
                    <td className="px-4 py-3.5">
                      {r.passed ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" /> Pass
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
                          <XCircle className="h-3 w-3" /> Partial
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 font-mono">{pct(r.recall_at_5 ?? (r.file_hit ? 1 : 0))}</td>
                    <td className="px-4 py-3.5 font-mono">
                      {r.valid_citations}/{r.total_citations}
                    </td>
                    <td className="px-4 py-3.5 text-right font-mono text-slate-400">
                      {r.duration_seconds.toFixed(2)}s
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="card p-12 text-center">
          <Target className="mx-auto h-8 w-8 text-slate-600" />
          <p className="mt-2 text-sm text-slate-300">No benchmark runs yet.</p>
          <p className="mt-1 text-xs text-slate-500">
            Click &ldquo;Run Benchmark&rdquo; above to score all {scenarios.length} scenarios.
          </p>
        </div>
      )}
    </div>
  );
}
