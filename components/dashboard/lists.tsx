"use client"

import { useState } from "react"
import { Check } from "lucide-react"
import { post, useApi, type Appointment, type HandoffRow } from "@/lib/api"
import { Badge, Empty, ErrorBox, LANG_LABEL, Loading, PageHeading, REASON_LABEL, formatWhen } from "./shared"

export function Appointments({ refreshKey, onOpenCall }: { refreshKey: number; onOpenCall: (id: number) => void }) {
  const [when, setWhen] = useState<"upcoming" | "past" | "all">("upcoming")
  const { data, error, loading, reload } = useApi<{ items: Appointment[] }>(`/api/appointments?when=${when}`, { pollMs: 5000, refreshKey })
  return <>
    <PageHeading eyebrow="YOUR SCHEDULE" title="Appointments" description="A little more room to focus on your patients.">
      <div className="segmented" role="group" aria-label="Show">{(["upcoming", "past", "all"] as const).map(w => <button key={w} aria-pressed={when === w} onClick={() => setWhen(w)}>{w[0].toUpperCase() + w.slice(1)}</button>)}</div></PageHeading>
    <section className="panel">
      {loading && !data ? <Loading label="Loading appointments" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : !data?.items.length
        ? <Empty title={`No ${when === "all" ? "" : when + " "}appointments`} detail="Bookings the receptionist makes will appear here." />
        : <div className="data-table" role="table" aria-label="Appointments">
          <div className="data-head data-appts" role="row"><span>PATIENT</span><span>SERVICE</span><span>WHEN</span><span>STATUS</span><span>SOURCE</span></div>
          {data.items.map(a => <div key={a.id} className="data-row static data-appts" role="row">
            <span><strong>{a.customer_name}</strong><small>{a.customer_phone}</small></span><span>{a.service}</span>
            <span>{formatWhen(a.starts_at, { clinicLocal: true })}</span>
            <span><Badge tone={a.status === "booked" ? "good" : a.status === "cancelled" ? "bad" : "neutral"}>{a.status[0].toUpperCase() + a.status.slice(1)}</Badge></span>
            <span>{a.source_call_id ? <button className="text-link" onClick={() => onOpenCall(a.source_call_id!)}>Call #{a.source_call_id}</button> : a.is_seed ? <Badge>Demo data</Badge> : "—"}</span></div>)}
        </div>}
    </section>
  </>
}

export function Handoffs({ refreshKey, onOpenCall, onChanged }: { refreshKey: number; onOpenCall: (id: number) => void; onChanged: () => void }) {
  const { data, error, loading, reload } = useApi<{ items: HandoffRow[] }>("/api/handoffs", { pollMs: 5000, refreshKey })
  const [busy, setBusy] = useState<number | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const resolve = async (id: number) => {
    setBusy(id); setErr(null)
    try { await post(`/api/handoffs/${id}/resolve`); reload(); onChanged() } catch (e) { setErr(e instanceof Error ? e.message : "Could not resolve") } finally { setBusy(null) }
  }
  const open = data?.items.filter(h => h.status === "open").length ?? 0
  return <>
    <PageHeading eyebrow="NEEDS YOUR ATTENTION" title="Handoffs" description={data ? (open ? `${open} waiting for you.` : "Nothing waiting. Nice.") : "The conversations that need a human touch."} />
    {err && <div className="call-error" role="alert"><span>{err}</span></div>}
    {loading && !data ? <Loading label="Loading handoffs" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : !data?.items.length
      ? <section className="panel"><Empty title="No handoffs yet" detail="When the receptionist passes a call to you, it shows up here and in your alerts." /></section>
      : <div className="handoff-list">{data.items.map(h => <article key={h.id} className={`panel handoff-card ${h.status}`}>
        <div className="handoff-top"><div><strong>{h.caller}</strong><small>{formatWhen(h.created_at)} · {LANG_LABEL[h.language] ?? h.language}{h.notified_via ? ` · alert via ${h.notified_via}` : ""}</small></div>
          <Badge tone={h.status === "open" ? "warn" : "good"}>{h.status === "open" ? "Open" : "Resolved"}</Badge></div>
        <p className="handoff-reason">{REASON_LABEL[h.reason] ?? h.reason}</p>
        <pre className="handoff-summary">{h.summary}</pre>
        <div className="handoff-actions"><button className="outline-button" onClick={() => onOpenCall(h.call_id)}>View transcript</button>
          {h.status === "open" && <button className="outline-button solid" disabled={busy === h.id} onClick={() => resolve(h.id)}><Check size={14} /> Mark resolved</button>}</div>
      </article>)}</div>}
  </>
}
