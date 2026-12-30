import { useState, useEffect, useRef, useMemo } from "react";
import { webhookUrl } from "../../api/client.js";
import { NODE_DEFS } from "./nodeDefs.js";
import { NioBody } from "./StepData.jsx";
import { StepHelp } from "./StepHelp.jsx";
import { VarField } from "./VarField.jsx";
import { FirstRunHint } from "./FirstRunHint.jsx";
import { buildVarList } from "./canvasHelpers.js";

// ── WebhookUrlPanel ────────────────────────────────────────────────────────────
function WebhookUrlPanel({ graph, nodeConfig, disabled }) {
  const [copied, setCopied] = useState(false);

  if (!graph) {
    return (
      <div style={{
        background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 6,
        padding: "10px 12px", fontSize: 11, color: "var(--text-muted-2)", marginTop: 8,
      }}>
        🔗 Save this flow first to get its webhook URL.
      </div>
    );
  }

  if (!graph.webhook_token) {
    return (
      <div style={{
        background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 6,
        padding: "10px 12px", fontSize: 11, color: "var(--text-muted-2)", marginTop: 8,
      }}>
        🔒 The webhook URL starts this flow, so only people who may run it can see it.
      </div>
    );
  }

  const url       = webhookUrl(graph);
  const hasSecret = !!(nodeConfig.secret || "").trim();

  function copy() {
    navigator.clipboard?.writeText(url).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }).catch(() => {});
  }

  return (
    <div style={{
      background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 6,
      padding: "10px 12px", fontSize: 11, color: "var(--text-muted)", marginTop: 8,
    }}>
      <div style={{ fontWeight: 700, color: "var(--info)", marginBottom: 6, fontSize: 11 }}>🔗 Webhook URL</div>
      {(disabled || graph.enabled === false) && (
        <div style={{ color: "var(--warn)", marginBottom: 8 }}>
          {disabled ? "This step is disabled" : "This flow is switched off"}, so calls to this address are refused.
        </div>
      )}
      <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <code style={{
          flex: 1, background: "var(--bg-elev-2)", border: "1px solid var(--border-strong)", borderRadius: 4,
          padding: "5px 8px", fontSize: 10, color: "var(--accent-2)", wordBreak: "break-all", lineHeight: 1.5,
        }}>
          {url}
        </code>
        <button
          onClick={copy}
          style={{
            flexShrink: 0,
            background: copied ? "var(--success-soft)" : "var(--bg-elev-2)",
            border: `1px solid ${copied ? "var(--success-border)" : "var(--border-strong)"}`,
            borderRadius: 5, padding: "5px 10px",
            color: copied ? "var(--success)" : "var(--text-muted)",
            fontSize: 10, cursor: "pointer", fontFamily: "inherit", whiteSpace: "nowrap",
          }}
        >
          {copied ? "✓ Copied" : "📋 Copy"}
        </button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "3px 10px", color: "var(--text-muted-2)", fontSize: 10 }}>
        <span>Method</span><code style={{ color: "var(--text-muted)" }}>POST</code>
        <span>Body</span><code style={{ color: "var(--text-muted)" }}>application/json</code>
        {hasSecret ? (
          <>
            <span>Auth</span>
            <span style={{ color: "var(--warn)" }}>X-Hub-Signature-256: sha256=&lt;hmac&gt;</span>
          </>
        ) : (
          <>
            <span>Auth</span>
            <span style={{ color: "var(--text-muted-3)" }}>None (open — consider adding a secret)</span>
          </>
        )}
      </div>
      <div style={{ marginTop: 8, fontSize: 10, color: "var(--text-muted-3)", lineHeight: 1.5 }}>
        The payload body becomes the node's output. Use{" "}
        <code style={{ color: "var(--accent-2)" }}>{"{{trigger.field}}"}</code> in downstream nodes.
      </div>
    </div>
  );
}

// ── NodeEditorModal ────────────────────────────────────────────────────────────
/**
 * Full-screen slide-in node editor (n8n-style 3-column layout).
 * Left: upstream INPUT   Centre: CONFIG   Right: OUTPUT
 */
export function NodeEditorModal({
  node, onChange, onDelete, onClose,
  edges, allNodes, credentials,
  onTestNode, onPinOutput, currentGraph,
}) {
  const isNote      = node.data.type === "note";
  const isTrigger   = node.data.type?.startsWith("trigger.");
  const def         = NODE_DEFS[node.data.type] || { label: node.data.type, icon: "?", color: "var(--text-muted-3)", fields: [] };
  const isDisabled  = !!node.data.disabled;
  const runStatus   = node.data._runStatus;
  const runOutput   = node.data._runOutput;
  const runInput    = node.data._runInput;
  const runDurationMs = node.data._runDurationMs;
  const runAttempts = node.data._runAttempts;
  const retryMax    = node.data.retry_max  ?? 0;
  const retryDelay  = node.data.retry_delay ?? 5;
  const failMode    = node.data.fail_mode  || "abort";

  const upstreamNodeId = useMemo(() => {
    if (!edges || !node) return null;
    const e = edges.find(e => e.target === node.id);
    return e ? e.source : null;
  }, [edges, node?.id]);

  const vars = useMemo(
    () => buildVarList(node.id, allNodes || [], edges || [], credentials || []),
    [node.id, allNodes, edges, credentials],
  );

  const [inputView,   setInputView]   = useState("schema");
  const [outputView,  setOutputView]  = useState("schema");
  const [testOpen,    setTestOpen]    = useState(false);
  const [testInput,   setTestInput]   = useState("{}");
  const [testLoading, setTestLoading] = useState(false);
  const [testError,   setTestError]   = useState(null);

  const isPinned = !!node.data._pinnedOutput;

  const upstreamNode = useMemo(() => {
    if (!edges || !allNodes) return null;
    const e = edges.find(e => e.target === node.id);
    if (!e) return null;
    return allNodes.find(n => n.id === e.source) || null;
  }, [edges, allNodes, node.id]);

  const upstreamPinned   = upstreamNode?.data?._pinnedOutput;
  const upstreamLabel    = upstreamNode?.data?.label || upstreamNode?.data?.type || null;
  const upstreamPinnedRef = useRef(upstreamPinned);
  upstreamPinnedRef.current = upstreamPinned;

  const displayInput = useMemo(() => {
    if (testOpen) {
      try { return JSON.parse(testInput); } catch { return upstreamPinned || runInput; }
    }
    return runInput;
  }, [testOpen, testInput, upstreamPinned, runInput]);

  useEffect(() => {
    if (!testOpen) return;
    const pinned = upstreamPinnedRef.current;
    if (pinned) setTestInput(JSON.stringify(pinned, null, 2));
    else        setTestInput("{}");
  }, [testOpen, node.id, upstreamNode?.id]);

  useEffect(() => {
    const h = e => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  function update(key, val)          { onChange(node.id, { ...node.data, config: { ...node.data.config, [key]: val } }); }
  function updateLabel(val)          { onChange(node.id, { ...node.data, label: val }); }
  function updateRetryMax(val)       { onChange(node.id, { ...node.data, retry_max:   parseInt(val) || 0 }); }
  function updateRetryDelay(val)     { onChange(node.id, { ...node.data, retry_delay: parseInt(val) || 5 }); }
  function updateFailMode(val)       { onChange(node.id, { ...node.data, fail_mode: val }); }
  function toggleDisabled()          { onChange(node.id, { ...node.data, disabled: !isDisabled }); }
  function copyId()                  { navigator.clipboard.writeText(node.id).catch(() => {}); }

  function dropProps(fieldKey, currentVal) {
    return {
      onDragOver:  e => { e.preventDefault(); e.currentTarget.classList.add("drag-over"); },
      onDragLeave: e => e.currentTarget.classList.remove("drag-over"),
      onDrop: e => {
        e.preventDefault();
        e.currentTarget.classList.remove("drag-over");
        const tmpl = e.dataTransfer.getData("text/plain");
        if (!tmpl) return;
        const el    = e.currentTarget;
        const start = el.selectionStart ?? (currentVal || "").length;
        const end   = el.selectionEnd   ?? start;
        const newVal = (currentVal || "").slice(0, start) + tmpl + (currentVal || "").slice(end);
        update(fieldKey, newVal);
        setTimeout(() => { try { el.selectionStart = el.selectionEnd = start + tmpl.length; } catch (e) {} }, 0);
      },
    };
  }

  const statusLabel = runStatus === "ok" ? "Succeeded" : runStatus === "err" ? "Failed" : runStatus === "skip" ? "Skipped" : null;
  const statusCls   = runStatus === "ok" ? "run-status-ok" : runStatus === "err" ? "run-status-err" : "run-status-skip";

  return (
    <div className="nem-overlay">
      {/* Backdrop is pointer-events:none so canvas stays interactive.
          Click the ✕ button or press Escape to close. */}
      <div className="nem-backdrop" />
      <div className="nem-panel">

        {/* Header */}
        <div className="nem-hdr">
          <span className="nem-hdr-icon">{def.icon}</span>
          <span className="nem-hdr-title">{node.data.label || def.label}</span>
          {statusLabel && (
            <span className={`run-output-status ${statusCls}`} style={{ fontSize: 10, flexShrink: 0 }}>{statusLabel}</span>
          )}
          {runDurationMs !== undefined && (
            <span style={{ fontSize: 10, color: "var(--text-muted-2)", flexShrink: 0 }}>{runDurationMs}ms</span>
          )}
          {isPinned && (
            <span title="Output is pinned — downstream test nodes will use this as input"
              style={{ fontSize: 11, color: "var(--warn)", flexShrink: 0, cursor: "default" }}>
              📌 Pinned
            </span>
          )}
          <button className="nem-hdr-close" onClick={onClose}>✕</button>
        </div>

        {/* Three columns */}
        <div className="nem-columns">

          {/* ── LEFT: INPUT ── */}
          <div className="nem-io-col left">
            <div className="nem-io-col-hdr">
              ← Input
              {upstreamNodeId && <span className="nem-drag-hint">drag → config field</span>}
            </div>
            <div className="nem-io-view-tabs">
              <button className={`nem-io-view-tab${inputView === "schema" ? " active" : ""}`} onClick={() => setInputView("schema")}>Schema</button>
              <button className={`nem-io-view-tab${inputView === "json"   ? " active" : ""}`} onClick={() => setInputView("json")}>JSON</button>
            </div>
            <div className="nem-io-col-body">
              <NioBody
                data={displayInput}
                view={inputView}
                sourceNodeId={upstreamNodeId}
                isTruncated={!!(displayInput && displayInput.__truncated)}
              />
            </div>
          </div>

          {/* ── CENTRE: CONFIG ── */}
          <div className="nem-cfg-col">

            {/* Node ID badge */}
            <div className="node-id-badge" onClick={copyId} title="Click to copy" style={{ marginBottom: 12 }}>
              <div>
                <div style={{ fontSize: 10, color: "var(--text-muted-2)", marginBottom: 2 }}>NODE ID (for templates)</div>
                <code>{node.id}</code>
              </div>
              <span className="copy-hint">📋 copy</span>
            </div>

            {/* Enable/disable toggle */}
            {!isNote && (
              <div className="disable-toggle-row">
                <span className="disable-toggle-label">{isDisabled ? "⏸ Node disabled" : "▶ Node enabled"}</span>
                <label className="toggle-switch">
                  <input type="checkbox" checked={!isDisabled} onChange={toggleDisabled} />
                  <div className="toggle-track" />
                  <div className="toggle-thumb" />
                </label>
              </div>
            )}

            {/* Label */}
            {!isNote && (
              <>
                <div className="section-divider">Label</div>
                <div className="field-group">
                  <input
                    className="field-input"
                    placeholder={def.label}
                    value={node.data.label || ""}
                    onChange={e => updateLabel(e.target.value)}
                  />
                </div>
              </>
            )}

            <StepHelp node={node} />

            {/* Config fields */}
            {def.fields.length > 0 && <div className="section-divider">Config</div>}
            {def.fields.map(f => {
              const cfgVal          = (node.data.config || {})[f.k] || "";
              const dp              = (!f.secret && f.type !== "select") ? dropProps(f.k, cfgVal) : {};
              const useAutocomplete = !f.secret && f.type !== "select";
              return (
                <div className="field-group" key={f.k}>
                  <div className="field-label">
                    {f.l}
                    {f.secret && <span className="field-hint">🔒 sensitive</span>}
                  </div>
                  {f.type === "select" ? (
                    <select
                      className="field-input"
                      value={cfgVal || f.options[0]}
                      onChange={e => update(f.k, e.target.value)}
                    >
                      {f.options.map(o => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : useAutocomplete ? (
                    <VarField
                      multiline={!!f.textarea}
                      rows={4}
                      className={`field-input${f.mono ? " mono" : ""}`}
                      placeholder={f.ph}
                      value={cfgVal}
                      onChangeValue={v => update(f.k, v)}
                      vars={vars}
                      {...dp}
                    />
                  ) : (
                    <input
                      className={`field-input${f.mono ? " mono" : ""}`}
                      placeholder={f.ph}
                      type="password"
                      value={cfgVal}
                      onChange={e => update(f.k, e.target.value)}
                    />
                  )}
                  {f.secret && (
                    <span className="secret-hint">
                      💡 Or use {`{{creds.your-credential-name${f.cred ? "." + f.cred : ""}}}`}
                    </span>
                  )}
                </div>
              );
            })}

            {node.data.type === "trigger.webhook" &&
              <WebhookUrlPanel graph={currentGraph} nodeConfig={node.data.config || {}} disabled={isDisabled} />}
            <FirstRunHint disabled={isDisabled} type={node.data.type} graph={currentGraph} nodeConfig={node.data.config || {}} runStatus={runStatus} />

            {/* Retry Policy */}
            {!isNote && !isTrigger && (
              <>
                <div className="section-divider">Retry Policy</div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                  <div className="field-group" style={{ marginBottom: 0 }}>
                    <label style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500, marginBottom: 4, display: "block" }}>
                      Max retries
                    </label>
                    <input
                      className="field-input"
                      type="number" min="0" max="5"
                      value={retryMax}
                      onChange={e => updateRetryMax(e.target.value)}
                    />
                  </div>
                  <div className="field-group" style={{ marginBottom: 0 }}>
                    <label style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500, marginBottom: 4, display: "block" }}>
                      Retry delay (sec)
                    </label>
                    <input
                      className="field-input"
                      type="number" min="1" max="60"
                      value={retryDelay}
                      onChange={e => updateRetryDelay(e.target.value)}
                    />
                  </div>
                </div>
                <div className="field-group" style={{ marginTop: 10 }}>
                  <label style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500, marginBottom: 4, display: "block" }}>
                    On failure
                  </label>
                  <select className="field-input" value={failMode} onChange={e => updateFailMode(e.target.value)}>
                    <option value="abort">abort — stop the graph (default)</option>
                    <option value="continue">continue — store error, keep going</option>
                  </select>
                  {failMode === "continue" && (
                    <div style={{ fontSize: 10, color: "var(--warn)", marginTop: 4 }}>
                      ⚠ Downstream nodes receive {"{ __error, __node, __type }"} as input.
                    </div>
                  )}
                </div>
              </>
            )}

            {/* Test panel */}
            {!isNote && onTestNode && (
              <div style={{ marginTop: 16 }}>
                <button
                  className="btn btn-sm"
                  style={{
                    width: "100%", background: "var(--info-soft)", color: "var(--info)",
                    border: "1px solid var(--info-border)", borderRadius: 6, padding: "6px 0",
                    fontWeight: 600, cursor: "pointer",
                  }}
                  onClick={() => { setTestOpen(o => !o); setTestError(null); }}
                >
                  {testOpen ? "▼ Test node" : "▶ Test node"}
                </button>

                {testOpen && (
                  <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                      <label style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>Input JSON</label>
                      {upstreamPinned && (
                        <span style={{ fontSize: 10, color: "var(--warn)" }}>
                          📌 from {upstreamLabel}
                          <button
                            onClick={() => {
                              const p = upstreamPinnedRef.current;
                              if (p) setTestInput(JSON.stringify(p, null, 2));
                            }}
                            style={{
                              marginLeft: 4, fontSize: 10, color: "var(--warn)",
                              background: "none", border: "none", cursor: "pointer",
                              padding: 0, textDecoration: "underline",
                            }}
                          >reset</button>
                        </span>
                      )}
                    </div>
                    <textarea
                      value={testInput}
                      onChange={e => { setTestInput(e.target.value); setTestError(null); }}
                      rows={4}
                      spellCheck={false}
                      style={{
                        width: "100%", background: "var(--bg-soft)", color: "var(--text)",
                        border: "1px solid var(--border-strong)", borderRadius: 4, padding: "6px 8px",
                        fontFamily: "monospace", fontSize: 12, resize: "vertical", boxSizing: "border-box",
                      }}
                    />
                    {testError && <div style={{ fontSize: 11, color: "var(--danger)" }}>{testError}</div>}
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        className="btn btn-sm"
                        disabled={testLoading}
                        style={{
                          flex: 1, background: "var(--success-soft)", color: "var(--success)",
                          border: "1px solid var(--success-border)", borderRadius: 6, padding: "5px 0",
                          fontWeight: 600, cursor: testLoading ? "not-allowed" : "pointer",
                          opacity: testLoading ? 0.7 : 1,
                        }}
                        onClick={async () => {
                          let inp;
                          try { inp = JSON.parse(testInput); }
                          catch (e) { setTestError("Invalid JSON: " + e.message); return; }
                          setTestLoading(true);
                          setTestError(null);
                          await onTestNode(node.id, inp);
                          setTestLoading(false);
                        }}
                      >
                        {testLoading ? "Running…" : "▶ Run"}
                      </button>
                      {runOutput && runStatus === "ok" && onPinOutput && (
                        <button
                          className="btn btn-sm"
                          title={isPinned ? "Unpin output" : "Pin output — downstream nodes will use this as their test input"}
                          style={{
                            background: isPinned ? "var(--warn-soft)" : "var(--bg-elev-2)",
                            color:      isPinned ? "var(--warn)" : "var(--text-muted-2)",
                            border:     `1px solid ${isPinned ? "var(--warn-border)" : "var(--border-strong)"}`,
                            borderRadius: 6, padding: "5px 10px", cursor: "pointer", fontSize: 14,
                          }}
                          onClick={() => onPinOutput(node.id, isPinned ? null : runOutput)}
                        >
                          📌
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            <button
              className="delete-node-btn"
              style={{ marginTop: 16 }}
              onClick={() => { onDelete(node.id); onClose(); }}
            >
              🗑 Remove node
            </button>
          </div>

          {/* ── RIGHT: OUTPUT ── */}
          <div className="nem-io-col right">
            <div className="nem-io-col-hdr">Output →</div>
            <div className="nem-io-view-tabs">
              <button className={`nem-io-view-tab${outputView === "schema" ? " active" : ""}`} onClick={() => setOutputView("schema")}>Schema</button>
              <button className={`nem-io-view-tab${outputView === "json"   ? " active" : ""}`} onClick={() => setOutputView("json")}>JSON</button>
            </div>
            <div className="nem-io-col-body">
              <NioBody
                data={runOutput}
                view={outputView}
                sourceNodeId={node.id}
                isTruncated={!!(runOutput && runOutput.__truncated)}
              />
            </div>
          </div>

        </div>{/* end nem-columns */}
      </div>{/* end nem-panel */}
    </div>
  );
}
