import "./approvals.css";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";

/**
 * Flows that wait for an answer from whoever is looking, with the buttons to
 * give it. Shows nothing while there are none.
 *
 * Props: graphId (only this flow), every (seconds between looks), showToast
 */
export function Approvals({ graphId, every, showToast }) {
  const [waiting, setWaiting] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const all = await api("GET", "/api/approvals/waiting");
      setWaiting(graphId ? all.filter(a => a.graph_id === graphId) : all);
    } catch { /* the next look may work */ }
  }, [graphId]);

  useEffect(() => {
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, every * 1000);
    return () => clearInterval(timer);
  }, [load, every]);

  async function answer(item, approved) {
    setBusy(true);
    try {
      await api("POST", `/api/approvals/${item.id}/answer`, { approved });
      showToast(approved ? "Approved" : "Rejected");
    } catch (e) { showToast(e.message, "error"); }
    await load();
    setBusy(false);
  }

  if (waiting.length === 0) return null;
  return (
    <section className={graphId ? "approvals on-canvas" : "approvals"} aria-label="Waiting for your answer" role="status">
      {waiting.map(a => (
        <div key={a.id}>
          <p>
            <strong>{graphId ? a.subject : `${a.graph_name}: ${a.subject}`}</strong>
            {a.message && <span>{a.message}</span>}
          </p>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => answer(a, false)}>Reject</button>
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => answer(a, true)}>Approve</button>
        </div>
      ))}
    </section>
  );
}
