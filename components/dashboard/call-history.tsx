"use client"

import { useEffect, useState } from "react"
import { ArrowLeft, Check, ChevronRight, Flag, Trash2, X } from "lucide-react"
import { INTENTS, del, post, useApi, type CallDetail, type CallRow, type Turn } from "@/lib/api"
import { Badge, Empty, ErrorBox, INTENT_LABEL, LANG_LABEL, Loading, OutcomeBadge, PageHeading, REASON_LABEL, formatDuration, formatWhen } from "./shared"

export function CallHistory({ refreshKey, selectedId, onSelect }: { refreshKey: number; selectedId: number | null; onSelect: (id: number | null) => void }) {
  return selectedId ? <Transcript id={selectedId} refreshKey={refreshKey} onBack={() => onSelect(null)} /> : <CallList refreshKey={refreshKey} onSelect={onSelect} />
}

function CallList({ refreshKey, onSelect }: { refreshKey: number; onSelect: (id: number) => void }) {
  const [outcome, setOutcome] = useState(""), [language, setLanguage] = useState(""), [intent, setIntent] = useState(""), [query, setQuery] = useState(""), [debounced, setDebounced] = useState("")
  useEffect(() => { const t = setTimeout(() => setDebounced(query.trim()), 250); return () => clearTimeout(t) }, [query])
  const params = new URLSearchParams({ limit: "100" })
  if (outcome) params.set("outcome", outcome)
  if (language) params.set("language", language)
  if (intent) params.set("intent", intent)
  if (debounced) params.set("q", debounced)
  const { data, error, loading, reload } = useApi<{ total: number; items: CallRow[] }>(`/api/calls?${params}`, { pollMs: 5000, refreshKey })
  const filtered = Boolean(outcome || language || intent || debounced)
  return <>
    <PageHeading eyebrow="YOUR CONVERSATIONS" title="Call history" description="Every conversation, all in one place." />
    <section className="panel">
      <div className="filters" role="search">
        <input aria-label="Search calls" placeholder="Search caller or summary" value={query} onChange={e => setQuery(e.target.value)} maxLength={80} />
        <select aria-label="Outcome" value={outcome} onChange={e => setOutcome(e.target.value)}><option value="">All outcomes</option><option value="booked">Booked</option><option value="answered">Answered</option><option value="handoff">Handoff</option><option value="dropped">Dropped</option></select>
        <select aria-label="Language" value={language} onChange={e => setLanguage(e.target.value)}><option value="">All languages</option><option value="en">English</option><option value="hi">Hindi</option></select>
        <select aria-label="Intent" value={intent} onChange={e => setIntent(e.target.value)}><option value="">All intents</option>{INTENTS.map(i => <option key={i} value={i}>{INTENT_LABEL[i]}</option>)}</select>
      </div>
      {loading && !data ? <Loading label="Loading calls" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : !data?.items.length ? (
        filtered ? <Empty title="No calls match these filters" detail="Try clearing a filter." /> : <Empty title="No calls yet" detail="Use “Try a call” on the overview to place one. It will appear here." />
      ) : <div className="data-table" role="table" aria-label="Calls">
        <div className="data-head data-calls" role="row"><span>CALLER</span><span>WHEN</span><span>INTENT</span><span>LANGUAGE</span><span>OUTCOME</span><span /></div>
        {data.items.map(c => <button key={c.id} className="data-row data-calls" role="row" onClick={() => onSelect(c.id)}>
          <span><strong>{c.caller}</strong><small>{c.summary ?? "—"}</small></span><span>{formatWhen(c.started_at)}<small>{formatDuration(c.duration_s)}</small></span>
          <span>{INTENT_LABEL[c.intent ?? "unknown"] ?? c.intent}</span><span>{LANG_LABEL[c.language] ?? c.language}</span><span><OutcomeBadge outcome={c.outcome} /></span><ChevronRight size={15} aria-hidden="true" /></button>)}
        <div className="data-foot">{data.total} call{data.total === 1 ? "" : "s"}</div>
      </div>}
    </section>
  </>
}

function Transcript({ id, refreshKey, onBack }: { id: number; refreshKey: number; onBack: () => void }) {
  const { data, error, loading, reload } = useApi<CallDetail>(`/api/calls/${id}`, { refreshKey })
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const remove = async () => {
    if (!window.confirm("Delete this call, its transcript and any corrections? Appointments it created are kept. This cannot be undone.")) return
    setBusy(true)
    try { await del(`/api/calls/${id}`); onBack() } catch (e) { setNotice(e instanceof Error ? e.message : "Could not delete"); setBusy(false) }
  }
  return <>
    <button className="text-link back-link" onClick={onBack}><ArrowLeft size={15} /> Back to call history</button>
    {loading && !data ? <Loading label="Loading transcript" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : data && <>
      <PageHeading eyebrow={`CALL #${data.id}`} title={data.caller} description={`${formatWhen(data.started_at)} · ${formatDuration(data.duration_s)} · ${LANG_LABEL[data.language] ?? data.language}`}>
        <button className="outline-button danger" onClick={remove} disabled={busy}><Trash2 size={14} /> Delete call</button></PageHeading>
      {notice && <div className="call-error" role="alert"><span>{notice}</span></div>}
      <section className="panel call-meta">
        <div><span>Outcome</span><OutcomeBadge outcome={data.outcome} /></div>
        <div><span>Intent</span><strong>{INTENT_LABEL[data.intent ?? "unknown"] ?? data.intent ?? "—"}</strong></div>
        <div><span>Consent line played</span><strong>{data.consent_recorded ? "Yes" : "No"}</strong></div>
        <div className="call-meta-wide"><span>Summary</span><strong>{data.summary ?? "—"}</strong></div>
        {data.handoff && <div className="call-meta-wide"><span>Handoff · {REASON_LABEL[data.handoff.reason] ?? data.handoff.reason}</span><pre>{data.handoff.summary}</pre></div>}
        {data.appointments.length > 0 && <div className="call-meta-wide"><span>Appointments from this call</span><strong>{data.appointments.map(a => `${a.service}, ${formatWhen(a.starts_at, { clinicLocal: true })} (${a.status})`).join(" · ")}</strong></div>}
      </section>
      <section className="panel transcript" aria-label="Transcript">
        <div className="panel-heading"><div><h2>Transcript</h2><p>Mark a caller line if the receptionist misread it. Corrections teach the next model version.</p></div></div>
        <ol>{data.turns.map(t => <TurnView key={t.id} turn={t} onChanged={reload} />)}</ol>
      </section>
      <p className="retention-note">Transcripts are kept until you delete the call. Callers hear a recording notice at the start of every call.</p>
    </>}
  </>
}

function TurnView({ turn, onChanged }: { turn: Turn; onChanged: () => void }) {
  const [picking, setPicking] = useState(false)
  const [intent, setIntent] = useState(turn.predicted_intent ?? "other")
  const [err, setErr] = useState<string | null>(null)
  const act = async (body: object) => {
    setErr(null)
    try { await post("/api/corrections", { call_turn_id: turn.id, ...body }); setPicking(false); onChanged() } catch (e) { setErr(e instanceof Error ? e.message : "Could not save") }
  }
  const undo = async (cid: number) => { try { await del(`/api/corrections/${cid}`); onChanged() } catch (e) { setErr(e instanceof Error ? e.message : "Could not remove") } }
  if (turn.role === "agent") return <li className="turn turn-agent"><div className="turn-bubble">{turn.text}</div>
    <small>Receptionist{turn.agent_ms != null ? ` · agent ${turn.agent_ms} ms` : ""}{turn.tts_ms != null ? ` · voice ${turn.tts_ms} ms` : ""}</small></li>
  return <li className="turn turn-caller"><div className="turn-bubble">{turn.text}</div>
    <div className="turn-meta">
      <small>Caller{turn.stt_ms != null ? ` · speech ${turn.stt_ms} ms` : ""}</small>
      {turn.predicted_intent && <Badge>{INTENT_LABEL[turn.predicted_intent] ?? turn.predicted_intent}{turn.confidence != null ? ` · ${Math.round(turn.confidence * 100)}%` : ""}</Badge>}
      {turn.predicted_handoff && <Badge tone="warn">Handed off</Badge>}
      {turn.corrections.map(c => <Badge key={c.id} tone="good">{c.kind === "intent" ? `Should be: ${INTENT_LABEL[c.corrected_intent ?? ""] ?? c.corrected_intent}` : c.should_handoff ? "Should have handed off" : "Should not have handed off"}
        <button className="badge-x" aria-label="Remove correction" onClick={() => undo(c.id)}><X size={11} /></button></Badge>)}
    </div>
    <div className="turn-actions">
      {!picking ? <><button onClick={() => setPicking(true)}><Flag size={12} /> Wrong intent</button>
        <button onClick={() => act({ kind: "handoff", should_handoff: !turn.predicted_handoff })}>{turn.predicted_handoff ? "Should not have handed off" : "Should have handed off"}</button></>
        : <span className="pick"><select aria-label="Correct intent" value={intent} onChange={e => setIntent(e.target.value)}>{INTENTS.map(i => <option key={i} value={i}>{INTENT_LABEL[i]}</option>)}</select>
          <button onClick={() => act({ kind: "intent", corrected_intent: intent })}><Check size={12} /> Save</button><button onClick={() => setPicking(false)}>Cancel</button></span>}
      {err && <span className="inline-error" role="alert">{err}</span>}
    </div></li>
}
