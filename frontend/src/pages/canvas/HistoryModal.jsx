import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client.js";
import { ConfirmModal } from "../../components/ConfirmModal.jsx";
import { useFocusTrap } from "../../components/useFocusTrap.js";

function fmtDate(iso) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

/**
 * HistoryModal — two-pane version history viewer with preview and restore.
 */
export function HistoryModal({ isOpen, onClose, graphId, showToast, onRestored }) {
  const [versions,      setVersions]      = useState([]);
  const [loading,       setLoading]       = useState(false);
  const [selected,      setSelected]      = useState(null);   // version object
  const [preview,       setPreview]       = useState(null);   // { nodes, edges }
  const [restoring,     setRestoring]     = useState(false);
  const [confirmState,  setConfirmState]  = useState(null);
  const dialogRef = useRef(null);
  useFocusTrap(dialogRef, onClose);

  useEffect(() => {
    if (!isOpen || !graphId) return;
    setSelected(null);
    setPreview(null);
    async function load() {
      setLoading(true);
      try {
        const v = await api("GET", `/api/graphs/${graphId}/versions`);
        setVersions(v || []);
      } catch (e) {
        setVersions([]);
        showToast(e.message, "error");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [isOpen, graphId, showToast]);

  async function selectVersion(v) {
    setSelected(v);
    setPreview(null);
    try {
      const detail = await api("GET", `/api/graphs/${graphId}/versions/${v.version}`);
      const gd = detail.graph_data || {};
      setPreview({ nodes: gd.nodes || [], edges: gd.edges || [] });
    } catch {
      setPreview({ nodes: [], edges: [] });
    }
  }

  function restore() {
    if (!selected) return;
    setConfirmState({
      message: `Restore to Version ${selected.version}? Unsaved changes will be lost.`,
      confirmLabel: "Restore",
      fn: async () => {
        setRestoring(true);
        try {
          const restored = await api("POST", `/api/graphs/${graphId}/versions/${selected.version}/restore`);
          showToast(`Restored to v${selected.version} ✓`);
          if (onRestored) onRestored(restored);
          onClose();
        } catch (e) {
          showToast(e.message, "error");
        } finally {
          setRestoring(false);
        }
      },
    });
  }

  if (!isOpen) return null;

  const nonNoteNodes = (preview?.nodes || []).filter(n => n.type !== "note");

  return (
    <>
      <div
        className="modal-overlay"
        onClick={e => { if (e.target.className === "modal-overlay") onClose(); }}
      >
        <div
          className="modal"
          style={{ maxWidth: 700, width: "95vw", padding: 0, overflow: "hidden" }}
          role="dialog"
          aria-modal="true"
          aria-label="Version History"
          ref={dialogRef}
        >
          <div style={{ display: "flex", height: 480 }}>

            {/* ── Left: version list ── */}
            <div style={{
              width: 230, flexShrink: 0, borderRight: "1px solid var(--border)",
              overflowY: "auto", display: "flex", flexDirection: "column",
            }}>
              <div style={{ padding: "16px 16px 10px", borderBottom: "1px solid var(--border)" }}>
                <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700 }}>📜 Version History</h2>
              </div>

              {loading ? (
                <div style={{ padding: 20, textAlign: "center", color: "var(--text-muted-2)", fontSize: 13 }}>
                  Loading…
                </div>
              ) : versions.length === 0 ? (
                <div style={{ padding: 20, textAlign: "center", color: "var(--text-muted-2)", fontSize: 13 }}>
                  No versions yet.
                </div>
              ) : (
                <div style={{ flex: 1, overflowY: "auto" }}>
                  {versions.map((v, idx) => {
                    const isCurrent = idx === 0;
                    const isSel     = selected?.version === v.version;
                    return (
                      <div
                        key={v.version}
                        onClick={() => selectVersion(v)}
                        style={{
                          padding: "10px 14px", cursor: "pointer",
                          borderBottom: "1px solid var(--border)",
                          background:   isSel ? "var(--accent-soft)" : "transparent",
                          borderLeft:   isSel ? "3px solid var(--accent)" : "3px solid transparent",
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 2 }}>
                          <span style={{ fontSize: 12, fontWeight: 600, color: isSel ? "var(--accent-2)" : "var(--text)" }}>
                            v{v.version}
                          </span>
                          {isCurrent && (
                            <span style={{
                              fontSize: 10, background: "var(--success-soft)", color: "var(--success)",
                              padding: "1px 5px", borderRadius: 3, fontWeight: 600,
                            }}>CURRENT</span>
                          )}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{fmtDate(v.saved_at)}</div>
                        {v.note && (
                          <div style={{
                            fontSize: 11, color: "var(--text-muted)", marginTop: 2,
                            overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                          }}>{v.note}</div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* ── Right: preview pane ── */}
            <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
              {!selected ? (
                <div style={{
                  flex: 1, display: "flex", alignItems: "center",
                  justifyContent: "center", color: "var(--text-muted-3)", fontSize: 13,
                }}>
                  ← Select a version to preview
                </div>
              ) : (
                <>
                  <div style={{ padding: "16px 18px 10px", borderBottom: "1px solid var(--border)" }}>
                    <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)", marginBottom: 2 }}>
                      Version {selected.version}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{fmtDate(selected.saved_at)}</div>
                    {selected.note && (
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>{selected.note}</div>
                    )}
                  </div>

                  <div style={{ flex: 1, overflowY: "auto", padding: "12px 18px" }}>
                    {!preview ? (
                      <div style={{ color: "var(--text-muted-2)", fontSize: 12 }}>Loading preview…</div>
                    ) : (
                      <>
                        <div style={{ display: "flex", gap: 16, marginBottom: 12 }}>
                          <div style={{ background: "var(--bg-soft)", borderRadius: 6, padding: "8px 14px", fontSize: 12 }}>
                            <span style={{ color: "var(--text-muted-2)" }}>Nodes </span>
                            <span style={{ color: "var(--text)", fontWeight: 600 }}>{nonNoteNodes.length}</span>
                          </div>
                          <div style={{ background: "var(--bg-soft)", borderRadius: 6, padding: "8px 14px", fontSize: 12 }}>
                            <span style={{ color: "var(--text-muted-2)" }}>Edges </span>
                            <span style={{ color: "var(--text)", fontWeight: 600 }}>{preview.edges.length}</span>
                          </div>
                        </div>
                        <div style={{
                          fontSize: 11, color: "var(--text-muted-2)", marginBottom: 6,
                          textTransform: "uppercase", letterSpacing: "0.5px",
                        }}>Nodes in this version</div>
                        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                          {nonNoteNodes.map(n => (
                            <div key={n.id} style={{
                              display: "flex", alignItems: "center", gap: 8,
                              padding: "5px 8px", background: "var(--bg-soft)", borderRadius: 5,
                            }}>
                              <span style={{
                                fontSize: 11, color: "var(--accent)", fontFamily: "monospace",
                                minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                              }}>
                                {n.data?.label || n.type}
                              </span>
                              <span style={{ fontSize: 10, color: "var(--text-muted-3)", marginLeft: "auto", whiteSpace: "nowrap" }}>
                                {n.type}
                              </span>
                            </div>
                          ))}
                          {nonNoteNodes.length === 0 && (
                            <div style={{ color: "var(--text-muted-3)", fontSize: 12 }}>No nodes</div>
                          )}
                        </div>
                      </>
                    )}
                  </div>

                  <div style={{
                    padding: "12px 18px", borderTop: "1px solid var(--border)",
                    display: "flex", gap: 8, justifyContent: "flex-end",
                  }}>
                    <button className="btn btn-ghost btn-sm" onClick={onClose}>Cancel</button>
                    <button
                      className="btn btn-primary btn-sm"
                      onClick={restore}
                      disabled={restoring || versions[0]?.version === selected?.version}
                    >
                      {restoring ? "Restoring…" : `↩ Restore v${selected.version}`}
                    </button>
                  </div>
                </>
              )}
            </div>

          </div>

          {!selected && (
            <div style={{ padding: "10px 16px", borderTop: "1px solid var(--border)", textAlign: "right" }}>
              <button className="btn btn-ghost btn-sm" onClick={onClose}>Close</button>
            </div>
          )}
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
