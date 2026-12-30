import { nodeIssues } from "./canvasHelpers.js";

/**
 * Shown above the canvas while a flow is not ready: what is still to fill in,
 * and that the flow is switched off.
 */
export function SetupBanner({ graph, nodes, edges, credentials, readOnly, onOpenNode, onSwitchOn }) {
  if (!graph || readOnly) return null;
  const names = new Set(credentials.map(c => c.name));
  const todo = nodes.flatMap(n => nodeIssues(n, edges, names).filter(i => i.setup).map(i => ({ ...i, node: n })));
  if (graph.enabled && todo.length === 0) return null;

  return (
    <div className="setup-banner" role="status">
      {todo.length > 0 ? (
        <>
          <strong>To finish this flow:</strong>
          {todo.map((t, i) => (
            <button key={i} type="button" onClick={() => onOpenNode(t.node)}>{t.node.data.label || t.node.data.type}: {t.msg}</button>
          ))}
          {todo.some(t => t.credential) && <a href="/credentials" target="_blank" rel="noopener">Add a credential ↗</a>}
        </>
      ) : <strong>Everything is filled in.</strong>}
      {!graph.enabled && (
        <span className="setup-off">
          Switched off: schedules and webhooks don't start this flow.
          {todo.length === 0 && <button type="button" className="btn btn-primary btn-sm" onClick={onSwitchOn}>Switch on</button>}
        </span>
      )}
    </div>
  );
}
