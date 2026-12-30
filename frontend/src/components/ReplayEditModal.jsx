import { useState, useRef } from "react";
import { useFocusTrap } from "./useFocusTrap.js";

/**
 * ReplayEditModal — lets the user edit the trigger payload before replaying a run.
 *
 * Props:
 *   runId       {number|string} — ID of the run to replay
 *   payload     {string}        — JSON string of the initial payload (pre-filled)
 *   onClose     {function}      — called when the modal is dismissed
 *   onSubmit    {function}      — called with (runId, payloadString) when the user confirms
 */
export function ReplayEditModal({ runId, payload: initPayload, onClose, onSubmit }) {
  const [payload, setPayload] = useState(initPayload || "{}");
  const [submitting, setSubmitting] = useState(false);
  const ref = useRef(null);
  useFocusTrap(ref, onClose);

  async function handleSubmit() {
    if (submitting) return;
    setSubmitting(true);
    try {
      await onSubmit(runId, payload);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-overlay"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        className="modal"
        ref={ref}
        style={{ maxWidth: 480, padding: "20px 24px" }}
        role="dialog"
        aria-modal="true"
        aria-label="Replay with custom payload"
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            marginBottom: 14,
          }}
        >
          <span style={{ fontWeight: 700, fontSize: 14, color: "var(--text)" }}>
            ✏ Replay Run #{runId} with Custom Payload
          </span>
          <button
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Close"
          >
            ✕
          </button>
        </div>

        <p style={{ color: "var(--text-muted)", fontSize: 12, marginBottom: 12 }}>
          Edit the trigger payload below. The run will be re-enqueued with this
          data instead of the original.
        </p>

        <textarea
          value={payload}
          onChange={(e) => setPayload(e.target.value)}
          rows={10}
          style={{
            width: "100%",
            boxSizing: "border-box",
            background: "var(--bg-soft)",
            border: "1px solid var(--border-strong)",
            borderRadius: 6,
            padding: "8px 10px",
            color: "var(--text)",
            fontFamily: "monospace",
            fontSize: 12,
            resize: "vertical",
            outline: "none",
          }}
          aria-label="Payload JSON"
          spellCheck={false}
        />

        <div
          style={{
            display: "flex",
            gap: 8,
            marginTop: 14,
            justifyContent: "flex-end",
          }}
        >
          <button className="btn btn-ghost" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button
            className="btn btn-success"
            onClick={handleSubmit}
            disabled={submitting}
          >
            {submitting ? "Running…" : "▶ Run with this payload"}
          </button>
        </div>
      </div>
    </div>
  );
}
