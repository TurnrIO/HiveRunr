import { useState } from "react";

// ── JsonSchemaTree ─────────────────────────────────────────────────────────────
// Renders a JSON value as a collapsible schema tree with drag-to-insert support.
export function JsonSchemaTree({ data, depth, sourceNodeId, fieldPath }) {
  depth     = depth     || 0;
  fieldPath = fieldPath || null;
  const [collapsed, setCollapsed] = useState(depth > 1);

  const template = (sourceNodeId && fieldPath) ? `{{${sourceNodeId}.${fieldPath}}}` : null;

  function startDrag(e) {
    if (!template) return;
    e.dataTransfer.setData("text/plain", template);
    e.dataTransfer.effectAllowed = "copy";
    e.stopPropagation();
  }

  function Draggable({ children }) {
    if (!template) return children;
    return (
      <span className="nio-drag-row" draggable onDragStart={startDrag} title={`Drag to insert: ${template}`}>
        <span className="nio-drag-handle" title={template}>⠿</span>
        {children}
      </span>
    );
  }

  if (data === null || data === undefined)
    return <Draggable><span className="nio-tree-null">null</span></Draggable>;
  if (typeof data === "boolean")
    return <Draggable><span className="nio-tree-bool">{String(data)}</span></Draggable>;
  if (typeof data === "number")
    return <Draggable><span className="nio-tree-num">{String(data)}</span></Draggable>;
  if (typeof data === "string") {
    const display = data.length > 120 ? data.slice(0, 120) + "…" : data;
    return <Draggable><span className="nio-tree-str">"{display}"</span></Draggable>;
  }

  if (Array.isArray(data)) {
    if (data.length === 0)
      return <Draggable><span style={{ color: "var(--text-muted)" }}>[ ] (empty)</span></Draggable>;
    const preview = `[ ${data.length} item${data.length > 1 ? "s" : ""} ]`;
    return (
      <div>
        <span className="nio-drag-row" draggable={!!template} onDragStart={startDrag}>
          {template && <span className="nio-drag-handle" title={template}>⠿</span>}
          <span className="nio-tree-expand" onClick={() => setCollapsed(c => !c)}>
            {collapsed ? "▶" : "▼"} {preview}
          </span>
        </span>
        {!collapsed && (
          <div className="nio-tree-indent">
            {data.slice(0, 30).map((item, i) => {
              const childPath = fieldPath ? `${fieldPath}[${i}]` : `[${i}]`;
              return (
                <div key={i} style={{ marginBottom: 2 }}>
                  <span style={{ color: "var(--text-muted-2)", fontSize: 9 }}>[{i}]</span>{" "}
                  <JsonSchemaTree data={item} depth={depth + 1} sourceNodeId={sourceNodeId} fieldPath={childPath} />
                </div>
              );
            })}
            {data.length > 30 && (
              <div style={{ color: "var(--text-muted-2)", fontSize: 9, fontStyle: "italic" }}>
                …{data.length - 30} more
              </div>
            )}
          </div>
        )}
      </div>
    );
  }

  if (typeof data === "object") {
    const keys = Object.keys(data);
    if (keys.length === 0)
      return <Draggable><span style={{ color: "var(--text-muted)" }}>{"{ }"} (empty)</span></Draggable>;
    const preview = `{ ${keys.slice(0, 3).join(", ")}${keys.length > 3 ? "…" : ""} }`;
    return (
      <div>
        <span className="nio-drag-row" draggable={!!template} onDragStart={startDrag}>
          {template && <span className="nio-drag-handle" title={template}>⠿</span>}
          <span className="nio-tree-expand" onClick={() => setCollapsed(c => !c)}>
            {collapsed ? "▶" : "▼"} {preview}
          </span>
        </span>
        {!collapsed && (
          <div className="nio-tree-indent">
            {keys.map(k => {
              const childPath = fieldPath ? `${fieldPath}.${k}` : k;
              return (
                <div
                  key={k}
                  className="nio-drag-row"
                  draggable={!!sourceNodeId}
                  onDragStart={e => {
                    e.dataTransfer.setData("text/plain", `{{${sourceNodeId}.${childPath}}}`);
                    e.dataTransfer.effectAllowed = "copy";
                    e.stopPropagation();
                  }}
                  style={{ marginBottom: 2, lineHeight: 1.7 }}
                >
                  {sourceNodeId && (
                    <span className="nio-drag-handle" title={`{{${sourceNodeId}.${childPath}}}`}>⠿</span>
                  )}
                  <div style={{ flex: 1 }}>
                    <span className="nio-tree-key">{k}:{" "}</span>
                    <JsonSchemaTree data={data[k]} depth={depth + 1} sourceNodeId={sourceNodeId} fieldPath={childPath} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    );
  }
  return <Draggable><span style={{ color: "var(--text-muted)" }}>{String(data)}</span></Draggable>;
}

/* Shows the data that went into or came out of a step. */
// ── NioBody ────────────────────────────────────────────────────────────────────
const NIO_DISPLAY_LINES = 500;

export function NioBody({ data, view, sourceNodeId, isTruncated }) {
  if (isTruncated) {
    const kb = data.__size ? Math.round(data.__size / 1024) : "?";
    return (
      <div style={{ color: "var(--text-muted-2)", fontSize: 11, padding: "6px 0" }}>
        <div style={{ color: "var(--warn)", marginBottom: 4 }}>⚠ Payload too large to display ({kb} KB)</div>
        <div style={{ fontSize: 10, color: "var(--text-muted-3)" }}>
          Exceeds the 5 MB display limit. Use a Transform or Run Script node to extract only the fields you need.
        </div>
      </div>
    );
  }
  if (data === undefined)
    return (
      <div style={{ color: "var(--text-muted-3)", fontSize: 11, fontStyle: "italic" }}>
        No data yet — run the flow first
      </div>
    );
  if (view === "schema")
    return (
      <div style={{ fontSize: 11, lineHeight: 1.8 }}>
        {sourceNodeId && (
          <div style={{ fontSize: 9, color: "var(--text-muted-2)", marginBottom: 6, fontStyle: "italic" }}>
            ⠿ drag any field into a config input to insert a template reference
          </div>
        )}
        <JsonSchemaTree data={data} depth={0} sourceNodeId={sourceNodeId} fieldPath={null} />
      </div>
    );

  const fullStr    = data === null ? "null" : (typeof data === "string" ? data : JSON.stringify(data, null, 2));
  const lines      = fullStr.split("\n");
  const capped     = lines.length > NIO_DISPLAY_LINES;
  const displayed  = capped ? lines.slice(0, NIO_DISPLAY_LINES).join("\n") : fullStr;
  function copyFull() { navigator.clipboard.writeText(fullStr).catch(() => {}); }

  return (
    <div>
      <pre className="nio-json">{displayed}</pre>
      {capped && (
        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          padding: "5px 8px", background: "var(--bg-soft)", borderTop: "1px solid var(--border)",
          fontSize: 10, color: "var(--text-muted-2)",
        }}>
          <span>Showing {NIO_DISPLAY_LINES} of {lines.length} lines ({Math.round(fullStr.length / 1024)} KB)</span>
          <button
            onClick={copyFull}
            style={{ background: "var(--bg-hover)", border: "none", color: "var(--text-muted)", borderRadius: 4, padding: "2px 8px", cursor: "pointer", fontSize: 10 }}
          >
            ⎘ Copy all
          </button>
        </div>
      )}
    </div>
  );
}
