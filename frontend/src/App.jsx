import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  FileSearch,
  Home,
  Radar,
  Shield,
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

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: Home },
  { id: 'workspace', label: 'Workspace', icon: Radar },
  { id: 'report', label: 'Final Report', icon: FileSearch },
  { id: 'evaluation', label: 'Evaluation', icon: BarChart3 },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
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
            prev && prev.id === invId
              ? { ...prev, status: data.status }
              : prev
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
    setStatusMessage('Initializing investigation...');
    setActiveTab('workspace');
    refreshList();
    attachStream(rec.id);
  };

  const handleOpenInvestigation = async (invId, targetTab = 'workspace') => {
    const rec = await getInvestigation(invId);
    setActiveInv(rec);
    setActiveTab(targetTab);
    if (!['completed', 'failed'].includes(rec.status)) {
      attachStream(invId);
    }
  };

  const handleDeleteInvestigation = async (invId) => {
    await deleteInvestigation(invId);
    if (activeInv?.id === invId) {
      if (streamCleanupRef.current) streamCleanupRef.current();
      setActiveInv(null);
    }
    refreshList();
  };

  return (
    <div className="flex min-h-screen bg-surface-950 text-slate-100">
      {/* Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-surface-800 bg-surface-900/90 md:flex">
        <div className="flex items-center gap-3 border-b border-surface-800 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 ring-1 ring-emerald-500/30">
            <Shield className="h-5 w-5 text-emerald-400" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">CommitSherlock</div>
            <div className="text-[11px] text-slate-400">AI Repo Investigator</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                    : 'text-slate-400 hover:bg-surface-800 hover:text-slate-200'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-surface-800 p-4 text-[11px] text-slate-500">
          <div className="flex items-center gap-2">
            <Activity className="h-3.5 w-3.5 text-emerald-400" />
            <span>
              {health ? `API online · max ${health.max_tool_calls} tools` : 'Connecting to API...'}
            </span>
          </div>
        </div>
      </aside>

      {/* Mobile Top Nav */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="flex items-center justify-between border-b border-surface-800 bg-surface-900 px-4 py-3 md:hidden">
          <div className="flex items-center gap-2">
            <Shield className="h-5 w-5 text-emerald-400" />
            <span className="text-sm font-bold text-white">CommitSherlock</span>
          </div>
          <div className="flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  title={item.label}
                  className={`rounded-lg p-2 ${
                    activeTab === item.id
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : 'text-slate-400'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </button>
              );
            })}
          </div>
        </header>

        {/* Main Content */}
        <main className="mx-auto w-full max-w-6xl flex-1 p-5 sm:p-8">
          {activeTab === 'dashboard' && (
            <DashboardView
              health={health}
              investigations={investigations}
              onStartInvestigation={handleStartInvestigation}
              onOpenInvestigation={handleOpenInvestigation}
              onDeleteInvestigation={handleDeleteInvestigation}
            />
          )}
          {activeTab === 'workspace' && (
            <WorkspaceView
              investigation={activeInv}
              statusMessage={statusMessage}
              onViewReport={() => setActiveTab('report')}
            />
          )}
          {activeTab === 'report' && <ReportView investigation={activeInv} />}
          {activeTab === 'evaluation' && <EvaluationView health={health} />}
        </main>
      </div>
    </div>
  );
}
