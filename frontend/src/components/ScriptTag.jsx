/** Marks a run that came from a script, next to its readable name. */
export function ScriptTag({ script }) {
  if (!script) return null;
  const file = script.endsWith(".py") ? script : `${script}.py`;
  return (
    <span title={file} style={{
      flexShrink: 0, marginLeft: 6, fontSize: 10, fontWeight: 400, color: "var(--text-muted)",
      background: "var(--bg-soft)", border: "1px solid var(--border)", borderRadius: 10, padding: "1px 6px",
    }}>script</span>
  );
}
