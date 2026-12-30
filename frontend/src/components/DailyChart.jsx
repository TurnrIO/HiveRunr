import { useState } from "react";

const dayLabel = day => new Date(`${day}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** A round number at or above max, so that the axis reads 0 / half / top. */
function roundUp(max) {
  if (max <= 2) return 2;
  const unit = 10 ** Math.floor(Math.log10(max));
  return [1, 2, 4, 6, 8, 10].map(n => n * unit).find(n => n >= max);
}

/**
 * Columns per day, stacked when there is more than one series.
 * series: [{ key, label, color }], in order from the baseline up.
 */
export function DailyChart({ label, daily, series, format = n => n.toLocaleString() }) {
  const [active, setActive] = useState(null);
  const sum = d => series.reduce((n, s) => n + (d[s.key] || 0), 0);
  const top = roundUp(Math.max(...daily.map(sum), 0));
  const every = Math.ceil(daily.length / 6);
  const place = i => `${((i + 0.5) / daily.length) * 100}%`;
  const describe = d => `${dayLabel(d.day)}: ${series.map(s => `${s.label} ${format(d[s.key] || 0)}`).join(", ")}`;

  return (
    <>
      <div className="chart" role="group" aria-label={label}>
        <div className="chart-plot">
          {[top, top / 2, 0].map(v => (
            <div key={v} className="chart-grid" style={{ bottom: `${(v / top) * 100}%`, borderColor: v ? undefined : "transparent" }}>
              <span>{format(v)}</span>
            </div>
          ))}
          <div className="chart-cols" onMouseLeave={() => setActive(null)}>
            {daily.map((d, i) => (
              <div key={d.day} className="chart-col" role="img" tabIndex={0} aria-label={describe(d)}
                onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
                {[...series].reverse().map(s => d[s.key] > 0 && (
                  <div key={s.key} className="chart-bar" style={{ height: `${(d[s.key] / top) * 100}%`, background: s.color }} />
                ))}
              </div>
            ))}
          </div>
          {active != null && daily[active] && (
            <div className="chart-tip" style={{ left: `clamp(60px, ${place(active)}, calc(100% - 60px))` }}>
              {series.map(s => (
                <div key={s.key}><strong>{format(daily[active][s.key] || 0)}</strong> {s.label.toLowerCase()}</div>
              ))}
              {dayLabel(daily[active].day)}
            </div>
          )}
        </div>
        <div className="chart-days" aria-hidden="true">
          {daily.map((d, i) => (daily.length - 1 - i) % every === 0 && (
            <span key={d.day} style={{ left: place(i) }}>{dayLabel(d.day)}</span>
          ))}
        </div>
      </div>
      <details className="chart-table">
        <summary>Show as table</summary>
        <div>
          <table>
            <thead><tr><th>Day</th>{series.map(s => <th key={s.key}>{s.label}</th>)}</tr></thead>
            <tbody>
              {[...daily].reverse().map(d => (
                <tr key={d.day}><td>{dayLabel(d.day)}</td>{series.map(s => <td key={s.key}>{format(d[s.key] || 0)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
