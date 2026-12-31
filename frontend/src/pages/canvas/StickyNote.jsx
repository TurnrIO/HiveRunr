// ── Sticky note colour palette ─────────────────────────────────────────────────
// The text has the colour of the theme, so that it can be read in both
export const NOTE_COLORS = { amber: "#b45309", blue: "#2563eb", green: "#059669", purple: "#7c3aed", red: "#dc2626", slate: "#475569" };

export function StickyNote({ id, data, selected }) {
  const cfg  = data.config || {};
  const text = cfg.text || "Double-click to edit in config panel →";
  const clr  = NOTE_COLORS[cfg.colour] || NOTE_COLORS.amber;
  const w    = cfg.width  ? (parseInt(cfg.width)  || 200) : 200;
  const h    = cfg.height ? (parseInt(cfg.height) || 100) : 100;
  return (
    <div
      className={`note-node${selected ? " selected" : ""}`}
      style={{
        background: `color-mix(in srgb, ${clr} 14%, var(--bg-elev))`,
        borderColor: clr,
        minWidth: w + "px",
        minHeight: h + "px",
        boxShadow: selected
          ? `0 0 0 2px ${clr}66, 0 4px 12px rgba(0,0,0,.3)`
          : "0 4px 12px rgba(0,0,0,.3)",
      }}
    >
      <div className="note-body">{text}</div>
      <div className="note-id">#{id}</div>
    </div>
  );
}
