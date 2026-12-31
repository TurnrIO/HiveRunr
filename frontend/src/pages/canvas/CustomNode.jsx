import { useContext, useEffect } from "react";
import { Handle, Position, useStore, useUpdateNodeInternals } from "reactflow";
import { NODE_DEFS } from "./nodeDefs.js";
import { StickyNote } from "./StickyNote.jsx";
import { ValidationContext } from "./CanvasApp.jsx";
import { fmtDur } from "../../components/time.js";
import { switchPaths } from "./canvasHelpers.js";

/** The paths out of a Switch step, one below the other, each with its name. */
function SwitchPaths({ id, config }) {
  // Handles that connections use; as text, so that this only redraws when they change
  const used  = useStore(s => JSON.stringify([...new Set(s.edges.filter(e => e.source === id).map(e => e.sourceHandle || ""))]));
  const paths = switchPaths(config);
  const lost  = JSON.parse(used).filter(h => h && !paths?.some(p => p.id === h));
  const rows  = [
    // First: React Flow draws a connection without a handle from the first one
    ...(JSON.parse(used).includes("") ? [{ id: undefined, name: "every case", kind: "always" }] : []),
    ...(paths || []).map(p => p.id === "else" ? { ...p, kind: "else" } : p),
    ...lost.map(h => ({ id: h, name: h.replace("case:", ""), kind: paths ? "lost" : "" })),
  ];
  const drawn  = JSON.stringify(rows.map(r => r.id));
  const update = useUpdateNodeInternals();
  useEffect(() => { update(id); }, [id, drawn, update]);   // tell React Flow where the handles are now

  return (
    <div className="switch-paths">
      {rows.map(r => (
        <div key={r.id ?? ""} className={r.kind || ""} title={r.kind === "lost" ? "There is no case with this name" : r.name}>
          <span>{r.name}</span>
          <Handle type="source" position={Position.Right} id={r.id} />
        </div>
      ))}
    </div>
  );
}

export function CustomNode({ id, data, selected }) {
  if (data.type === "note") return <StickyNote id={id} data={data} selected={selected} />;

  const validationMap = useContext(ValidationContext);
  const issues = validationMap.get(id) || [];

  const def        = NODE_DEFS[data.type] || { label: data.type, icon: "?", color: "#475569" };
  const isCondition = data.type === "action.condition";
  const isLoop      = data.type === "action.loop";
  const isTrigger   = data.type?.startsWith("trigger.");
  const isDisabled  = !!data.disabled;
  const runStatus   = data._runStatus;  // "ok" | "err" | "skip" | "pending" (waiting) | "running" | "unreached"
  const runOutput   = data._runOutput;
  const runDuration = data._runDurationMs;
  const longest     = data._runLongestMs;     // of the slowest step in the run

  const isCron    = data.type === "trigger.cron";
  const cronExpr  = isCron ? ((data.config || {}).cron || "not set") : null;
  const cronDesc  = isCron ? ((data.config || {}).description || null) : null;
  const summary   = isCron ? null : data.type === "action.switch" ? (data.config || {}).value : Object.entries(data.config || {})
    .filter(([k, v]) => v && !["smtp_pass", "api_key", "bot_token"].includes(k))
    .map(([k, v]) => `${k}: ${String(v).slice(0, 22)}`).join(" · ").slice(0, 55);

  return (
    <div
      className={
        `custom-node${selected ? " selected" : ""}${isDisabled ? " disabled-node" : ""}${runStatus === "running" ? " node-running" : ""}`
      }
      style={{ borderColor: selected ? def.color : undefined }}
    >
      {!isTrigger && (
        <Handle type="target" position={Position.Left} style={{ background: def.color }} />
      )}
      <div className="node-header">
        <div className="nh-icon" style={{ background: def.color + "22", color: def.color }}>
          {def.icon}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="nh-title">{data.label || def.label}</div>
          <div className="nh-type">{data.type}</div>
        </div>
        {isDisabled && <span className="node-off-chip">OFF</span>}
      </div>

      {isCron ? (
        <div className="node-body" style={{ padding: "5px 10px 6px" }}>
          <div style={{
            fontFamily: "'JetBrains Mono','Fira Code',monospace",
            fontSize: 11, color: "var(--accent-2)", letterSpacing: ".03em",
          }}>
            {cronExpr}
          </div>
          {cronDesc && (
            <div style={{ fontSize: 10, color: "var(--text-muted-2)", marginTop: 2 }}>{cronDesc}</div>
          )}
        </div>
      ) : summary ? (
        <div className="node-body">{summary}</div>
      ) : null}

      {data.type === "action.switch" && <SwitchPaths id={id} config={data.config} />}

      <div className="node-footer">
        <span className="node-id">#{id}</span>
        {issues.length > 0 && !runStatus && (
          <span
            className="node-validation-badge"
            title={issues.map(i => i.msg).join("\n")}
          >
            ⚠ {issues.length}
          </span>
        )}
        {runStatus && (
          <span className={`node-status-badge ${runStatus}`}>
            {runStatus === "ok"        ? "✓"
            : runStatus === "err"      ? "✗"
            : runStatus === "running"  ? "⟳"
            : runStatus === "pending"  ? "…"
            : runStatus === "unreached"? "?"
            : "—"}
            {runStatus === "ok" && runDuration != null ? ` ${runDuration < 1000 ? `${runDuration}ms` : fmtDur(runDuration)}` : ""}
            {runStatus === "err"       ? " err"       : ""}
            {runStatus === "skip"      ? " skip"      : ""}
            {runStatus === "unreached" ? " not reached" : ""}
          </span>
        )}
      </div>
      {longest > 0 && (runStatus === "ok" || runStatus === "err") && (
        <div
          className="node-time"
          title={runDuration === longest ? "The slowest step of this run"
            : `Took ${runDuration ? fmtDur(runDuration) : "0ms"}, the slowest step ${fmtDur(longest)}`}
        >
          <div style={{ width: `${100 * (runDuration || 0) / longest}%` }} />
        </div>
      )}

      {isCondition ? (
        <>
          <Handle type="source" position={Position.Right} id="true"  style={{ top: "35%", background: "#059669" }} />
          <Handle type="source" position={Position.Right} id="false" style={{ top: "65%", background: "#dc2626" }} />
        </>
      ) : isLoop ? (
        <>
          <Handle type="source" position={Position.Right}  id="body" style={{ top: "35%", background: def.color }} title="Loop body" />
          <Handle type="source" position={Position.Bottom} id="done" style={{ background: "#64748b" }} title="After loop" />
        </>
      ) : data.type !== "action.switch" && (
        <Handle type="source" position={Position.Right} style={{ background: def.color }} />
      )}
    </div>
  );
}

export const nodeTypes = { custom: CustomNode };
