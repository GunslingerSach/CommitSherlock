import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  BarChart3,
  FileSearch,
  Radar,
  Shield,
  Sparkles,
} from 'lucide-react';
import {
  createInvestigation,
  deleteInvestigation,
  fetchHealth,
  getInvestigation,
  listInvestigations,
  subscribeInvestigationStream,
} from './api.js';
import DashboardView from './components/DashboardView.jsx';
import WorkspaceView from './components/WorkspaceView.jsx';
import ReportView from './components/ReportView.jsx';
import EvaluationView from './components/EvaluationView.jsx';

export default function App() {
  // 'home' | 'investigation' | 'benchmarks'
  const [page, setPage] = useState('home');
  // 'activity' | 'report'
  const [invSubTab, setInvSubTab] = useState('activity');

  const [health, setHealth] = useState(null);
  const [investigations, setInvestigations] = useState([]);
  const [activeInv, setActiveInv] = useState(null);
  const [statusMessage, setStatusMessage] = useState('');
  const streamCleanupRef = useRef(null);

  const refreshList = useCallback(async () => {
    try {
      const items = await listInvestigations();
      setInvestigations(items || []);
    } catch (err) {
      console.error('Failed to list investigations:', err);
    }
  }, []);

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
    refreshList();

    return () => {
      if (streamCleanupRef.current) {
        streamCleanupRef.current();
      }
    };
  }, [refreshList]);

  const attachStream = useCallback(
    (invId) => {
      if (streamCleanupRef.current) {
        streamCleanupRef.current();
      }
      streamCleanupRef.current = subscribeInvestigationStream(invId, {
        onSnapshot: (snap) => {
          setActiveInv(snap);
        },
        onStatus: (data) => {
          if (data?.message) setStatusMessage(data.message);
          setActiveInv((prev) =>
            prev && prev.id === invId ? { ...prev, status: data.status } : prev
          );
        },
        onIndexed: (data) => {
          setActiveInv((prev) =>
            prev && prev.id === invId
              ? {
                  ...prev,
                  indexed_files_count: data.indexed_files_count,
                  indexed_chunks_count: data.indexed_chunks_count,
                }
              : prev
          );
        },
        onPlan: (data) => {
          setActiveInv((prev) =>
            prev && prev.id === invId ? { ...prev, plan: data.plan || [] } : prev
          );
        },
        onStep: (step) => {
          setActiveInv((prev) => {
            if (!prev || prev.id !== invId) return prev;
            const existing = prev.steps || [];
            if (existing.some((s) => s.step_number === step.step_number)) return prev;
            const toolCount =
              step.type === 'tool_call'
                ? (prev.tool_call_count || 0) + 1
                : prev.tool_call_count || 0;
            return {
              ...prev,
              steps: [...existing, step],
              tool_call_count: toolCount,
            };
          });
        },
        onFiles: (data) => {
          setActiveInv((prev) =>
            prev && prev.id === invId
              ? { ...prev, files_inspected: data.files_inspected || [] }
              : prev
          );
        },
        onMemory: (memory) => {
          setActiveInv((prev) =>
            prev && prev.id === invId
              ? {
                  ...prev,
                  memory_state: memory,
                  tool_cache_hits: memory?.cache_hits ?? prev.tool_cache_hits ?? 0,
                }
              : prev
          );
        },
        onReport: (report) => {
          setActiveInv((prev) =>
            prev && prev.id === invId ? { ...prev, report } : prev
          );
        },
        onErrorEvent: (data) => {
          setActiveInv((prev) =>
            prev && prev.id === invId
              ? { ...prev, error_message: data.message, status: 'failed' }
              : prev
          );
        },
        onDone: () => {
          refreshList();
          getInvestigation(invId)
            .then((finalRec) => setActiveInv(finalRec))
            .catch(() => {});
        },
      });
    },
    [refreshList]
  );

  const handleStartInvestigation = async (repoUrl, bugDescription) => {
    const rec = await createInvestigation(repoUrl, bugDescription);
    setActiveInv(rec);
    setStatusMessage('Cloning repository into an isolated workspace...');
    setInvSubTab('activity');
    setPage('investigation');
    refreshList();
    attachStream(rec.id);
  };

  const handleOpenInvestigation = async (invId, targetSubTab = 'activity') => {
    const rec = await getInvestigation(invId);
    setActiveInv(rec);
    setInvSubTab(rec.report && targetSubTab === 'report' ? 'report' : 'activity');
    setPage('investigation');
    if (!['completed', 'failed'].includes(rec.status)) {
      attachStream(invId);
    }
  };

  const handleDeleteInvestigation = async (invId) => {
    await deleteInvestigation(invId);
    if (activeInv?.id === invId) {
      if (streamCleanupRef.current) streamCleanupRef.current();
      setActiveInv(null);
      if (page === 'investigation') setPage('home');
    }
    refreshList();
  };

  const apiReady = !!health?.gemini_api_key_configured;

  return (
    <div className="min-h-screen text-slate-100 flex flex-col">
      {/* Clean Sticky Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-white/[0.07] bg-surface-950/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
          {/* Brand */}
          <button
            type="button"
            onClick={() => setPage('home')}
            className="flex items-center gap-2.5 text-left transition hover:opacity-90"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 ring-1 ring-emerald-500/30">
              <Shield className="h-4 w-4 text-emerald-400" />
            </div>
            <div className="leading-tight">
              <div className="text-sm font-semibold tracking-tight text-white">
                CommitSherlock
              </div>
              <div className="hidden text-[11px] text-slate-400 sm:block">
                AI Bug Investigator
              </div>
            </div>
          </button>

          {/* Primary Navigation — Only 2 clear destinations */}
          <nav className="flex items-center gap-1 rounded-xl border border-white/[0.08] bg-surface-900/90 p-1">
            <button
              type="button"
              onClick={() => setPage('home')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
                page === 'home' || page === 'investigation'
                  ? 'bg-white/[0.1] text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              Investigate
            </button>
            <button
              type="button"
              onClick={() => setPage('benchmarks')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
                page === 'benchmarks'
                  ? 'bg-white/[0.1] text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              Benchmarks
            </button>
          </nav>

          {/* Status Indicator */}
          <div className="flex items-center gap-2 rounded-full border border-white/[0.08] bg-surface-900/80 px-3 py-1.5 text-[11px]">
            <span
              className={`h-2 w-2 rounded-full ${
                !health
                  ? 'bg-slate-500'
                  : apiReady
                  ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.7)]'
                  : 'bg-amber-400'
              }`}
            />
            <span className="hidden text-slate-300 sm:inline">
              {!health
                ? 'Offline'
                : apiReady
                ? health.gemini_model
                : 'API key missing'}
            </span>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="mx-auto w-full max-w-6xl flex-1 px-5 py-8 sm:px-8 sm:py-10">
        {page === 'home' && (
          <DashboardView
            health={health}
            investigations={investigations}
            onStartInvestigation={handleStartInvestigation}
            onOpenInvestigation={handleOpenInvestigation}
            onDeleteInvestigation={handleDeleteInvestigation}
          />
        )}

        {page === 'investigation' && (
          <div className="space-y-6">
            {/* Simple Back + View Switcher Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setPage('home')}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 transition hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to all investigations
              </button>

              {activeInv && (
                <div className="flex items-center gap-1 rounded-xl border border-white/[0.08] bg-surface-900 p-1">
                  <button
                    type="button"
                    onClick={() => setInvSubTab('activity')}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
                      invSubTab === 'activity'
                        ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Radar className="h-3.5 w-3.5" />
                    Live Activity
                  </button>
                  <button
                    type="button"
                    onClick={() => setInvSubTab('report')}
                    disabled={!activeInv.report}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
                      invSubTab === 'report'
                        ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <FileSearch className="h-3.5 w-3.5" />
                    Final Report
                  </button>
                </div>
              )}
            </div>

            {invSubTab === 'activity' ? (
              <WorkspaceView
                investigation={activeInv}
                statusMessage={statusMessage}
                onViewReport={() => setInvSubTab('report')}
              />
            ) : (
              <ReportView investigation={activeInv} />
            )}
          </div>
        )}

        {page === 'benchmarks' && <EvaluationView health={health} />}
      </main>
    </div>
  );
}
