"use client"

import { useEffect, useState } from "react"
import { Save } from "lucide-react"
import { put, useApi, type Knowledge as KnowledgeData } from "@/lib/api"
import { ErrorBox, Loading, PageHeading } from "./shared"

export function Knowledge({ refreshKey }: { refreshKey: number }) {
  const { data, error, loading, reload } = useApi<KnowledgeData>("/api/knowledge", { refreshKey })
  const [text, setText] = useState("")
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (data) setText(data.doc.content) }, [data?.doc.updated_at]) // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = data != null && text !== data.doc.content
  const save = async () => {
    setSaving(true); setMsg(null)
    try { const r = await put<{ chunks: number }>("/api/knowledge", { content: text }); setMsg({ ok: true, text: `Saved. Re-indexed into ${r.chunks} searchable sections.` }); reload() }
    catch (e) { setMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save" }) } finally { setSaving(false) }
  }
  return <>
    <PageHeading eyebrow="WHAT YOUR RECEPTIONIST KNOWS" title="Knowledge base" description="The details behind a helpful first impression." />
    {loading && !data ? <Loading label="Loading knowledge base" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : data && <>
      <section className="panel form-panel">
        <div className="panel-heading"><div><h2>Clinic information</h2><p>The receptionist answers questions from this text. Use “## Heading” sections. {data.chunks} sections indexed.</p></div>
          <button className="outline-button solid" onClick={save} disabled={!dirty || saving}><Save size={14} /> {saving ? "Saving…" : "Save & re-index"}</button></div>
        <textarea className="kb-text" aria-label="Clinic information" value={text} onChange={e => { setText(e.target.value); setMsg(null) }} maxLength={20000} spellCheck />
        {msg && <p className={msg.ok ? "form-ok" : "form-bad"} role="status">{msg.text}</p>}
      </section>
      <section className="panel form-panel">
        <div className="panel-heading"><div><h2>Services</h2><p>Prices are quoted to callers. Durations set how much of the calendar a booking takes.</p></div></div>
        <div className="service-list">{data.services.map(s => <ServiceRow key={s.id} service={s} onSaved={reload} />)}</div>
      </section>
    </>}
  </>
}

function ServiceRow({ service, onSaved }: { service: KnowledgeData["services"][number]; onSaved: () => void }) {
  const [price, setPrice] = useState(String(service.price_inr)), [minutes, setMinutes] = useState(String(service.duration_min))
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const dirty = price !== String(service.price_inr) || minutes !== String(service.duration_min)
  const save = async () => {
    try { await put(`/api/services/${service.id}`, { price_inr: Number(price), duration_min: Number(minutes) }); setMsg({ ok: true, text: "Saved" }); onSaved() }
    catch (e) { setMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save" }) }
  }
  return <div className="service-row"><strong>{service.name}</strong>
    <label>Price (₹)<input type="number" min={0} max={1000000} value={price} onChange={e => { setPrice(e.target.value); setMsg(null) }} /></label>
    <label>Minutes<input type="number" min={30} max={240} step={30} value={minutes} onChange={e => { setMinutes(e.target.value); setMsg(null) }} /></label>
    <button className="outline-button" onClick={save} disabled={!dirty}>Save</button>{msg && <span className={msg.ok ? "form-ok" : "form-bad"} role="status">{msg.text}</span>}</div>
}
