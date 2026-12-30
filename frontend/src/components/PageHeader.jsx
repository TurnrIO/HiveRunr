import { useEffect } from "react";

/** Title of an admin page: also names the browser tab. `beside` sits next to the title, `children` are the actions on the right. */
export function PageHeader({ title, desc, beside, children }) {
  useEffect(() => {
    document.title = `${title} — HiveRunr`;
    return () => { document.title = "HiveRunr"; };
  }, [title]);
  return (
    <div className="page-header">
      <div>
        <div className="page-heading"><h1 className="page-title">{title}</h1>{beside}</div>
        {desc && <p className="page-desc">{desc}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  );
}
