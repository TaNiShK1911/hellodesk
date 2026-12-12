"use client"

import { useApi, type Evaluation, type Insights as InsightsData } from "@/lib/api"
import { BarChart, CompareBars, HBars } from "./charts"
import { Empty, ErrorBox, INTENT_LABEL, LANG_LABEL, Loading, OUTCOME_LABEL, PageHeading, formatWhen } from "./shared"

const entries = (obj: Record<string, number>, labels: Record<string, string>) =>
  Object.entries(obj).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: labels[k] ?? k, value: v }))

export function Insights({ refreshKey }: { refreshKey: number }) {
  const { data, error, loading, reload } = useApi<InsightsData>("/api/insights", { pollMs: 8000, refreshKey })
  return <>
    <PageHeading eyebrow="A CLOSER LOOK" title="Insights" description="Understand the conversations happening around your clinic." />
    {loading && !data ? <Loading label="Loading insights" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : data && <>
      <div className="metrics-grid three">
        <article className="metric"><div className="metric-top"><span>Calls</span></div><div className="metric-number">{data.total_calls}</div><div className="metric-note">All time</div></article>
        <article className="metric"><div className="metric-top"><span>Handoff rate</span></div><div className="metric-number">{data.handoff_rate == null ? "—" : `${Math.round(data.handoff_rate * 100)}%`}</div><div className="metric-note">Calls passed to a person</div></article>
        <article className="metric"><div className="metric-top"><span>Corrections waiting</span></div><div className="metric-number">{data.corrections_pending}</div><div className="metric-note">From you, not yet used to retrain</div></article>
      </div>
      {data.total_calls === 0 ? <section className="panel" style={{ marginTop: 14 }}><Empty title="No calls to analyse yet" detail="Charts appear after the first call." /></section> : <>
        <section className="panel chart-panel"><div className="panel-heading"><div><h2>Calls per day</h2><p>Last {data.calls_per_day.length} days (UTC)</p></div></div>
          <div className="chart-wrap"><BarChart label="Calls per day" data={data.calls_per_day.map(d => ({ label: d.date.slice(5), value: d.count }))} /></div></section>
        <div className="three-col">
          <section className="panel chart-panel"><div className="panel-heading"><h2>Outcomes</h2></div><HBars data={entries(data.outcomes, OUTCOME_LABEL)} /></section>
          <section className="panel chart-panel"><div className="panel-heading"><h2>What callers want</h2></div><HBars data={entries(data.intents, INTENT_LABEL)} /></section>
          <section className="panel chart-panel"><div className="panel-heading"><h2>Languages</h2></div><HBars data={entries(data.languages, LANG_LABEL)} /></section>
        </div></>}
      <Evaluation evaluation={data.evaluation} />
    </>}
  </>
}

const pct = (v: number | null | undefined) => (v == null ? "n/a" : `${(v * 100).toFixed(1)}%`)

function Evaluation({ evaluation }: { evaluation: Evaluation | null }) {
  if (!evaluation || !evaluation.models || !Object.keys(evaluation.models).length) return <section className="panel chart-panel"><div className="panel-heading"><div><h2>Generic vs adapted model</h2><p>How a small model trained on call transcripts compares with a general model.</p></div></div>
    <Empty title="No evaluation results yet" detail="Results appear after running python ml/evaluate.py. Numbers here only ever come from ml/results/latest.json." /></section>
  const names = Object.keys(evaluation.models)
  const m = (k: keyof Evaluation["models"][string]) => names.map(n => evaluation.models[n][k] as number | null)
  return <section className="panel chart-panel">
    <div className="panel-heading"><div><h2>Generic vs adapted model</h2><p>Held-out test set{evaluation.dataset?.test_size ? ` of ${evaluation.dataset.test_size} conversations` : ""}. {evaluation.generated_at ? `Run ${formatWhen(evaluation.generated_at)}.` : ""}</p></div>
      {evaluation.dataset?.synthetic && <span className="badge badge-warn">Synthetic data</span>}</div>
    <div className="chart-wrap"><CompareBars series={names} groups={[{ label: "Intent accuracy", values: m("intent_accuracy") }, { label: "Handoff precision", values: m("handoff_precision") }, { label: "Handoff recall", values: m("handoff_recall") }]} /></div>
    <div className="data-table"><div className="data-head eval-row"><span>MODEL</span><span>INTENT ACC.</span><span>HANDOFF P / R</span><span>LATENCY</span><span>COST / 1K</span></div>
      {names.map(n => { const r = evaluation.models[n]; return <div key={n} className="data-row static eval-row"><strong>{n}</strong><span>{pct(r.intent_accuracy)}</span><span>{pct(r.handoff_precision)} / {pct(r.handoff_recall)}</span><span>{r.avg_latency_ms == null ? "n/a" : `${r.avg_latency_ms.toFixed(0)} ms`}</span><span>{r.cost_per_1k_usd == null ? "n/a" : `$${r.cost_per_1k_usd.toFixed(3)}`}</span></div> })}</div>
    <p className="retention-note">{evaluation.path ? `Training path: ${evaluation.path}. ` : ""}{evaluation.dataset?.note ?? ""}{evaluation.note ? ` ${evaluation.note}` : ""}</p>
  </section>
}
