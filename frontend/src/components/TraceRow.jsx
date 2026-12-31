import { useState } from "react";
import { fmtDur } from "./time.js";

const DOT = { ok: "var(--success)", error: "var(--danger)", skipped: "var(--text-muted-2)" };

/** When the steps of a run started and ended, or null for a run that did not record it. */
function timeSpan(traces) {
  const timed = traces.filter(t => t.started_at && t.ended_at);
  if (!timed.length) return null;
  const start = Math.min(...timed.map(t => t.started_at));
  return { start, length: Math.max(...timed.map(t => t.ended_at)) - start };
}

/** A step on the timeline of its run. A step in a loop is paler: it did not run all that time. */
function TimeBar({ t, span }) {
  if (!t.started_at || !t.ended_at) return null;
  const from  = t.started_at - span.start;
  const to    = t.ended_at - span.start;
  const after = ms => ms > 0 ? fmtDur(ms) : "0ms";
  const text  = t.runs > 0
    ? `Ran ${t.runs} time${t.runs === 1 ? "" : "s"} between ${after(from)} and ${after(to)}, ${after(t.duration_ms)} in total`
    : `Started after ${after(from)}, took ${after(t.duration_ms)}`;
  const part  = ms => `${100 * ms / Math.max(span.length, 1)}%`;
  return (
    <div className="time-track" role="img" aria-label={text} title={text}>
      <div
        className={`time-bar${t.status === "error" ? " err" : ""}${t.runs > 0 ? " loop" : ""}`}
        style={{ left: `min(${part(from)}, 100% - 3px)`, width: part(to - from) }}
      />
    </div>
  );
}

/** The steps of a run, one row each. */
export function TraceTable({ traces }) {
  const span = timeSpan(traces);
  return (
    <div className="trace-table">
      <table>
        <thead>
          <tr><th style={{ width: 18 }}></th><th>Step</th><th className="extra-col">Type</th>
            {span && <th className="time-col">Timeline{span.length > 0 && <span> · {fmtDur(span.length)}</span>}</th>}
            <th>Duration</th><th className="extra-col">Attempts</th><th>Input / Output</th></tr>
        </thead>
        <tbody>{traces.map((t, i) => <TraceRow key={i} t={t} span={span} />)}</tbody>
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
 *   span   {object}   — time span of the run, or null to leave the timeline out
 */
function TraceRow({ t, span }) {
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
        <td className="extra-col" style={{ fontFamily: "monospace", fontSize: 11, color: "var(--text-muted)" }}>
          {t.type}
        </td>
        {span && <td className="time-col"><TimeBar t={t} span={span} /></td>}
        <td style={{ color: "var(--text-muted)", whiteSpace: "nowrap" }}>{fmtDur(t.duration_ms)}</td>
        <td className="extra-col" style={{ color: "var(--text-muted)", textAlign: "center" }}>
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
          <td colSpan={span ? 7 : 6} style={{ padding: "0 10px 10px" }}>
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
