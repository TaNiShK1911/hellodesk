"use client"

import { useState } from "react"
import { RefreshCw } from "lucide-react"
import { post, useApi, type Evaluation, type Insights as InsightsData, type RetrainStatus } from "@/lib/api"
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
      <Retrain refreshKey={refreshKey} />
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
    <div className="panel-heading"><div><h2>Generic vs adapted model</h2><p>Held-out test set{evaluation.dataset?.test_size ? ` of ${evaluation.dataset.test_size} caller turns` : ""}{evaluation.dataset?.test_conversations ? ` from ${evaluation.dataset.test_conversations} conversations` : ""}. {evaluation.generated_at ? `Run ${formatWhen(evaluation.generated_at)}.` : ""}</p></div>
      {evaluation.dataset?.synthetic && <span className="badge badge-warn">Synthetic data</span>}</div>
    <div className="chart-wrap"><CompareBars series={names} groups={[{ label: "Intent accuracy", values: m("intent_accuracy") }, { label: "Handoff precision", values: m("handoff_precision") }, { label: "Handoff recall", values: m("handoff_recall") }]} /></div>
    <div className="data-table"><div className="data-head eval-row"><span>MODEL</span><span>INTENT ACC.</span><span>HANDOFF P / R</span><span>LATENCY</span><span>COST / 1K</span></div>
      {names.map(n => { const r = evaluation.models[n]; return <div key={n} className="data-row static eval-row"><span className="eval-name"><strong>{n}</strong></span><span data-label="Intent accuracy">{pct(r.intent_accuracy)}</span><span data-label="Handoff precision / recall">{pct(r.handoff_precision)} / {pct(r.handoff_recall)}</span><span data-label="Latency">{r.avg_latency_ms == null ? "n/a" : `${r.avg_latency_ms.toFixed(0)} ms`}</span><span data-label="Cost per 1k">{r.cost_per_1k_usd == null ? "n/a" : r.cost_per_1k_usd === 0 ? "$0 (local)" : `$${r.cost_per_1k_usd.toFixed(3)}`}</span></div> })}</div>
    {evaluation.subsets && <div className="subset-grid">{(["unseen_phrasing", "noisy"] as const).filter(k => evaluation.subsets?.[k]).map(k => <div key={k}><h3>{k === "unseen_phrasing" ? "New wording (never seen in training)" : "Noisy speech"}</h3>
      {names.map(n => { const r = evaluation.subsets![k][n]; return r ? <div key={n} className="subset-row"><span className="subset-name">{n}</span><strong>{pct(r.intent_accuracy)}</strong><small>n={r.n}</small></div> : null })}</div>)}</div>}
    <p className="retention-note">{evaluation.path ? `Training path: ${evaluation.path}. ` : ""}{evaluation.dataset?.note ?? ""}{evaluation.note ? ` ${evaluation.note}` : ""}</p>
  </section>
}

const STATE_WORD = { idle: "Ready", running: "Training…", finished: "Finished", failed: "Failed" }

function Retrain({ refreshKey }: { refreshKey: number }) {
  const { data, reload } = useApi<RetrainStatus>("/api/retrain/status", { pollMs: 3000, refreshKey })
  const [err, setErr] = useState<string | null>(null)
  const running = data?.state === "running"
  const start = async () => {
    setErr(null)
    try { await post("/api/retrain"); reload() } catch (e) { setErr(e instanceof Error ? e.message : "Could not start") }
  }
  const last = data?.last
  return <section className="panel chart-panel">
    <div className="panel-heading"><div><h2>Teach your receptionist</h2><p>Corrections you mark in call transcripts become training data. Retraining continues from the current model and is only kept if it does not get worse on the held-out test set.</p></div>
      <button className="outline-button solid" onClick={start} disabled={running || !data || data.pending_corrections === 0}><RefreshCw size={14} className={running ? "spin" : ""} /> {running ? "Retraining…" : "Retrain"}</button></div>
    <div className="retrain-body">
      <p><strong>{data?.pending_corrections ?? "…"}</strong> correction{data?.pending_corrections === 1 ? "" : "s"} waiting. <span className={`mode mode-${data?.state === "failed" ? "off" : data?.state === "running" ? "mock" : "live"}`}>{data ? STATE_WORD[data.state] : ""}</span> {data?.message}</p>
      {err && <p className="form-bad" role="alert">{err}</p>}
      {last && <div className="retrain-last"><p>Last retrain: {last.promoted ? "kept" : "not kept (it made the test set worse)"} · fixed {last.fixed} of {last.corrections_used} corrected examples · test intent accuracy {last.test_intent_accuracy.old == null ? "n/a" : `${(last.test_intent_accuracy.old * 100).toFixed(1)}%`} → {(last.test_intent_accuracy.new * 100).toFixed(1)}% · {last.seconds}s</p>
        <ul>{last.examples.slice(0, 6).map((e, i) => <li key={i}><span className={e.fixed ? "fixed" : e.broken ? "broken" : ""}>{e.fixed ? "Fixed" : e.broken ? "Broke" : "Same"}</span> “{e.text}” · was {e.old}, now {e.new} (you said {e.correct})</li>)}</ul>
        <small>{last.note}</small></div>}
    </div></section>
}
