import "./templates.css";

const STEP_ICONS = {
  "trigger.cron": "⏰ Scheduled", "trigger.webhook": "🔗 Webhook", "trigger.manual": "▶ Manual",
};

/** One template: what it does, how it starts and what it needs. */
export function TemplateCard({ template: t, onUse, disabled }) {
  const start = STEP_ICONS[t.step_types.find(s => STEP_ICONS[s])];
  return (
    <article className="template-card">
      <header>
        <h3>{t.name}</h3>
        <span className="template-category">{t.category}</span>
      </header>
      <p>{t.description}</p>
      <div className="template-needs">
        {t.setup.length === 0
          ? <span className="template-ready">✓ Works right away</span>
          : <><strong>You need:</strong> {t.setup.map(s => s.label).join(", ")}</>}
      </div>
      <footer>
        <span>{start} · {t.node_count} steps</span>
        <button className="btn btn-primary btn-sm" disabled={disabled} onClick={() => onUse(t)}>Use template</button>
      </footer>
    </article>
  );
}
