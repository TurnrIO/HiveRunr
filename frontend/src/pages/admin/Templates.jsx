import { PageHeader } from "../../components/PageHeader.jsx";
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
      <PageHeader title="Templates" desc="Pick a template, fill in what it needs, and the new flow opens in the canvas." />
      <TemplateGallery readOnly={readOnly} onChoose={setChosen} />
      {chosen && (
        <TemplateDialog template={chosen} showToast={showToast} onClose={() => setChosen(null)}
          onCreated={flow => { window.location.href = `/canvas#flow-${flow.slug}`; }} />
      )}
    </div>
  );
}
