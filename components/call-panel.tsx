"use client"

import { useEffect, useRef, useState } from "react"
import { AudioLines, Mic, PhoneOff, SendHorizontal, X } from "lucide-react"
import { useCall } from "@/lib/use-call"

const languageChoices = [{ id: "auto", label: "Auto" }, { id: "en", label: "English" }, { id: "hi", label: "हिन्दी" }] as const
const stateLabel = { listening: "Listening", thinking: "Thinking", speaking: "Speaking" }
const languageName: Record<string, string> = { en: "English", hi: "Hindi" }

export function CallPanel({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const logRef = useRef<HTMLDivElement>(null)
  const call = useCall()
  const [choice, setChoice] = useState<"auto" | "en" | "hi">("auto")
  const [draft, setDraft] = useState("")
  const live = call.status === "live"

  useEffect(() => {
    const dialog = dialogRef.current
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialog?.showModal()
    return () => {
      dialog?.close()
      previousFocus?.focus()
    }
  }, [])

  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }) }, [call.lines.length])

  const close = () => { if (call.status === "live" || call.status === "connecting") call.end(); onClose() }
  const submit = (event: React.FormEvent) => { event.preventDefault(); call.sendText(draft); setDraft("") }
  const title = call.status === "idle" ? "Try a call" : call.status === "connecting" ? "Connecting…" : call.status === "ended" ? "Call ended" : stateLabel[call.agentState]
  const lat = call.latency

  return <dialog ref={dialogRef} className="call-backdrop" aria-labelledby="call-title" onCancel={event => { event.preventDefault(); close() }} onClick={event => { if (event.target === event.currentTarget) close() }}><section className="call-panel call-live"><div className="call-top"><span>HELLODESK RECEPTIONIST</span><button aria-label="Close call panel" onClick={close}><X size={19} /></button></div>
    <div className={`call-avatar state-${live ? call.agentState : "idle"}`}><AudioLines size={28} /></div>
    <h2 id="call-title" aria-live="polite">{title}</h2>
    {call.error && <div className="call-error" role="alert"><span>{call.error}</span><button aria-label="Dismiss message" onClick={call.dismissError}><X size={14} /></button></div>}
    {call.status === "idle" && <>
      <p className="call-sub">Talk to the Smile Dental receptionist in English or Hindi. This call may be recorded to improve service. Typing works too.</p>
      <div className="call-lang-row" role="group" aria-label="Call language">{languageChoices.map(({ id, label }) => <button key={id} aria-pressed={choice === id} onClick={() => setChoice(id)}>{label}</button>)}</div>
      <button className="call-close" onClick={() => call.start(choice)}>Start call</button></>}
    {call.status === "connecting" && <p className="call-sub">Reaching your receptionist…</p>}
    {(live || call.status === "ended") && <>
      <div className="call-log" ref={logRef} role="log" aria-live="polite" aria-label="Call transcript">{call.lines.length === 0 ? <span className="call-empty">The conversation will appear here.</span> : call.lines.map(line => <div key={line.id} className={`call-line ${line.role}`}><span className="sr-only">{line.role === "agent" ? "Receptionist: " : "You: "}</span>{line.text}</div>)}</div>
      {live && <form className="call-controls" onSubmit={submit}>
        <button type="button" className={call.recording ? "call-talk recording" : "call-talk"} disabled={call.mic === "unavailable"} aria-pressed={call.recording} onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); void call.startTalk() }} onPointerUp={call.stopTalk} onPointerCancel={call.stopTalk} onKeyDown={event => { if (event.key === " " && !event.repeat) { event.preventDefault(); void call.startTalk() } }} onKeyUp={event => { if (event.key === " ") call.stopTalk() }}><Mic size={15} /> {call.recording ? "Release to send" : "Hold to talk"}</button>
        <input className="call-text" value={draft} onChange={event => setDraft(event.target.value)} maxLength={500} placeholder="…or type a message" aria-label="Type a message" />
        <button className="call-send" type="submit" aria-label="Send message" disabled={!draft.trim()}><SendHorizontal size={16} /></button></form>}
      {live && <button className="call-end" onClick={call.end}><PhoneOff size={13} style={{ display: "inline", marginRight: 6 }} />End call</button>}
      {call.status === "ended" && <><p className="call-sub">{call.outcome ? `Outcome: ${call.outcome}` : "The call has finished."}</p><button className="call-close" onClick={() => call.start(choice)}>Call again</button></>}
      <div className="call-footer"><span>{languageName[call.language] ?? call.language}{call.voiceMode === "mock" ? " · Mock voice (typed demo)" : call.voiceMode ? " · Gnani voice" : ""}</span><span>{lat ? `STT ${lat.stt_ms ?? "–"} ms · Agent ${lat.agent_ms ?? "–"} ms · TTS ${lat.tts_ms ?? "–"} ms` : "No latency yet"}</span></div></>}
    {call.status === "idle" && <div className="call-languages">Designed for English &amp; Hindi conversations</div>}
  </section></dialog>
}
