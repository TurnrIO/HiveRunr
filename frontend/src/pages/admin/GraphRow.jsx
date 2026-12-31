import { useRef, useState } from "react";
import { api, webhookUrl } from "../../api/client.js";
import { ConfirmModal } from "../../components/ConfirmModal.jsx";
import { useFocusTrap } from "../../components/useFocusTrap.js";

/**
 * GraphRow — one row in the Flows list.
 * Includes inline HistoryModal and AlertSettingsModal.
 */
/* ── Tag colour palette (cycles through 6 hues) ─────────────────────────── */
const TAG_TONES = ["accent-2", "info", "success", "warn", "danger"];
function tagColour(tag) {
  let h = 0;
  for (let i = 0; i < tag.length; i++) h = (h * 31 + tag.charCodeAt(i)) & 0xffff;
  const tone = `var(--${TAG_TONES[h % TAG_TONES.length]})`;
  const mix = n => `color-mix(in srgb, ${tone} ${n}%, transparent)`;
  return { bg: mix(10), border: mix(30), text: tone };
}

function HealthBadge({ health }) {
  if (!health || health.total === 0) return null;
  const { error_rate, total, last_run } = health;
  const pct = Math.round(error_rate || 0);   // already a percentage
  // colour: green ≤5%, amber ≤25%, red >25%
  const tone = pct <= 5 ? "success" : pct <= 25 ? "warn" : "danger";
  const label  = pct === 0 ? "no failures" : `${pct}% failed`;
  const tip    = `${total} run${total !== 1 ? "s" : ""}${last_run ? " · last: " + new Date(last_run).toLocaleString() : ""}`;
  return (
    <span title={tip} className={`theme-chip theme-chip-${tone}`}>
      {label}
    </span>
  );
}

function VersionHistoryModal({ g, ro, versions, previewVersion, loadingPreview, onClose, onPreview, onRestore, setPreviewVersion }) {
  const ref = useRef(null);
  useFocusTrap(ref, onClose);

  return (
    <div className="modal-overlay"
      onClick={e => { if (e.target === e.currentTarget) { onClose(); setPreviewVersion(null); } }}>
      <div className="modal" style={{ width: previewVersion ? 700 : 480, maxWidth: "95vw" }}
        role="dialog" aria-modal="true" aria-label="Version History" ref={ref}>
        <h2>Version History — {g.name}</h2>
        <div style={{ display: "grid", gridTemplateColumns: previewVersion ? "220px 1fr" : "1fr", gap: 16, marginTop: 12 }}>
          <div>
            {versions.length === 0 ? (
              <div className="empty-state" style={{ padding: "20px 0" }}>
                No versions yet — versions are saved automatically each time you save the flow.
              </div>
            ) : versions.map((v) => (
              <div key={v.id} className="version-row"
                style={{
                  background: previewVersion?.id === v.id ? "var(--bg-hover)" : "transparent",
                  borderLeft: `3px solid ${previewVersion?.id === v.id ? "var(--accent)" : "transparent"}`,
                  borderRadius: 4, paddingLeft: 6,
                }}>
                <div className="version-info" style={{ flex: 1, cursor: "pointer" }} onClick={() => onPreview(v)}>
                  <div className="version-num">v{v.version}</div>
                  <div className="version-date">{new Date(v.saved_at).toLocaleString()}</div>
                  {v.note && <div className="version-note">{v.note}</div>}
                </div>
                <div style={{ display: "flex", gap: 4 }}>
                  <button className="btn btn-ghost btn-sm" disabled={loadingPreview === v.id} onClick={() => onPreview(v)}>
                    {loadingPreview === v.id ? "…" : "👁"}
                  </button>
                  {!ro && <button className="btn btn-ghost btn-sm" onClick={() => onRestore(v.version)}>↩</button>}
                </div>
              </div>
            ))}
          </div>

          {previewVersion && (
            <div style={{ borderLeft: "1px solid var(--border)", paddingLeft: 16 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <span style={{ fontWeight: 600, color: "var(--text)" }}>v{previewVersion.version} preview</span>
                <div style={{ display: "flex", gap: 6 }}>
                  {!ro && (
                    <button className="btn btn-primary btn-sm" onClick={() => onRestore(previewVersion.version)}>
                      ↩ Restore this version
                    </button>
                  )}
                  <button className="btn btn-ghost btn-sm" onClick={() => setPreviewVersion(null)}>✕</button>
                </div>
              </div>
              {previewVersion.note && (
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 10, fontStyle: "italic" }}>{previewVersion.note}</div>
              )}
              <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginBottom: 8 }}>
                {(() => {
                  const nodes = (previewVersion.graph_data?.nodes || []).filter(n => n.type !== "note");
                  const edges = previewVersion.graph_data?.edges || [];
                  return `${nodes.length} node${nodes.length !== 1 ? "s" : ""} · ${edges.length} edge${edges.length !== 1 ? "s" : ""}`;
                })()}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginBottom: 6, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em" }}>Nodes</div>
              <div style={{ maxHeight: 180, overflowY: "auto", marginBottom: 10 }}>
                {(previewVersion.graph_data?.nodes || []).filter(n => n.type !== "note").map((n) => (
                  <div key={n.id} style={{ display: "flex", gap: 8, padding: "3px 0", borderBottom: "1px solid var(--border)", fontSize: 12 }}>
                    <span style={{ color: "var(--text-muted)", fontFamily: "monospace", fontSize: 10, flex: "none", width: 90, overflow: "hidden", textOverflow: "ellipsis" }}>{n.type}</span>
                    <span style={{ color: "var(--text)" }}>{n.data?.label || n.id}</span>
                  </div>
                ))}
              </div>
              <details>
                <summary style={{ fontSize: 11, color: "var(--text-muted-3)", cursor: "pointer", marginBottom: 4 }}>Raw JSON</summary>
                <pre style={{ background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 6, padding: "8px 10px", fontSize: 10, color: "var(--text-muted-2)", maxHeight: 160, overflowY: "auto", whiteSpace: "pre-wrap", margin: 0 }}>
                  {JSON.stringify(previewVersion.graph_data, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </div>
        <div className="modal-btns">
          <button className="btn btn-ghost" onClick={() => { onClose(); setPreviewVersion(null); }}>Close</button>
        </div>
      </div>
    </div>
  );
}

function AlertSettingsModal({ g, alertCfg, setAlertCfg, savingAlerts, onClose, onSave }) {
  const ref = useRef(null);
  useFocusTrap(ref, onClose);

  return (
    <div className="modal-overlay"
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" style={{ maxWidth: 480 }} role="dialog" aria-modal="true" aria-label="Alert Settings" ref={ref}>
        <h2>Alert Settings — {g.name}</h2>
        <p style={{ fontSize: 13, color: "var(--text-muted-2)", marginBottom: 20 }}>
          Notifications are sent when this flow fails. Enable "also on success" to alert on every run.
        </p>
        <div className="form-group">
          <label>Email recipients</label>
          <input type="text" placeholder="alice@example.com, bob@example.com"
            value={alertCfg.alert_emails}
            onChange={e => setAlertCfg(c => ({ ...c, alert_emails: e.target.value }))} />
          <div style={{ fontSize: 11, color: "var(--text-muted-3)", marginTop: 4 }}>Comma-separated. Email must be set up; see the System page.</div>
        </div>
        <div className="form-group">
          <label>Webhook URL</label>
          <input type="url" placeholder="https://hooks.example.com/…"
            value={alertCfg.alert_webhook}
            onChange={e => setAlertCfg(c => ({ ...c, alert_webhook: e.target.value }))} />
          <div style={{ fontSize: 11, color: "var(--text-muted-3)", marginTop: 4 }}>POST JSON with event, flow, task_id, status, error.</div>
        </div>
        <div className="form-group" style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
          <input type="checkbox" id={`alert-success-${g.id}`} checked={alertCfg.alert_on_success}
            onChange={e => setAlertCfg(c => ({ ...c, alert_on_success: e.target.checked }))}
            style={{ width: 16, height: 16, accentColor: "var(--accent)", cursor: "pointer" }} />
          <label htmlFor={`alert-success-${g.id}`} style={{ fontSize: 13, color: "var(--text-muted)", cursor: "pointer", margin: 0 }}>
            Also alert on successful runs
          </label>
        </div>
        <div className="form-group">
          <label>Alert after N consecutive failures</label>
          <input type="number" min="1" max="100"
            value={alertCfg.alert_min_failures}
            onChange={e => setAlertCfg(c => ({ ...c, alert_min_failures: e.target.value }))}
            style={{ width: 80 }} />
          <div style={{ fontSize: 11, color: "var(--text-muted-3)", marginTop: 4 }}>
            Default 1 — alert on every failure. Set to 3 to only alert after 3 failures in a row.
          </div>
        </div>
        <div className="modal-btns">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={savingAlerts} onClick={onSave}>
            {savingAlerts ? "Saving…" : "Save alerts"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function GraphRow({ g, running, onRun, onToggle, onDuplicate, onDelete, onRename, showToast, load, isExample, ro, health }) {
  const [open, setOpen]                     = useState(false);
  const [showVersions, setShowVersions]     = useState(false);
  const [versions, setVersions]             = useState([]);
  const [loadingVersions, setLoadingVers]   = useState(false);
  const [previewVersion, setPreviewVersion] = useState(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [confirmState, setConfirmState]     = useState(null);
  const [showAlerts, setShowAlerts]         = useState(false);
  const [alertCfg, setAlertCfg]             = useState({ alert_emails: "", alert_webhook: "", alert_on_success: false, alert_min_failures: 1 });
  const [savingAlerts, setSavingAlerts]     = useState(false);
  const [editingTags,  setEditingTags]      = useState(false);
  const [tagInput,     setTagInput]         = useState("");

  const nodeCount = ((g.graph_data?.nodes) || []).filter(n => n.type !== "note").length;
  const tags = Array.isArray(g.tags) ? g.tags : [];

  async function addTag(tag) {
    const t = tag.trim().toLowerCase().replace(/\s+/g, "-").replace(/[^a-z0-9-]/g, "");
    if (!t || tags.includes(t)) return;
    try { await api("PUT", `/api/graphs/${g.id}`, { tags: [...tags, t] }); await load(); }
    catch (e) { showToast(e.message, "error"); }
  }

  async function removeTag(tag) {
    try { await api("PUT", `/api/graphs/${g.id}`, { tags: tags.filter(t => t !== tag) }); await load(); }
    catch (e) { showToast(e.message, "error"); }
  }

  function handleTagKeyDown(e) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addTag(tagInput);
      setTagInput("");
    } else if (e.key === "Escape") {
      setEditingTags(false);
      setTagInput("");
    }
  }

  async function openVersionHistory() {
    setLoadingVers(true);
    try {
      const v = await api("GET", `/api/graphs/${g.id}/versions`);
      setVersions(v);
      setShowVersions(true);
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setLoadingVers(false);
    }
  }

  async function previewVer(v) {
    setLoadingPreview(v.id);
    try {
      const full = await api("GET", `/api/graphs/${g.id}/versions/${v.id}`);
      setPreviewVersion(full);
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setLoadingPreview(false);
    }
  }

  async function openAlerts() {
    try {
      const cfg = await api("GET", `/api/graphs/${g.id}/alerts`);
      setAlertCfg({
        alert_emails:       cfg.alert_emails       || "",
        alert_webhook:      cfg.alert_webhook      || "",
        alert_on_success:   cfg.alert_on_success   || false,
        alert_min_failures: cfg.alert_min_failures ?? 1,
      });
      setShowAlerts(true);
    } catch (e) { showToast(e.message, "error"); }
  }

  async function saveAlerts() {
    setSavingAlerts(true);
    try {
      await api("PUT", `/api/graphs/${g.id}/alerts`, {
        alert_emails:       alertCfg.alert_emails.trim()  || null,
        alert_webhook:      alertCfg.alert_webhook.trim() || null,
        alert_on_success:   alertCfg.alert_on_success,
        alert_min_failures: Math.max(1, parseInt(alertCfg.alert_min_failures) || 1),
      });
      showToast("Alert settings saved");
      setShowAlerts(false);
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setSavingAlerts(false);
    }
  }

  function restoreVersion(vid) {
    setConfirmState({
      message: "Restore this version? Current changes will be lost.",
      confirmLabel: "Restore",
      fn: async () => {
        try {
          await api("POST", `/api/graphs/${g.id}/versions/${vid}/restore`);
          showToast("Version restored");
          await load();
          setShowVersions(false);
          setPreviewVersion(null);
        } catch (e) { showToast(e.message, "error"); }
      },
    });
  }

  return (
    <>
      <div className="flow-row">
        <div className="flow-row-main">
          <div className="flow-row-info">
            <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: "4px 8px", marginBottom: 3 }}>
              <span style={{ fontWeight: 600, fontSize: 14, color: "var(--text)" }}>{g.name}</span>
              <span className={`badge ${g.enabled ? "badge-succeeded" : "badge-cancelled"}`}>{g.enabled ? "on" : "off"}</span>
              <HealthBadge health={health} />
              <span style={{ fontSize: 11, color: "var(--text-muted-3)" }}>#{g.id} · {nodeCount} step{nodeCount !== 1 ? "s" : ""}</span>
            </div>
            {g.description && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{g.description}</div>}
            {tags.length > 0 && (
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 4 }}>
                {tags.map(t => {
                  const c = tagColour(t);
                  return (
                    <span key={t} style={{
                      background: c.bg, border: `1px solid ${c.border}`, color: c.text,
                      borderRadius: 4, padding: "1px 7px", fontSize: 10, fontWeight: 500,
                    }}>{t}</span>
                  );
                })}
              </div>
            )}
          </div>
          <div style={{ display: "flex", gap: 6, flex: "none" }}>
            <a className="btn btn-ghost" href={`/canvas#graph-${g.id}`}>{ro ? "View" : "Edit"}</a>
            {!ro && (
              <button className="btn btn-success" disabled={running === g.id || !g.enabled}
                onClick={() => onRun(g.id, g.name)}>
                {running === g.id ? "…" : "▶ Run"}
              </button>
            )}
            {!ro && (
              <button className="btn btn-ghost" onClick={() => setOpen(o => !o)} aria-expanded={open} aria-label={`More actions for ${g.name}`}>⋯</button>
            )}
          </div>
        </div>

        {open && (
          <div style={{ display: "flex", gap: 8, marginTop: 10, paddingTop: 10, borderTop: "1px solid var(--border)", flexWrap: "wrap" }}>
            <button className="btn btn-ghost" onClick={async () => {
              try { await api("PUT", `/api/graphs/${g.id}`, { pinned: !g.pinned }); await load(); showToast(g.pinned ? "Unpinned" : "Pinned"); }
              catch (e) { showToast(e.message, "error"); }
            }}>{g.pinned ? "Unpin" : "Pin"}</button>
            <button className="btn btn-ghost" onClick={() => onRename(g)}>Rename</button>
            <button className="btn btn-ghost" onClick={() => onDuplicate(g)}>Duplicate</button>
            <button className="btn btn-ghost" onClick={openVersionHistory} disabled={loadingVersions}>History</button>
            <button className="btn btn-ghost" onClick={openAlerts}>Alerts</button>
            <button className="btn btn-ghost" onClick={() => { setEditingTags(t => !t); setTagInput(""); }}>Tags</button>
            <button className="btn btn-ghost" onClick={() => onToggle(g.id, g.enabled)}>{g.enabled ? "Switch off" : "Switch on"}</button>
            <label style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 12, color: "var(--text-muted)" }}>
              Priority
              <select
                value={g.priority ?? 5}
                onChange={async e => {
                  try { await api("PUT", `/api/graphs/${g.id}`, { priority: Number(e.target.value) }); await load(); showToast("Priority updated"); }
                  catch (err) { showToast(err.message, "error"); }
                }}
                style={{ background: "var(--bg-elev)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: 4, padding: "2px 6px", fontSize: 12 }}
              >
                {[0,1,2,3,4,5,6,7,8,9].map(n => (
                  <option key={n} value={n}>{n}{n === 5 ? " (default)" : n === 0 ? " (lowest)" : n === 9 ? " (highest)" : ""}</option>
                ))}
              </select>
            </label>
            <div style={{ flex: 1 }} />
            <div style={{ fontSize: 11, color: "var(--text-muted-3)", alignSelf: "center", display: "flex", gap: 8, alignItems: "center" }}>
              <span>Webhook:</span>
              <code style={{ fontFamily: "monospace", fontSize: 11, color: "var(--text-muted-2)", background: "var(--bg-soft)",
                             border: "1px solid var(--border)", borderRadius: 4, padding: "1px 6px", maxWidth: 200,
                             overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                title={webhookUrl(g)}>
                /webhook/{g.webhook_token ? g.webhook_token.slice(0, 8) + "…" : "—"}
              </code>
              <button className="btn btn-ghost" style={{ padding: "3px 8px", fontSize: 11 }}
                onClick={() => {
                  navigator.clipboard.writeText(webhookUrl(g))
                    .then(() => showToast("Webhook URL copied"))
                    .catch(() => showToast("Copy failed", "error"));
                }}>
                Copy URL
              </button>
            </div>
            <button className="btn btn-danger" onClick={() => onDelete(g.id, g.name)}
              title={isExample ? "⚠ This is an example flow — use ↺ Restore examples to get it back" : undefined}>
              Delete{isExample ? " (example)" : ""}
            </button>
          </div>
        )}

        {open && editingTags && (
          <div style={{ marginTop: 8, padding: "10px 12px", background: "var(--bg-soft)", borderRadius: 6, border: "1px solid var(--border)" }}>
            <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginBottom: 6 }}>
              Tags — press <kbd style={{ background: "var(--bg-hover)", borderRadius: 3, padding: "1px 4px", fontSize: 10 }}>Enter</kbd> or <kbd style={{ background: "var(--bg-hover)", borderRadius: 3, padding: "1px 4px", fontSize: 10 }}>,</kbd> to add · click pill to remove
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 5, alignItems: "center" }}>
              {tags.map(t => {
                const c = tagColour(t);
                return (
                  <span key={t} style={{
                    background: c.bg, border: `1px solid ${c.border}`, color: c.text,
                    borderRadius: 4, padding: "2px 8px", fontSize: 11, fontWeight: 500,
                    cursor: "pointer", display: "flex", alignItems: "center", gap: 4,
                  }}
                    onClick={() => removeTag(t)}
                    title="Click to remove"
                  >
                    {t} <span style={{ opacity: 0.6, fontSize: 10 }}>✕</span>
                  </span>
                );
              })}
              <input
                value={tagInput}
                onChange={e => setTagInput(e.target.value)}
                onKeyDown={handleTagKeyDown}
                onBlur={() => { if (tagInput) { addTag(tagInput); setTagInput(""); } }}
                placeholder="Add tag…"
                autoFocus
                style={{
                  background: "transparent", border: "none", outline: "none",
                  color: "var(--text)", fontSize: 12, width: 100, padding: "2px 0",
                }}
              />
            </div>
          </div>
        )}
      </div>

      {/* ── Version History Modal ── */}
      {showVersions && (
        <VersionHistoryModal
          g={g}
          ro={ro}
          versions={versions}
          previewVersion={previewVersion}
          loadingPreview={loadingPreview}
          onClose={() => setShowVersions(false)}
          onPreview={previewVer}
          onRestore={restoreVersion}
          setPreviewVersion={setPreviewVersion}
        />
      )}

      {/* ── Alert Settings Modal ── */}
      {showAlerts && (
        <AlertSettingsModal
          g={g}
          alertCfg={alertCfg}
          setAlertCfg={setAlertCfg}
          savingAlerts={savingAlerts}
          onClose={() => setShowAlerts(false)}
          onSave={saveAlerts}
        />
      )}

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
