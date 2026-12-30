import { useState } from "react";
import { TemplateDialog } from "../../components/TemplateDialog.jsx";
import { TemplateGallery } from "../../components/TemplateGallery.jsx";
import { ViewerBanner } from "../../components/ViewerBanner.jsx";
import { useAuth } from "../../contexts/AuthContext.jsx";

export function Templates({ showToast }) {
  const { currentUser } = useAuth();
  const [chosen, setChosen] = useState(null);
  const readOnly = currentUser?.role === "viewer";
  return (
    <div className="page">
      {readOnly && <ViewerBanner />}
      <h1 className="page-title" style={{ marginBottom: 6 }}>Templates</h1>
      <p style={{ fontSize: 13, color: "var(--text-muted-2)", marginBottom: 18 }}>
        Pick a template, fill in what it needs, and the new flow opens in the canvas.
      </p>
      <TemplateGallery readOnly={readOnly} onChoose={setChosen} />
      {chosen && (
        <TemplateDialog template={chosen} showToast={showToast} onClose={() => setChosen(null)}
          onCreated={flow => { window.location.href = `/canvas#flow-${flow.slug}`; }} />
      )}
    </div>
  );
}
