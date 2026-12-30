import { useState } from "react";
import { fmtDur } from "./time.js";

const DOT = { ok: "var(--success)", error: "var(--danger)", skipped: "var(--text-muted-2)" };

/** The steps of a run, one row each. */
export function TraceTable({ traces }) {
  return (
    <div className="trace-table">
      <table>
        <thead>
          <tr><th style={{ width: 18 }}></th><th>Step</th><th>Type</th><th>Duration</th><th>Attempts</th><th>Input / Output</th></tr>
        </thead>
        <tbody>{traces.map((t, i) => <TraceRow key={i} t={t} />)}</tbody>
      </table>
    </div>
  );
}

/**
 * TraceRow — expandable table row for a single node trace entry.
 *
 * Props:
 *   t      {object}   — trace object { node_id, label, type, status, duration_ms,
 *                        attempts, input, output, error, runs }; a step in a loop has
 *                        one trace, and runs says how often it ran
 */
function TraceRow({ t }) {
  const [open, setOpen] = useState(false);
  const hasDetail = t.input || t.output || t.error;

  return (
    <>
      <tr
        className="expandable-row"
        onClick={() => hasDetail && setOpen((o) => !o)}
        style={{ cursor: hasDetail ? "pointer" : "default" }}
      >
        <td>
          <span
            className="trace-status-dot"
            style={{ background: DOT[t.status] || "var(--text-muted-2)" }}
          />
        </td>
        <td style={{ color: "var(--text)", fontWeight: 500 }}>
          {t.label || t.node_id}
          {t.runs > 0 && (
            <span title="Times this step ran in the loop" style={{ color: "var(--text-muted)", fontWeight: 400 }}> ×{t.runs}</span>
          )}
        </td>
        <td style={{ fontFamily: "monospace", fontSize: 11, color: "var(--text-muted)" }}>
          {t.type}
        </td>
        <td style={{ color: "var(--text-muted)" }}>{fmtDur(t.duration_ms)}</td>
        <td style={{ color: "var(--text-muted)", textAlign: "center" }}>
          {t.attempts || 1}
        </td>
        <td style={{ color: t.status === "error" ? "var(--danger)" : "var(--text-muted-2)", fontSize: 11 }}>
          {t.status === "error"
            ? t.error
            : hasDetail
            ? open
              ? "▲ hide"
              : "▼ show"
            : "—"}
        </td>
      </tr>

      {open && hasDetail && (
        <tr>
          <td colSpan={6} style={{ padding: "0 10px 10px" }}>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "1fr 1fr",
                gap: 8,
              }}
            >
              {t.input && (
                <div>
                  <div
                    style={{
                      fontSize: 10,
                      color: "var(--text-muted-2)",
                      marginBottom: 4,
                      textTransform: "uppercase",
                      letterSpacing: ".06em",
                    }}
                  >
                    Input
                  </div>
                  <pre
                    style={{
                      background: "var(--bg-soft)",
                      border: "1px solid var(--border)",
                      borderRadius: 6,
                      padding: "8px 10px",
                      fontSize: 11,
                      color: "var(--text-muted)",
                      whiteSpace: "pre-wrap",
                      maxHeight: 200,
                      overflow: "auto",
                      margin: 0,
                    }}
                  >
                    {typeof t.input === "string"
                      ? t.input
                      : JSON.stringify(t.input, null, 2)}
                  </pre>
                </div>
              )}

              {(t.output || t.error) && (
                <div>
                  <div
                    style={{
                      fontSize: 10,
                      color: "var(--text-muted-2)",
                      marginBottom: 4,
                      textTransform: "uppercase",
                      letterSpacing: ".06em",
                    }}
                  >
                    {t.error ? "Error" : "Output"}
                  </div>
                  <pre
                    style={{
                      background: "var(--bg-soft)",
                      border: `1px solid ${t.error ? "var(--danger-border)" : "var(--border)"}`,
                      borderRadius: 6,
                      padding: "8px 10px",
                      fontSize: 11,
                      color: t.error ? "var(--danger)" : "var(--text-muted)",
                      whiteSpace: "pre-wrap",
                      maxHeight: 200,
                      overflow: "auto",
                      margin: 0,
                    }}
                  >
                    {t.error ||
                      (typeof t.output === "string"
                        ? t.output
                        : JSON.stringify(t.output, null, 2))}
                  </pre>
                </div>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
