import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import { TemplateCard } from "./TemplateCard.jsx";
import { useResilientLoad } from "./useResilientLoad.js";

const READY = "Works right away";

/** All templates with filters. onChoose(template) runs when one is picked. */
export function TemplateGallery({ readOnly, onChoose }) {
  const [templates, setTemplates] = useState([]);
  const [filter, setFilter] = useState("All");

  const fetchTemplates = useCallback(() => api("GET", "/api/templates"), []);
  const { load, loading, loadError } = useResilientLoad(fetchTemplates, {
    onSuccess: rows => setTemplates((rows || []).sort((a, b) => a.setup.length - b.setup.length)),   // easiest first
    onHardError: () => setTemplates([]),
    getErrorMessage: e => e.message || "Failed to load templates",
  });
  useEffect(() => { load(); }, [load]);

  if (loading) return <div className="empty-state">Loading templates…</div>;
  if (loadError) return <div className="empty-state">{loadError}</div>;

  const filters = ["All", READY, ...new Set(templates.map(t => t.category))];
  const shown = templates.filter(t => filter === "All" || (filter === READY ? t.setup.length === 0 : t.category === filter));

  return (
    <>
      <div className="template-filters">
        {filters.map(f => (
          <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>{f}</button>
        ))}
      </div>
      <div className="template-grid">
        {shown.map(t => <TemplateCard key={t.slug} template={t} disabled={readOnly} onUse={onChoose} />)}
      </div>
    </>
  );
}
