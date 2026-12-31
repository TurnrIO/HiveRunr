import { Fragment, useState, useEffect, useCallback } from "react";
import { Link } from "react-router-dom";
import { api, listGraphs } from "../../api/client.js";
import { Approvals } from "../../components/Approvals.jsx";
import { FirstSteps } from "../../components/FirstSteps.jsx";
import { PageHeader } from "../../components/PageHeader.jsx";
import { ViewerBanner } from "../../components/ViewerBanner.jsx";
import { ReplayEditModal } from "../../components/ReplayEditModal.jsx";
import { RunStatus } from "../../components/RunStatus.jsx";
import { ScriptTag } from "../../components/ScriptTag.jsx";
import { TraceTable } from "../../components/TraceRow.jsx";
import { fmtDur, relativeTime } from "../../components/time.js";
import { useResilientLoad } from "../../components/useResilientLoad.js";
import { useAuth } from "../../contexts/AuthContext.jsx";
import { useWorkspace } from "../../contexts/WorkspaceContext.jsx";

/** Input, outcome and steps of one run, shown when its row is opened. */
function RunDetails({ run }) {
  const block = (title, value) => (
    <div style={{ marginBottom: 12 }}>
      <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>{title}</div>
      <pre className="log-content" style={{ maxHeight: 220 }}>
        {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
  const payload = run.initial_payload;
  return (
    <>
      {payload && Object.keys(payload).length > 0 && block("Input", payload)}
      {run.result?.error ? block("Error", run.result.error) : run.result?.output && block("Output", run.result.output)}
      {run.traces?.length > 0
        ? <TraceTable traces={run.traces} />
        : <div className="theme-subtle" style={{ fontSize: 12 }}>No steps were recorded for this run.</div>}
    </>
  );
}

export function Dashboard({ showToast }) {
  const { currentUser: user } = useAuth();
  const { activeWorkspace } = useWorkspace();
  const [metrics, setMetrics]       = useState(null);   // server-side accurate stats
  const [runs, setRuns]             = useState([]);      // last 10 runs for the feed
  const [workflows, setWfs]         = useState([]);
  const [graphs, setGraphs]         = useState([]);
  const [expandedRunId, setExpanded] = useState(null);
  const [replayEdit, setReplayEdit] = useState(null);
  const [queue, setQueue]           = useState(null);
  const fetchDashboard = useCallback(async () => {
    const [m, r, g] = await Promise.all([
      api("GET", "/api/metrics"),
      api("GET", "/api/runs?page_size=10"),
      listGraphs(),
    ]);
    return {
      metrics: m,
      runs: r.runs ?? r,
      graphs: g,
    };
  }, []);

  const { load, loading, loadError } = useResilientLoad(fetchDashboard, {
    onSuccess: ({ metrics, runs, graphs }) => {
      setMetrics(metrics);
      setRuns(runs);
      setGraphs(graphs);
    },
    onHardError: (e) => {
      setMetrics(null);
      setRuns([]);
      setGraphs([]);
      showToast(e.message, "error");
    },
    getErrorMessage: (e) => e.message || "Failed to load dashboard",
  });

  const loadQueue = useCallback(async () => {
    try { setQueue(await api("GET", "/api/runs/queue")); }
    catch { /* queue is optional */ }
  }, []);

  useEffect(() => {
    load();
    loadQueue();
    const t1 = setInterval(() => load({ silent: true, clearError: false }), 5000);
    const t2 = setInterval(loadQueue, 10000);
    return () => { clearInterval(t1); clearInterval(t2); };
  }, [load, loadQueue]);

  // Viewers can't see the Python workflows
  const maySeeWfs = !!user && user.role !== "viewer";
  const loadWfs = useCallback(async () => {
    try { setWfs(await api("GET", "/api/workflows") || []); }
    catch { /* keep the last known list; it is tried again shortly */ }
  }, []);
  useEffect(() => {
    if (!maySeeWfs) return;
    loadWfs();
    const t = setInterval(loadWfs, 5000);
    return () => clearInterval(t);
  }, [maySeeWfs, loadWfs]);

  const activeCount = runs.filter(r => r.status === "running" || r.status === "queued").length;

  async function toggleWf(name) {
    try { await api("POST", `/api/workflows/${name}/toggle`); await loadWfs(); showToast("Toggled"); }
    catch (e) { showToast(e.message, "error"); }
  }
  async function runWf(name) {
    try { await api("POST", `/api/workflows/${name}/run`, { payload: {} }); await load({ silent: true }); showToast("Queued!"); }
    catch (e) { showToast(e.message, "error"); }
  }
  async function cancelRun(id) {
    try { await api("POST", `/api/runs/${id}/cancel`); await load({ silent: true }); showToast("Cancelled"); }
    catch (e) { showToast(e.message, "error"); }
  }
  async function replayRun(id) {
    try { await api("POST", `/api/runs/${id}/replay`); await load({ silent: true }); showToast("Queued for replay"); }
    catch (e) { showToast(e.message, "error"); }
  }
  async function openReplayEdit(id) {
    try {
      const data = await api("GET", `/api/runs/${id}/payload`);
      setReplayEdit({ runId: id, payload: JSON.stringify(data.payload || {}, null, 2) });
    } catch (e) { showToast(e.message, "error"); }
  }
  async function submitReplayEdit(runId, payloadStr) {
    try {
      let payload;
      try { payload = JSON.parse(payloadStr); }
      catch { showToast("Invalid JSON payload", "error"); return; }
      await api("POST", `/api/runs/${runId}/replay`, { payload });
      await load({ silent: true });
      showToast("Queued for replay with custom payload");
      setReplayEdit(null);
    } catch (e) { showToast(e.message, "error"); }
  }

  async function runFlow(g) {
    try { await api("POST", `/api/graphs/${g.id}/run`, { payload: {} }); await load({ silent: true }); showToast(`Queued: ${g.name}`); }
    catch (e) { showToast(e.message, "error"); }
  }

  const runTime = r => ["queued", "running", "retrying"].includes(r.status) ? null : new Date(r.updated_at) - new Date(r.created_at);
  const ro = user?.role === "viewer";
  // Pinned flows first, then the user's own, then the examples
  const rank = g => g.pinned ? 0 : g.is_example ? 2 : 1;
  const shownFlows = [...graphs].sort((a, b) => rank(a) - rank(b)).slice(0, 6);

  const STATS = [
    { label: "Runs, last 30 days", value: (metrics?.total ?? 0).toLocaleString() },
    { label: "Active now",         value: activeCount, color: "var(--info)" },
    { label: "Succeeded",          value: (metrics?.succeeded ?? 0).toLocaleString(), color: "var(--success)" },
    { label: "Failed",             value: (metrics?.failed ?? 0).toLocaleString(), color: "var(--danger)" },
    { label: "Average duration",   value: fmtDur(metrics?.avg_ms) },
  ];

  return (
    <div>
      <PageHeader title="Dashboard" beside={activeWorkspace && (
        <span className="theme-chip theme-chip-accent" title={`Workspace: ${activeWorkspace.name}`}>{activeWorkspace.name}</span>
      )}>
        {!ro && (
          <>
            <Link className="btn btn-ghost" to="/templates">From a template</Link>
            <a className="btn btn-primary" href="/canvas">+ New flow</a>
          </>
        )}
      </PageHeader>
      {ro && <ViewerBanner />}
      <Approvals every={10} showToast={showToast} />
      {user && !ro && metrics && <FirstSteps progress={`${metrics.succeeded}/${graphs.length}`} showToast={showToast} />}

      <div className="stat-grid">
        {STATS.map(s => (
          <div key={s.label} className="stat-card">
            <div className="stat-lbl">{s.color && <span className="dot" style={{ color: s.color }} />}{s.label}</div>
            <div className="stat-val">{s.value}</div>
          </div>
        ))}
      </div>

      <div className="dash-cols">
        <div className="card">
          <div className="card-head">
            <div className="card-title">Recent runs</div>
            <Link className="link" to="/logs">All runs</Link>
          </div>
          {loading ? (
            <div className="empty-state">Loading…</div>
          ) : loadError ? (
            <div className="empty-state">{loadError}</div>
          ) : runs.length === 0 ? (
            <div className="empty-state">
              <strong>Nothing has run yet</strong>
              Start a flow from the list, or begin with a template.
            </div>
          ) : (
            <table className="recent-runs">
              <thead><tr><th>Flow</th><th>Status</th><th>Started</th><th>Duration</th><th></th></tr></thead>
              <tbody>
                {runs.map(r => (
                  <Fragment key={r.id}>
                    <tr className="expandable-row" onClick={() => setExpanded(expandedRunId === r.id ? null : r.id)}>
                      <td>{r.flow_name || "Deleted flow"}{!r.graph_id && <ScriptTag script={r.workflow} />}</td>
                      <td><RunStatus run={r} /></td>
                      <td className="theme-subtle" title={new Date(r.created_at).toLocaleString()}>{relativeTime(r.created_at)}</td>
                      <td className="theme-subtle">{fmtDur(runTime(r))}</td>
                      <td onClick={e => e.stopPropagation()}>
                        <div style={{ display: "flex", gap: 4, justifyContent: "flex-end" }}>
                          {!ro && r.graph_id && r.flow_name && (
                            <>
                              <button className="btn btn-ghost btn-sm" onClick={() => replayRun(r.id)} title="Run again with the same input">Replay</button>
                              <button className="btn btn-ghost btn-sm" onClick={() => openReplayEdit(r.id)} title="Run again with changed input" aria-label="Replay with changed input">✏</button>
                            </>
                          )}
                          {!ro && (r.status === "queued" || r.status === "running") && (
                            <button className="btn btn-ghost btn-sm" onClick={() => cancelRun(r.id)}>Cancel</button>
                          )}
                        </div>
                      </td>
                    </tr>
                    {expandedRunId === r.id && (
                      <tr><td colSpan={5} style={{ background: "var(--bg-soft)" }}><RunDetails run={r} /></td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div>
          {!loading && !loadError && (
            <div className="card">
              <div className="card-head">
                <div className="card-title">Flows</div>
                <Link className="link" to="/graphs">All {graphs.length}</Link>
              </div>
              {shownFlows.map(g => (
                <div key={g.id} className="quick-row">
                  <a className="quick-link" href={`/canvas#graph-${g.id}`} title={g.name}>{g.name}</a>
                  {!g.enabled ? <span className="badge">off</span> : !ro && (
                    <button className="btn btn-success btn-sm" aria-label={`Run ${g.name}`} onClick={() => runFlow(g)}>▶ Run</button>
                  )}
                </div>
              ))}
              {graphs.length === 0 && <div className="empty-state" style={{ padding: "12px 0" }}>
                {ro ? "You do not have access to a flow yet. An admin can give it to you." : "No flows yet."}
              </div>}
            </div>
          )}
          {workflows.length > 0 && (
            <div className="card">
              <div className="card-title" style={{ marginBottom: 4 }}>Python workflows</div>
              {workflows.map(w => (
                <div key={w.name} className="quick-row">
                  <span title={w.name}>{w.name}</span>
                  {!ro && <button className="btn btn-ghost btn-sm" onClick={() => toggleWf(w.name)}>{w.enabled ? "Turn off" : "Turn on"}</button>}
                  {!ro && w.enabled && <button className="btn btn-success btn-sm" aria-label={`Run ${w.name}`} onClick={() => runWf(w.name)}>▶ Run</button>}
                </div>
              ))}
            </div>
          )}
          {queue && (
            <div className="card">
              <div className="card-title" style={{ marginBottom: 6 }}>Workers</div>
              {!queue.ok ? (
                <div style={{ fontSize: 12, color: "var(--warn)" }}>⚠ {queue.error || "Could not reach the queue"}</div>
              ) : (
                <>
                  <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
                    {queue.worker_count} online · {queue.active} running · {queue.reserved + queue.scheduled} waiting
                  </div>
                  {queue.workers.length > 1 && queue.workers.map(w => (
                    <div key={w.name} className="quick-row" style={{ fontSize: 12 }}>
                      <span title={w.name}>{w.name}</span>
                      <span className="theme-subtle">{w.active} running, {w.reserved} waiting</span>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {replayEdit && (
        <ReplayEditModal
          runId={replayEdit.runId}
          payload={replayEdit.payload}
          onClose={() => setReplayEdit(null)}
          onSubmit={submitReplayEdit}
        />
      )}
    </div>
  );
}
