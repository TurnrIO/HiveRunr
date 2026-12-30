import { Fragment, useState, useEffect, useCallback, useRef } from "react";
import { api } from "../../api/client.js";
import { PageHeader } from "../../components/PageHeader.jsx";
import { RunStatus } from "../../components/RunStatus.jsx";
import { TraceTable } from "../../components/TraceRow.jsx";
import { ScriptTag } from "../../components/ScriptTag.jsx";
import { ReplayEditModal } from "../../components/ReplayEditModal.jsx";
import { fmtDur } from "../../components/time.js";
import { useAuth } from "../../contexts/AuthContext.jsx";

function fmtTs(ts) {
  if (!ts) return "—";
  try { return new Date(ts).toLocaleString(); } catch { return ts; }
}
export function Logs({ showToast }) {
  const { currentUser: user } = useAuth();
  const ro = user?.role === "viewer";
  const [runs, setRuns]               = useState([]);
  const [total, setTotal]             = useState(0);
  const [page, setPage]               = useState(1);
  const [pages, setPages]             = useState(1);
  const PAGE_SIZE                     = 50;
  const [loading, setLoading]         = useState(true);
  const [loadError, setLoadError]     = useState("");
  const [selected, setSelected]       = useState(null);
  const [checked, setChecked]         = useState(new Set());
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [search, setSearch]           = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [statusFilter, setStatus]     = useState("all");
  const [replayEdit, setReplayEdit]   = useState(null);
  const [editingNoteId, setEditingNoteId] = useState(null);
  const [noteText, setNoteText]       = useState("");
  const [savedFilters, setSavedFilters] = useState(() => {
    try { return JSON.parse(localStorage.getItem("hr_log_filters") || "[]"); } catch { return []; }
  });
  const [showSaveFilter, setShowSaveFilter] = useState(false);
  const [filterName, setFilterName]   = useState("");
  const hasDataRef                    = useRef(false);

  const load = useCallback(async (pg, st, sq, { silent = false } = {}) => {
    if (!silent || !hasDataRef.current) setLoading(true);
    try {
      const params = new URLSearchParams({ page: pg, page_size: PAGE_SIZE });
      if (st && st !== "all") params.set("status", st);
      if (sq) params.set("q", sq);
      const data = await api("GET", `/api/runs?${params}`);
      setRuns(data.runs ?? data);
      setTotal(data.total ?? (data.runs ?? data).length);
      setPage(data.page ?? pg);
      setPages(data.pages ?? 1);
      setLoadError("");
      hasDataRef.current = true;
    } catch (e) {
      if (silent && hasDataRef.current) {
        return;
      }
      if (!silent) {
        showToast(e.message, "error");
      }
      setRuns([]);
      setTotal(0);
      setPage(pg);
      setPages(1);
      setSelected(null);
      setLoadError(e.message || "Failed to load run logs");
      hasDataRef.current = false;
    } finally {
      if (!silent || !hasDataRef.current) {
        setLoading(false);
      }
    }
  }, [showToast]);

  useEffect(() => { load(1, statusFilter, search); }, [load]); 

  const handleStatusChange = val => {
    setStatus(val); setPage(1); setSelected(null); setChecked(new Set());
    load(1, val, search);
  };
  const handleSearch = val => {
    setSearch(val); setPage(1); setSelected(null); setChecked(new Set());
    load(1, statusFilter, val);
  };
  const goToPage = pg => {
    setPage(pg); setSelected(null); setChecked(new Set());
    load(pg, statusFilter, search);
  };

  const toggleCheck = (id, e) => {
    e.stopPropagation();
    setChecked(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };
  const allChecked = runs.length > 0 && runs.every(r => checked.has(r.id));
  const toggleAll  = () => setChecked(allChecked ? new Set() : new Set(runs.map(r => r.id)));

  const bulkDelete = async () => {
    if (!checked.size) return;
    setBulkDeleting(true);
    try {
      const res = await api("POST", "/api/runs/bulk-delete", { ids: [...checked] });
      showToast(`Deleted ${res.deleted} run${res.deleted !== 1 ? "s" : ""}`);
      setChecked(new Set());
      if (selected && checked.has(selected)) setSelected(null);
      await load(page, statusFilter, search, { silent: true });
    } catch (e) { showToast(e.message, "error"); }
    setBulkDeleting(false);
  };

  async function replayRun(id) {
    try { await api("POST", `/api/runs/${id}/replay`); await load(page, statusFilter, search, { silent: true }); showToast("Queued for replay"); }
    catch (e) { showToast(e.message, "error"); }
  }
  async function cancelRun(id) {
    try {
      await api("POST", `/api/runs/${id}/cancel`);
      await load(page, statusFilter, search, { silent: true });
      showToast("Cancelled");
    } catch (e) { showToast(e.message, "error"); }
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
      await load(page, statusFilter, search, { silent: true });
      showToast("Queued for replay with custom payload");
      setReplayEdit(null);
    } catch (e) { showToast(e.message, "error"); }
  }

  function openNoteEditor(r, e) {
    e.stopPropagation();
    setEditingNoteId(r.id);
    setNoteText(r.note || "");
  }
  async function saveNote(runId, text = noteText) {
    try {
      await api("PUT", `/api/runs/${runId}/note`, { note: text.trim() || null });
      setRuns(rs => rs.map(r => r.id === runId ? { ...r, note: text.trim() || null } : r));
      setEditingNoteId(null);
      showToast("Note saved");
    } catch (e) { showToast(e.message, "error"); }
  }

  function persistFilters(list) {
    setSavedFilters(list);
    try { localStorage.setItem("hr_log_filters", JSON.stringify(list)); } catch {}
  }
  function saveFilter() {
    const name = filterName.trim();
    if (!name) return;
    const entry = { name, status: statusFilter, q: search };
    persistFilters([...savedFilters.filter(f => f.name !== name), entry]);
    setFilterName(""); setShowSaveFilter(false);
    showToast(`Filter "${name}" saved`);
  }
  function applyFilter(f) {
    setStatus(f.status); setSearch(f.q); setSearchInput(f.q);
    setPage(1); setSelected(null); setChecked(new Set());
    load(1, f.status, f.q);
  }
  function deleteFilter(name) {
    persistFilters(savedFilters.filter(f => f.name !== name));
  }
  const hasActiveFilter = search || statusFilter !== "all";

  // The newest run is open until another one is chosen
  const selRun = runs.find(r => r.id === selected) || runs[0];
  const traces = selRun?.traces || [];

  return (
    <div>
      <PageHeader title="Runs" desc="Every run of a flow or script, with the input, output and duration of each step." />

      {/* Saved filter chips */}
      {(savedFilters.length > 0 || hasActiveFilter) && (
        <div style={{ display: "flex", gap: 6, marginBottom: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontSize: 11, color: "var(--text-muted-3)" }}>Saved:</span>
          {savedFilters.map(f => (
            <span key={f.name} style={{ display: "inline-flex", alignItems: "center", gap: 3,
              background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 12,
              fontSize: 11, padding: "2px 4px 2px 8px", cursor: "pointer", color: "var(--text-muted)" }}>
              <span onClick={() => applyFilter(f)} style={{ cursor: "pointer" }}>{f.name}</span>
              <button onClick={() => deleteFilter(f.name)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted-2)",
                         padding: "0 2px", fontSize: 11, lineHeight: 1 }} title="Remove">✕</button>
            </span>
          ))}
          {hasActiveFilter && (
            showSaveFilter ? (
              <span style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
                <input autoFocus value={filterName} onChange={e => setFilterName(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter") saveFilter(); if (e.key === "Escape") setShowSaveFilter(false); }}
                  placeholder="Filter name…"
                  style={{ fontSize: 11, padding: "2px 7px", background: "var(--bg-soft)", color: "var(--text)",
                           border: "1px solid var(--accent)", borderRadius: 6, width: 130 }} />
                <button className="btn btn-primary" style={{ fontSize: 11, padding: "2px 8px" }} onClick={saveFilter}>Save</button>
                <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 6px" }} onClick={() => setShowSaveFilter(false)}>✕</button>
              </span>
            ) : (
              <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px", color: "var(--text-muted-2)" }}
                onClick={() => { setShowSaveFilter(true); setFilterName(""); }}>
                + Save filter
              </button>
            )
          )}
        </div>
      )}

      {/* Filter bar */}
      <div style={{ display: "flex", gap: 8, marginBottom: 16, alignItems: "center", flexWrap: "wrap" }}>
        <input placeholder="Search by flow, script or run ID…" value={searchInput}
          onChange={e => setSearchInput(e.target.value)}
          onKeyDown={e => e.key === "Enter" && handleSearch(searchInput)}
          onBlur={() => handleSearch(searchInput)}
          style={{ maxWidth: 280, flex: "none" }} />
        <select value={statusFilter} onChange={e => handleStatusChange(e.target.value)} style={{ width: 130, flex: "none" }}>
          <option value="all">All statuses</option>
          <option value="succeeded">Succeeded</option>
          <option value="failed">Failed</option>
          <option value="dead">Dead (exhausted retries)</option>
          <option value="retrying">Retrying</option>
          <option value="running">Running</option>
          <option value="queued">Queued</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <button className="btn btn-ghost" aria-label="Refresh run logs"
          onClick={() => load(page, statusFilter, search, { silent: false })}>↻ Refresh</button>
        {checked.size > 0 && (
          <button className="btn btn-danger" style={{ marginLeft: 4 }} disabled={bulkDeleting} onClick={bulkDelete}>
            {bulkDeleting ? "Deleting…" : `Delete selected (${checked.size})`}
          </button>
        )}
        <span style={{ marginLeft: "auto", fontSize: 12, color: "var(--text-muted-2)" }}>{total} run{total !== 1 ? "s" : ""}</span>
      </div>

      <div className="runs-split" style={{ display: "grid", gridTemplateColumns: "minmax(260px,340px) 1fr", gap: 16, alignItems: "start" }}>
        {/* Run list + pagination */}
        <div>
          <div style={{ background: "var(--bg-elev)", border: "1px solid var(--border)", borderRadius: 10, overflow: "hidden" }}>
            {!ro && !loading && runs.length > 0 && (
              <div style={{ padding: "6px 14px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", gap: 8, background: "var(--bg-elev-2)" }}>
                <input type="checkbox" checked={allChecked} onChange={toggleAll}
                  style={{ width: 14, height: 14, cursor: "pointer", accentColor: "var(--accent)" }}
                  title={allChecked ? "Deselect all" : "Select all on this page"} />
                <span style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{allChecked ? "Deselect all" : "Select all"}</span>
                {checked.size > 0 && <span style={{ fontSize: 11, color: "var(--accent-2)", marginLeft: 4 }}>{checked.size} selected</span>}
              </div>
            )}
            {loading && <div className="empty-state" style={{ padding: "30px 0" }}>Loading…</div>}
            {!loading && loadError && <div className="empty-state" style={{ padding: "30px 0" }}>{loadError}</div>}
            {!loading && !loadError && runs.length === 0 && <div className="empty-state" style={{ padding: "30px 0" }}>No runs match.</div>}
              {runs.map(r => (
                <div key={r.id} onClick={() => setSelected(r.id)}
                style={{
                  padding: "10px 14px", borderBottom: "1px solid var(--border)", cursor: "pointer",
                  background: checked.has(r.id) ? "var(--accent-soft)" : selRun?.id === r.id ? "var(--bg-hover)" : "transparent",
                  borderLeft: `3px solid ${checked.has(r.id) || selRun?.id === r.id ? "var(--accent)" : "transparent"}`,
                  transition: "background .12s", display: "flex", gap: 10, alignItems: "flex-start",
                }}>
                {!ro && (
                  <input type="checkbox" checked={checked.has(r.id)}
                    onClick={e => toggleCheck(r.id, e)} onChange={() => {}}
                    style={{ marginTop: 3, flexShrink: 0, width: 14, height: 14, cursor: "pointer", accentColor: "var(--accent)" }} />
                )}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 3 }}>
                    <span style={{ fontWeight: 600, fontSize: 13, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {r.flow_name || "Deleted flow"}
                    </span>
                    {!r.graph_id && <ScriptTag script={r.workflow} />}
                    <div style={{ display: "flex", gap: 5, alignItems: "center", marginLeft: "auto", paddingLeft: 8 }}>
                      <RunStatus run={r} />
                      {!ro && <button
                        title={r.note ? "Edit note" : "Add note"}
                        aria-label={r.note ? "Edit note" : "Add note"}
                        onClick={e => openNoteEditor(r, e)}
                        style={{ background: "none", border: "none", cursor: "pointer", padding: "0 2px", fontSize: 13, color: r.note ? "var(--accent-2)" : "var(--text-muted-3)", lineHeight: 1 }}
                      >✎</button>}
                    </div>
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>
                    #{r.id} · {fmtTs(r.created_at)}
                    {(r.traces || []).length > 0 && (
                      <span style={{ marginLeft: 6 }}>{r.traces.length} step{r.traces.length !== 1 ? "s" : ""}</span>
                    )}
                  </div>
                  {r.note && editingNoteId !== r.id && (
                    <div style={{ fontSize: 11, color: "var(--text-muted)", fontStyle: "italic", marginTop: 3, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {r.note}
                    </div>
                  )}
                  {editingNoteId === r.id && (
                    <div onClick={e => e.stopPropagation()} style={{ marginTop: 6 }}>
                      <input
                        autoFocus
                        value={noteText}
                        onChange={e => setNoteText(e.target.value)}
                        onKeyDown={e => {
                          if (e.key === "Enter") saveNote(r.id);
                          if (e.key === "Escape") setEditingNoteId(null);
                        }}
                        placeholder="Add a note… (Enter to save, Esc to cancel)"
                        style={{ width: "100%", fontSize: 11, background: "var(--bg-soft)", color: "var(--text)", border: "1px solid var(--accent)", borderRadius: 4, padding: "3px 7px" }}
                      />
                      <div style={{ display: "flex", gap: 5, marginTop: 4 }}>
                        <button className="btn btn-primary" style={{ fontSize: 11, padding: "2px 8px" }} onClick={() => saveNote(r.id)}>Save</button>
                        <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px" }} onClick={() => setEditingNoteId(null)}>Cancel</button>
                        {r.note && <button className="btn btn-ghost" style={{ fontSize: 11, padding: "2px 8px", color: "var(--danger)" }} onClick={() => saveNote(r.id, "")}>Clear</button>}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          {pages > 1 && (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 10 }}>
              <button className="btn btn-ghost" style={{ padding: "3px 10px", fontSize: 12 }}
                disabled={page <= 1} onClick={() => goToPage(page - 1)}>‹ Prev</button>
              <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Page {page} of {pages}</span>
              <button className="btn btn-ghost" style={{ padding: "3px 10px", fontSize: 12 }}
                disabled={page >= pages} onClick={() => goToPage(page + 1)}>Next ›</button>
            </div>
          )}
        </div>

        {/* Trace detail */}
        <div>
          {!selRun ? (
            <div className="empty-state theme-empty-panel" style={{ paddingTop: 60 }}>
              Runs show up here with the result of each step.
            </div>
          ) : (
            <Fragment>
              <div className="card" style={{ marginBottom: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
                  <div>
                    <div style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", marginBottom: 4 }}>
                      {selRun.flow_name || "Deleted flow"} #{selRun.id}
                      {!selRun.graph_id && <ScriptTag script={selRun.workflow} />}{" "}
                      <RunStatus run={selRun} />
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>
                      {fmtTs(selRun.created_at)}
                      {selRun.updated_at && selRun.status !== "running" && selRun.status !== "queued" && (
                        <> · took {fmtDur(new Date(selRun.updated_at) - new Date(selRun.created_at))}</>
                      )}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                    {!ro && (selRun.status === "queued" || selRun.status === "running") && (
                      <button className="btn btn-ghost btn-sm" onClick={() => cancelRun(selRun.id)}>Cancel</button>
                    )}
                    {!ro && selRun.graph_id && selRun.flow_name && (
                      <Fragment>
                        <button className="btn btn-ghost btn-sm" style={{ fontSize: 11 }}
                          onClick={() => replayRun(selRun.id)} title="Re-run with original payload">Replay</button>
                        <button className="btn btn-ghost btn-sm" style={{ fontSize: 11 }}
                          onClick={() => openReplayEdit(selRun.id)} title="Re-run with custom payload">Replay with changes…</button>
                      </Fragment>
                    )}
                  </div>
                </div>
                {selRun.retry_count > 0 && (
                  <div style={{ marginTop: 8, fontSize: 12, color: "var(--text-muted)" }}>
                    {selRun.status === "dead"
                      ? `⚠ Exhausted all ${selRun.retry_count} retry attempt${selRun.retry_count !== 1 ? "s" : ""}. Fix the error in the flow then re-run manually.`
                      : selRun.status === "retrying"
                      ? `↺ Retry attempt ${selRun.retry_count} in progress…`
                      : `↺ Succeeded after ${selRun.retry_count} retry attempt${selRun.retry_count !== 1 ? "s" : ""}`}
                  </div>
                )}
                {selRun.result?.error && (
                  <div style={{ marginTop: 8, padding: "8px 10px", background: "var(--danger-soft)", borderRadius: 6, fontSize: 12, color: "var(--danger)", fontFamily: "monospace", wordBreak: "break-word", border: "1px solid var(--danger-border)" }}>
                    {selRun.result.error}
                  </div>
                )}
                {selRun.note && (
                  <div style={{ marginTop: 8, padding: "6px 10px", background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 6, fontSize: 12, color: "var(--text-muted)", fontStyle: "italic" }}>
                    {selRun.note}
                  </div>
                )}
              </div>

              {traces.length === 0 ? (
                <div className="empty-state theme-empty-panel" style={{ padding: "30px 0" }}>
                  No trace data for this run.
                </div>
              ) : (
                <TraceTable traces={traces} />
              )}
            </Fragment>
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
