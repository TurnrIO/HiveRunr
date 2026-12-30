/** Small line icons, drawn in the text colour. Add a shape here when a page needs a new one. */
const SHAPES = {
  logo:       "M13 2 4 14h7l-1 8 9-12h-7z",
  dashboard:  "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z",
  flows:      "M3 5h6v5H3zM15 14h6v5h-6zM9 7.5h3a2 2 0 0 1 2 2v5a2 2 0 0 0 1 2",
  templates:  "M12 3 3 8l9 5 9-5zM3 12.5l9 5 9-5M3 17l9 5 9-5",
  scripts:    "m8 8-5 4 5 4M16 8l5 4-5 4M13.5 5l-3 14",
  runs:       "M4 6h.01M4 12h.01M4 18h.01M9 6h11M9 12h11M9 18h11",
  metrics:    "M4 20V4M4 20h16M8.5 16v-4M13 16V8M17.5 16v-6",
  schedules:  "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7.5V12l3 2",
  credentials:"M8 11a4 4 0 1 0 0 8 4 4 0 0 0 0-8M11 12l9-9M16 7l3 3",
  users:      "M9 4a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6M18 14.5a6.5 6.5 0 0 1 3.5 5.5",
  audit:      "M6 3h9l4 4v14H6zM9.5 12h6M9.5 16h6",
  workspaces: "M4 21V4h9v17M13 9h7v12M2 21h20M7.5 8h2M7.5 12h2M7.5 16h2M16 13h1M16 17h1",
  settings:   "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5",
  system:     "M3 12h4l3-8 4 16 3-8h4",
  search:     "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M16 16l5 5",
  sun:        "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon:       "M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5",
  keyboard:   "M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M8 14h8",
  signout:    "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
};

export function Icon({ name, size = 16 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={SHAPES[name]} />
    </svg>
  );
}
