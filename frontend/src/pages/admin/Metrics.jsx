import { useState, useEffect, useCallback } from "react";
import { api } from "../../api/client.js";
import { DailyChart } from "../../components/DailyChart.jsx";
import { PageHeader } from "../../components/PageHeader.jsx";
import { RunStatus } from "../../components/RunStatus.jsx";
import { ScriptTag } from "../../components/ScriptTag.jsx";
import { fmtDur, relativeTime } from "../../components/time.js";
import { useResilientLoad } from "../../components/useResilientLoad.js";

const RANGE_OPTIONS = [
  { label: "7d",  days: 7  },
  { label: "14d", days: 14 },
  { label: "30d", days: 30 },
  { label: "90d", days: 90 },
];

/* ── Sort indicator ──────────────────────────────────────────────────────── */
function SortIcon({ col, sortBy, dir }) {
  if (sortBy !== col) return <span style={{ color: "var(--text-muted-3)", marginLeft: 3 }}>⇅</span>;
  return <span style={{ color: "var(--accent-2)", marginLeft: 3 }}>{dir === "asc" ? "↑" : "↓"}</span>;
}

const RUN_SERIES = [
  { key: "succeeded", label: "Succeeded", color: "var(--chart-ok)" },
  { key: "failed",    label: "Failed",    color: "var(--chart-bad)" },
];
const DURATION_SERIES = [{ key: "avg_ms", label: "Average", color: "var(--chart-ok)" }];

/* ── Per-flow performance table ─────────────────────────────────────────── */
function FlowTable({ flows, onOpen }) {
  const [sortBy, setSortBy] = useState("total");
  const [dir,    setDir]    = useState("desc");

  function toggleSort(col) {
    if (sortBy === col) setDir(d => d === "asc" ? "desc" : "asc");
    else { setSortBy(col); setDir("desc"); }
  }

  const sorted = [...flows].sort((a, b) => {
    const av = a[sortBy] ?? 0, bv = b[sortBy] ?? 0;
    return dir === "asc" ? (av > bv ? 1 : -1) : (av < bv ? 1 : -1);
  });

  const th = (col, label) => (
    <th onClick={() => toggleSort(col)}
        style={{ cursor: "pointer", whiteSpace: "nowrap", userSelect: "none" }}>
      {label}<SortIcon col={col} sortBy={sortBy} dir={dir} />
    </th>
  );

  function errColor(rate) {
    if (rate === 0) return "var(--success)";
    if (rate < 10)  return "var(--warn)";
    return "var(--danger)";
  }

  return (
    <div style={{ overflowX: "auto" }}>
      <table>
        <thead>
          <tr>
            <th style={{ minWidth: 160 }}>Flow</th>
            {th("total",      "Runs")}
            {th("error_rate", "Error %")}
            {th("avg_ms",     "Avg")}
            {th("p95_ms",     "P95")}
            {th("p99_ms",     "P99")}
            <th>Last run</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map(f => (
            <tr key={f.graph_id ?? `script:${f.script}`}
                style={{ cursor: f.graph_id ? "pointer" : "default" }}
                onClick={() => f.graph_id && onOpen && onOpen(f.graph_id)}>
              <td style={{ fontWeight: 500, maxWidth: 200, overflow: "hidden",
                           textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {f.flow_name}<ScriptTag script={f.script} />
              </td>
              <td>
                <span style={{ color: "var(--accent-2)" }}>{f.total}</span>
                {f.failed > 0 && (
                  <span style={{ color: "var(--danger)", fontSize: 10, marginLeft: 4 }}>
                    ({f.failed} ✗)
                  </span>
                )}
              </td>
              <td>
                <span style={{ color: errColor(f.error_rate), fontWeight: f.error_rate > 0 ? 600 : 400 }}>
                  {f.error_rate}%
                </span>
              </td>
              <td style={{ color: "var(--text-muted)" }}>{fmtDur(f.avg_ms)}</td>
              <td style={{ color: "var(--text-muted)" }}>{fmtDur(f.p95_ms)}</td>
              <td style={{ color: "var(--text-muted-2)" }}>{fmtDur(f.p99_ms)}</td>
              <td style={{ color: "var(--text-muted-2)", fontSize: 11 }}>{relativeTime(f.last_run)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ── Main page ───────────────────────────────────────────────────────────── */
export function Metrics({ showToast }) {
  const [summary,  setSummary]  = useState(null);
  const [daily,    setDaily]    = useState([]);
  const [flows,    setFlows]    = useState([]);
  const [days,     setDays]     = useState(30);
  const [tab,      setTab]      = useState("overview"); // "overview" | "flows"

  const fetchMetrics = useCallback(async () => {
    const [m, dailyData, flowData] = await Promise.all([
      api("GET", "/api/metrics"),
      api("GET", `/api/analytics/daily?days=${days}`),
      api("GET", `/api/analytics/flows?days=${days}`),
    ]);
    return { summary: m, daily: dailyData, flows: flowData };
  }, [days]);

  const { load, loading, loadError } = useResilientLoad(fetchMetrics, {
    onSuccess: ({ summary, daily, flows }) => {
      setSummary(summary);
      setDaily(daily);
      setFlows(flows);
    },
    onHardError: () => {
      setSummary(null);
      setDaily([]);
      setFlows([]);
    },
    getErrorMessage: (e) => e?.message === "Failed to fetch" ? "Failed to load metrics." : (e.message || "Failed to load metrics"),
  });

  useEffect(() => { load(); }, [days, load]);

  function openFlow(graphId) {
    sessionStorage.setItem("canvas_open_graph", graphId);
    window.open("/canvas", "_blank");
  }

  const sum = key => daily.reduce((n, d) => n + (d[key] || 0), 0);
  const total = sum("total");
  const finished = sum("succeeded") + sum("failed");

  const tabStyle = (t) => ({
    padding: "6px 14px", borderRadius: 6, border: "none", cursor: "pointer",
    fontSize: 13, fontWeight: 500,
    background: tab === t ? "var(--accent)" : "transparent",
    color:      tab === t ? "#fff"          : "var(--text-muted-2)",
    transition: "all .15s",
  });

  return (
    <div>
      <PageHeader title="Metrics" desc="How often flows run, how long they take and which ones fail.">
          {/* Tab switcher */}
          <div className="theme-pill-group">
            <button style={tabStyle("overview")} onClick={() => setTab("overview")}>Overview</button>
            <button style={tabStyle("flows")}    onClick={() => setTab("flows")}>Per flow</button>
          </div>
          {/* Range selector */}
          <div className="theme-pill-group">
            {RANGE_OPTIONS.map(o => (
              <button key={o.days}
                style={{
                  padding: "5px 10px", borderRadius: 5, border: "none", cursor: "pointer",
                  fontSize: 12, fontWeight: 500,
                  background: days === o.days ? "var(--accent)" : "transparent",
                  color:      days === o.days ? "#fff"          : "var(--text-muted-2)",
                }}
                onClick={() => setDays(o.days)}>
                {o.label}
              </button>
            ))}
          </div>
          <button className="btn btn-ghost btn-sm" onClick={() => load()} disabled={loading}
            title="Refresh">↺</button>
      </PageHeader>

      {loading && <div className="empty-state">Loading…</div>}
      {!loading && loadError && <div className="empty-state">{loadError}</div>}

      {!loading && !loadError && summary && tab === "overview" && (
        <>
          {/* ── Stat cards ── */}
          <div className="stat-grid">
            {[
              { label: "Runs", value: total.toLocaleString() },
              { label: "Succeeded", value: sum("succeeded").toLocaleString(), color: "var(--success)" },
              { label: "Failed", value: sum("failed").toLocaleString(), color: "var(--danger)" },
              { label: "Success rate", value: finished ? `${Math.round(sum("succeeded") / finished * 1000) / 10}%` : "—" },
              { label: "Average duration", value: fmtDur(total ? daily.reduce((n, d) => n + d.avg_ms * d.total, 0) / total : 0) },
            ].map(s => (
              <div key={s.label} className="stat-card">
                <div className="stat-lbl">{s.color && <span className="dot" style={{ color: s.color }} />}{s.label}</div>
                <div className="stat-val">{s.value}</div>
              </div>
            ))}
          </div>

          <div className="chart-pair">
            <div className="card">
              <div className="card-head">
                <div className="card-title">Runs per day</div>
                <div className="chart-legend">
                  {RUN_SERIES.map(s => <span key={s.key}><i className="chart-key" style={{ background: s.color }} />{s.label}</span>)}
                </div>
              </div>
              <DailyChart label="Runs per day" daily={daily} series={RUN_SERIES} />
            </div>
            <div className="card">
              <div className="card-head"><div className="card-title">Average duration per day</div></div>
              <DailyChart label="Average duration per day" daily={daily} series={DURATION_SERIES} format={ms => ms ? fmtDur(ms) : "0"} />
            </div>
          </div>

          {/* ── Flaky flows ── */}
          {(() => {
            const flaky = flows
              .filter(f => f.total >= 3 && f.error_rate > 5 && f.error_rate < 95)
              .sort((a, b) => Math.abs(a.error_rate - 50) - Math.abs(b.error_rate - 50))
              .slice(0, 5);
            if (!flaky.length) return null;
            return (
              <div className="card">
                <div className="card-title">Flaky flows
                  <span style={{ fontSize: 10, color: "var(--text-muted-2)", fontWeight: 400, marginLeft: 8 }}>
                    intermittently failing · {days}d
                  </span>
                </div>
                <table>
                  <thead><tr><th>Flow</th><th>Runs</th><th>Error %</th><th>Avg duration</th><th>Last run</th></tr></thead>
                  <tbody>
                    {flaky.map(f => (
                      <tr key={f.graph_id ?? `script:${f.script}`}
                          style={{ cursor: f.graph_id ? "pointer" : "default" }}
                          onClick={() => f.graph_id && openFlow(f.graph_id)}>
                        <td style={{ fontWeight: 500 }}>{f.flow_name}<ScriptTag script={f.script} /></td>
                        <td style={{ color: "var(--accent-2)" }}>{f.total}</td>
                        <td>
                          <span style={{
                            fontWeight: 600,
                            color: f.error_rate >= 40 ? "var(--danger)" : "var(--warn)",
                          }}>{f.error_rate}%</span>
                        </td>
                        <td style={{ color: "var(--text-muted)" }}>{fmtDur(f.avg_ms)}</td>
                        <td style={{ color: "var(--text-muted-2)", fontSize: 11 }}>{relativeTime(f.last_run)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          })()}

          {/* ── Top failing flows ── */}
          {(summary.top_failing || []).length > 0 && (
            <div className="card">
              <div className="card-title">Most failures, last 30 days</div>
              <table>
                <thead><tr><th>Flow</th><th>Failures</th></tr></thead>
                <tbody>
                  {(summary.top_failing || []).map((f, i) => (
                    <tr key={i}>
                      <td>{f.name}<ScriptTag script={f.script} /></td>
                      <td><span className="badge badge-failed">{f.failures}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* ── Recent runs ── */}
          {(summary.recent || []).length > 0 && (
            <div className="card">
              <div className="card-title">Recent runs</div>
              <table>
                <thead>
                  <tr><th>Flow</th><th>Status</th><th>Duration</th><th>Time</th></tr>
                </thead>
                <tbody>
                  {(summary.recent || []).map(r => (
                    <tr key={r.id}>
                      <td style={{ fontSize: 12 }}>{r.flow_name || "—"}</td>
                      <td><RunStatus run={r} /></td>
                      <td style={{ fontSize: 12 }}>{fmtDur(r.duration_ms)}</td>
                      <td style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{relativeTime(r.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {!loading && !loadError && tab === "flows" && (
        <>
          {flows.length === 0 ? (
            <div className="empty-state">No completed runs in the last {days} days.</div>
          ) : (
            <div className="card">
              <div className="card-title">
                Per flow
                <span style={{ fontSize: 10, color: "var(--text-muted-2)", marginLeft: 8, fontWeight: 400 }}>
                  {flows.length} flow{flows.length !== 1 ? "s" : ""} · last {days} days ·
                  click row to open in canvas
                </span>
              </div>
              <FlowTable flows={flows} onOpen={openFlow} />
            </div>
          )}
        </>
      )}
    </div>
  );
}
