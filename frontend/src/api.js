const API_BASE = (import.meta.env.VITE_API_BASE || '/api').replace(/\/$/, '');

async function handleJson(res) {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      detail = data.detail || data.message || detail;
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/health`);
  return handleJson(res);
}

export async function listInvestigations() {
  const res = await fetch(`${API_BASE}/investigations`);
  return handleJson(res);
}

export async function getInvestigation(id) {
  const res = await fetch(`${API_BASE}/investigations/${encodeURIComponent(id)}`);
  return handleJson(res);
}

export async function createInvestigation(repoUrl, bugDescription) {
  const res = await fetch(`${API_BASE}/investigations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ repo_url: repoUrl, bug_description: bugDescription }),
  });
  return handleJson(res);
}

export async function deleteInvestigation(id) {
  const res = await fetch(`${API_BASE}/investigations/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
  return handleJson(res);
}

export async function fetchEvaluationScenarios() {
  const res = await fetch(`${API_BASE}/evaluation/scenarios`);
  return handleJson(res);
}

export async function fetchLatestEvaluation() {
  const res = await fetch(`${API_BASE}/evaluation/latest`);
  return handleJson(res);
}

export async function fetchEvaluationRuns() {
  const res = await fetch(`${API_BASE}/evaluation/runs`);
  return handleJson(res);
}

export async function runEvaluationSuite(mode = 'retrieval_only', useEmbeddings = true) {
  const res = await fetch(`${API_BASE}/evaluation/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode, use_embeddings: useEmbeddings }),
  });
  return handleJson(res);
}

export function subscribeInvestigationStream(id, handlers) {
  const url = `${API_BASE}/investigations/${encodeURIComponent(id)}/stream`;
  const es = new EventSource(url);

  const bind = (eventName, fn) => {
    if (!fn) return;
    es.addEventListener(eventName, (e) => {
      try {
        fn(JSON.parse(e.data));
      } catch {
        fn(e.data);
      }
    });
  };

  bind('snapshot', handlers.onSnapshot);
  bind('status', handlers.onStatus);
  bind('indexed', handlers.onIndexed);
  bind('plan', handlers.onPlan);
  bind('step', handlers.onStep);
  bind('files', handlers.onFiles);
  bind('memory', handlers.onMemory);
  bind('report', handlers.onReport);
  bind('error', handlers.onErrorEvent);
  bind('done', (data) => {
    if (handlers.onDone) handlers.onDone(data);
    es.close();
  });

  es.onerror = () => {
    // EventSource will auto-reconnect unless closed by 'done'
    if (handlers.onConnectionError) handlers.onConnectionError();
  };

  return () => es.close();
}
