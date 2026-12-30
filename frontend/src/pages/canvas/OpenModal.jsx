import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client.js";
import { ConfirmModal } from "../../components/ConfirmModal.jsx";
import { useFocusTrap } from "../../components/useFocusTrap.js";
import { TemplateGallery } from "../../components/TemplateGallery.jsx";

/**
 * OpenModal — file-picker / template gallery.
 *
 * Props:
 *   graphs        — array of graph objects from the API
 *   onClose       — close handler
 *   onSelect(g)   — open an existing graph
 *   onNew(name)   — create a new graph
 *   onDuplicate(g)
 *   onDelete(id, name)
 *   onRename(g)
 *   onTemplate(template) — called when a template is picked
 */
export function OpenModal({ graphs, onClose, onSelect, onNew, onDuplicate, onDelete, onRename, onTemplate, showToast }) {
  const [tab,              setTab]             = useState("flows");  // "flows" | "templates"
  const [name,             setName]            = useState("");
  const [search,           setSearch]          = useState("");
  const [busyId,           setBusyId]          = useState(null);
  const [confirmState,     setConfirmState]     = useState(null);
  const dialogRef = useRef(null);
  useFocusTrap(dialogRef, onClose);

  const q          = search.toLowerCase();
  const allFiltered = q
    ? graphs.filter(g => g.name.toLowerCase().includes(q) || (g.description || "").toLowerCase().includes(q))
    : graphs;
  const templates   = allFiltered.filter(g =>  g.is_example);
  const userFlows   = allFiltered.filter(g => !g.is_example);

  async function handleDuplicate(e, g) {
    e.stopPropagation();
    setBusyId(g.id);
    await onDuplicate(g);
    setBusyId(null);
  }

  function handleDelete(e, g) {
    e.stopPropagation();
    const msg = g.is_example
      ? `Delete example "${g.name}"?\nYou can restore it via ↺ Restore examples.\nThis cannot be undone.`
      : `Delete "${g.name}"?\nThis cannot be undone.`;
    setConfirmState({
      message: msg,
      confirmLabel: "Delete",
      fn: async () => {
        setBusyId(g.id);
        await onDelete(g.id, g.name);
        setBusyId(null);
      },
    });
  }

  async function handleRename(e, g) {
    e.stopPropagation();
    await onRename(g);
  }

  function nodeCount(g) {
    return ((g.graph_data?.nodes) || []).filter(n => n.type !== "note").length;
  }

  function renderRow(g, isTempl) {
    const busy = busyId === g.id;
    const nc   = nodeCount(g);
    return (
      <div key={g.id} className="graph-row" onClick={() => { if (!busy) onSelect(g); }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 2 }}>
            <span className="graph-row-name">{g.name}</span>
            {isTempl && <span className="tmpl-badge">EXAMPLE</span>}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {g.description && (
              <div className="graph-row-desc">
                {g.description.slice(0, 60)}{g.description.length > 60 ? "…" : ""}
              </div>
            )}
            <span style={{ fontSize: 10, color: "var(--text-muted-3)", flexShrink: 0 }}>
              {nc} node{nc !== 1 ? "s" : ""}
            </span>
          </div>
        </div>
        <span className="graph-row-badge" style={{ color: g.enabled ? "var(--success)" : "var(--danger)", marginRight: 6 }}>
          {g.enabled ? "●" : "○"}
        </span>
        <div className="graph-row-actions">
          <button className="btn-icon" title="Rename"    aria-label="Rename flow"    disabled={busy} onClick={e => handleRename(e, g)}>✏</button>
          <button className="btn-icon" title="Duplicate" aria-label="Duplicate flow" disabled={busy} onClick={e => handleDuplicate(e, g)}>📋</button>
          <button className="btn-icon danger" title="Delete" aria-label="Delete flow" disabled={busy} onClick={e => handleDelete(e, g)}>🗑</button>
        </div>
      </div>
    );
  }

  return (
    <>
      <div
        className="modal-overlay"
        onClick={e => { if (e.target.className === "modal-overlay") onClose(); }}
      >
        <div className="modal" role="dialog" aria-modal="true" aria-label="Flows" style={{ maxWidth: tab === "templates" ? 760 : 580 }} ref={dialogRef}>
          <h2>📂 Flows</h2>

          {/* Tab bar */}
          <div style={{ display: "flex", gap: 0, marginBottom: 14, borderBottom: "1px solid var(--border)" }}>
            {[["flows", "⚡ My Flows"], ["templates", "📦 Templates"]].map(([t, l]) => (
              <button
                key={t}
                onClick={() => setTab(t)}
                style={{
                  padding: "6px 16px", border: "none",
                  borderBottom: tab === t ? "2px solid #6366f1" : "2px solid transparent",
                  background: "none", color: tab === t ? "var(--accent-2)" : "var(--text-muted-2)",
                  cursor: "pointer", fontSize: 12,
                  fontWeight: tab === t ? 700 : 400, fontFamily: "inherit", marginBottom: -1,
                }}
              >
                {l}
              </button>
            ))}
          </div>

          {/* ══ My Flows tab ══ */}
          {tab === "flows" && (
            <>
              {/* Create new */}
              <div className="field-group" style={{ marginBottom: 10 }}>
                <div className="field-label">New flow</div>
                <div style={{ display: "flex", gap: 8 }}>
                  <input
                    className="field-input"
                    placeholder="Flow name…"
                    value={name}
                    onChange={e => setName(e.target.value)}
                    onKeyDown={e => { if (e.key === "Enter" && name.trim()) onNew(name.trim()); }}
                    style={{ flex: 1 }}
                  />
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={!name.trim()}
                    onClick={() => onNew(name.trim())}
                  >Create</button>
                </div>
              </div>

              {/* Search */}
              <div className="field-group" style={{ marginBottom: 6 }}>
                <input
                  className="field-input"
                  placeholder="🔍 Search flows…"
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                />
              </div>

              {/* Your Flows */}
              <div className="modal-section">
                ⚡ Your Flows{userFlows.length > 0 ? ` (${userFlows.length})` : ""}
              </div>
              {userFlows.length === 0 && !q
                ? <div className="your-flows-empty">No flows yet — create one above or start from a template.</div>
                : userFlows.length === 0 && q
                ? <div className="your-flows-empty">No matching flows.</div>
                : userFlows.map(g => renderRow(g, false))
              }

              {/* Examples */}
              {templates.length > 0 && (
                <>
                  <div className="modal-section templates">
                    📚 Examples{templates.length > 0 ? ` (${templates.length})` : ""}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginBottom: 8 }}>
                    Click to open, ✏ rename, or 📋 duplicate to make your own copy.
                  </div>
                  {templates.map(g => renderRow(g, true))}
                </>
              )}
            </>
          )}

          {/* ══ Templates tab ══ */}
          {tab === "templates" && (
            <>
              <TemplateGallery onChoose={onTemplate} />
            </>
          )}

          <div className="modal-btns" style={{ marginTop: 10 }}>
            <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
          </div>
        </div>
      </div>

      {confirmState && (
        <ConfirmModal
          message={confirmState.message}
          confirmLabel={confirmState.confirmLabel}
          onConfirm={() => { confirmState.fn(); setConfirmState(null); }}
          onCancel={() => setConfirmState(null)}
        />
      )}
    </>
  );
}
