import { useState, useEffect } from "react";
import { api, webhookUrl } from "../../api/client.js";

const POLLING = ["trigger.rss", "trigger.email", "trigger.file_watch"];

/** Explains how to start a flow for the first time; shown on trigger steps until the flow has a run. */
export function FirstRunHint({ type, graph, nodeConfig, disabled, runStatus }) {
  const [neverRun, setNeverRun] = useState(false);
  const relevant = type === "trigger.cron" || type === "trigger.webhook" || POLLING.includes(type);

  // Ask the server: runs can also start outside the canvas. runStatus changes when one starts here.
  useEffect(() => {
    if (!relevant) return;
    if (!graph) { setNeverRun(true); return; }
    let stale = false;
    api("GET", `/api/runs?flow_id=${graph.id}&page_size=1`)
      .then(r => { if (!stale) setNeverRun(r.total === 0); })
      .catch(() => { if (!stale) setNeverRun(false); });
    return () => { stale = true; };
  }, [relevant, graph?.id, runStatus]);

  if (!relevant || !neverRun) return null;
  if (type === "trigger.webhook" && !graph?.webhook_token) return null;  // the URL panel says why there is no URL

  const run = <>close this panel and press <strong>▶ Run</strong></>;
  let text;
  if (type === "trigger.cron" && disabled) {
    text = <>This step is disabled, so it does not start the flow. To try the flow now, {run}.</>;
  } else if (type === "trigger.cron" && graph?.enabled === false) {
    text = <>This flow is switched off, so it does not start by itself. To try it now, {run}.</>;
  } else if (type === "trigger.cron") {
    text = <>Once saved, it starts by itself at the next scheduled time. To try it now, {run}.</>;
  } else if (POLLING.includes(type)) {
    text = <>
      This step only checks for new items when the flow runs. To try it now, {run}.
      To check regularly, add a <strong>Cron Schedule</strong> step to this flow; it needs no connection.
    </>;
  } else if (disabled) {
    text = <>This step is disabled, so the address refuses requests. To try the flow now, {run}.</>;
  } else if (graph.enabled === false) {
    text = <>This flow is switched off, so its webhook refuses requests. Switch it on first.</>;
  } else if ((nodeConfig.secret || "").trim()) {
    text = <>
      Add the URL and the secret to the service that will call it, then trigger an event there.
      To try the flow without a signed request, {run}.
    </>;
  } else {
    text = <>
      Send a request to the URL above, for example from a terminal:
      <code style={{ display: "block", margin: "6px 0", padding: "5px 8px", background: "var(--bg-elev-2)",
                     border: "1px solid var(--border-strong)", borderRadius: 4, wordBreak: "break-all", color: "var(--accent-2)" }}>
        {`curl -X POST ${webhookUrl(graph)} -H "Content-Type: application/json" -d '{"test": true}'`}
      </code>
      Or {run} to try it without a request.
    </>;
  }

  return (
    <div role="note" style={{
      background: "var(--info-soft)", border: "1px solid var(--info-border)", borderRadius: 6,
      padding: "8px 10px", fontSize: 11, color: "var(--text-muted)", marginTop: 8, lineHeight: 1.6,
    }}>
      <div style={{ fontWeight: 600, color: "var(--text)", marginBottom: 2 }}>💡 This flow has never run</div>
      {!graph && <>Save the flow first. </>}{text}
    </div>
  );
}
