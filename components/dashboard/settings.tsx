"use client"

import { useEffect, useState } from "react"
import { Save } from "lucide-react"
import { put, useApi, type SettingsData } from "@/lib/api"
import { ErrorBox, Loading, PageHeading } from "./shared"

const MODE_LABEL = { live: "Connected", mock: "Mock mode", off: "Not connected" }

export function Settings({ refreshKey, onSaved }: { refreshKey: number; onSaved: () => void }) {
  const { data, error, loading, reload, setData } = useApi<SettingsData>("/api/settings", { refreshKey })
  const [form, setForm] = useState({ name: "", open_time: "10:00", close_time: "18:00", handoff_threshold: 0.6, classifier: "generic" })
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [saving, setSaving] = useState(false)
  useEffect(() => { if (data) { const b = data.business; setForm({ name: b.name, open_time: b.open_time, close_time: b.close_time, handoff_threshold: b.handoff_threshold, classifier: b.classifier }) } }, [data?.business.name]) // eslint-disable-line react-hooks/exhaustive-deps
  const adapted = data?.integrations.find(i => i.key === "adapted_model")
  const save = async () => {
    setSaving(true); setMsg(null)
    try { setData(await put<SettingsData>("/api/settings", form)); setMsg({ ok: true, text: "Saved. New calls use these settings." }); onSaved() }
    catch (e) { setMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save" }) } finally { setSaving(false) }
  }
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => { setForm(f => ({ ...f, [k]: v })); setMsg(null) }
  return <>
    <PageHeading eyebrow="YOUR WORKSPACE" title="Settings" description="Make your receptionist feel right at home." />
    {loading && !data ? <Loading label="Loading settings" /> : error && !data ? <ErrorBox message={error} onRetry={reload} /> : data && <>
      <section className="panel"><div className="panel-heading"><div><h2>Connections</h2><p>What is live and what is running in mock mode.</p></div></div>
        <div className="setup-list roomy">{data.integrations.map(i => <div key={i.key}><span>{i.label}<small>{i.detail}</small></span><strong className={`mode mode-${i.mode}`}>{MODE_LABEL[i.mode]}</strong></div>)}</div></section>
      <section className="panel form-panel"><div className="panel-heading"><div><h2>Clinic and receptionist</h2><p>Hours apply to the 30-minute booking grid, Monday to Saturday.</p></div>
        <button className="outline-button solid" onClick={save} disabled={saving}><Save size={14} /> {saving ? "Saving…" : "Save"}</button></div>
        <div className="form-grid">
          <label>Clinic name<input value={form.name} maxLength={120} onChange={e => set("name", e.target.value)} /></label>
          <label>Opens<input type="time" step={1800} value={form.open_time} onChange={e => set("open_time", e.target.value)} /></label>
          <label>Closes<input type="time" step={1800} value={form.close_time} onChange={e => set("close_time", e.target.value)} /></label>
          <label>Hand off below confidence <b>{Math.round(form.handoff_threshold * 100)}%</b><input type="range" min={0} max={1} step={0.05} value={form.handoff_threshold} onChange={e => set("handoff_threshold", Number(e.target.value))} /></label>
          <label>Classifier<select value={form.classifier} onChange={e => set("classifier", e.target.value)}><option value="generic">Generic (general language model)</option><option value="adapted">Adapted (trained on call transcripts)</option></select>
            {form.classifier === "adapted" && adapted?.mode !== "live" && <small className="form-bad">No trained model is available yet, so calls fall back to generic.</small>}</label>
        </div>
        {msg && <p className={msg.ok ? "form-ok" : "form-bad"} role="status">{msg.text}</p>}</section>
    </>}
  </>
}
