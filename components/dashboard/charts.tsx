"use client"

/** Plain-SVG charts that follow the dashboard palette (CSS variables), no chart library. */

export function BarChart({ data, label }: { data: { label: string; value: number }[]; label: string }) {
  const width = 900, height = 150, pad = 22
  const max = Math.max(1, ...data.map(d => d.value))
  const step = (width - pad * 2) / data.length
  const barW = Math.min(28, step * 0.62)
  return <svg viewBox={`0 0 ${width} ${height + 24}`} role="img" aria-label={label} className="chart bar-chart">
    <line x1={pad} x2={width - pad} y1={height} y2={height} className="chart-axis" />
    {data.map((d, i) => {
      const h = (d.value / max) * (height - 22)
      const x = pad + i * step + (step - barW) / 2
      return <g key={d.label}>
        <rect x={x} y={height - h} width={barW} height={Math.max(h, d.value ? 2 : 0)} rx={3} className="chart-bar"><title>{`${d.label}: ${d.value}`}</title></rect>
        {d.value > 0 && <text x={x + barW / 2} y={height - h - 5} textAnchor="middle" className="chart-value">{d.value}</text>}
        {(data.length <= 8 || i % 2 === 0) && <text x={x + barW / 2} y={height + 15} textAnchor="middle" className="chart-label">{d.label}</text>}
      </g>
    })}
  </svg>
}

export function HBars({ data, total }: { data: { label: string; value: number }[]; total?: number }) {
  const sum = total ?? data.reduce((n, d) => n + d.value, 0)
  if (!sum) return null
  return <ul className="hbars">{data.map(d => <li key={d.label}><span className="hbar-label">{d.label}</span><span className="hbar-track"><i style={{ width: `${(d.value / sum) * 100}%` }} /></span><span className="hbar-value">{d.value}<small> · {Math.round((d.value / sum) * 100)}%</small></span></li>)}</ul>
}

/** Grouped bars for comparing models on a 0..1 metric. */
export function CompareBars({ groups, series }: { groups: { label: string; values: (number | null)[] }[]; series: string[] }) {
  const width = 560, height = 170, pad = 24
  const step = (width - pad * 2) / groups.length
  const barW = Math.min(34, (step * 0.8) / series.length)
  return <svg viewBox={`0 0 ${width} ${height + 40}`} role="img" aria-label={`Comparison of ${series.join(" and ")}`} className="chart">
    <line x1={pad} x2={width - pad} y1={height} y2={height} className="chart-axis" />
    {[0.5, 1].map(t => <line key={t} x1={pad} x2={width - pad} y1={height - t * (height - 24)} y2={height - t * (height - 24)} className="chart-grid" />)}
    {groups.map((g, gi) => {
      const x0 = pad + gi * step + (step - barW * series.length - 4 * (series.length - 1)) / 2
      return <g key={g.label}>
        {g.values.map((v, si) => {
          const x = x0 + si * (barW + 4)
          if (v == null) return <text key={si} x={x + barW / 2} y={height - 6} textAnchor="middle" className="chart-label">n/a</text>
          const h = v * (height - 24)
          return <g key={si}><rect x={x} y={height - h} width={barW} height={Math.max(h, 1)} rx={3} className={`chart-bar series-${si}`}><title>{`${series[si]} · ${g.label}: ${(v * 100).toFixed(1)}%`}</title></rect>
            <text x={x + barW / 2} y={height - h - 5} textAnchor="middle" className="chart-value">{(v * 100).toFixed(0)}%</text></g>
        })}
        <text x={pad + gi * step + step / 2} y={height + 17} textAnchor="middle" className="chart-label">{g.label}</text>
      </g>
    })}
    {series.map((s, i) => <g key={s} transform={`translate(${pad + i * 120},${height + 30})`}><rect width={9} height={9} rx={2} className={`chart-bar series-${i}`} /><text x={14} y={8} className="chart-label">{s}</text></g>)}
  </svg>
}
