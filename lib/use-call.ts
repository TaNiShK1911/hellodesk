"use client"

import { useCallback, useEffect, useRef, useState } from "react"

export const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000"

export type CallStatus = "idle" | "connecting" | "live" | "ended"
export type AgentState = "listening" | "thinking" | "speaking"
export type Line = { id: number; role: "caller" | "agent"; text: string; language: string }
export type Latency = { stt_ms: number | null; agent_ms: number | null; tts_ms: number | null }
export type MicState = "unknown" | "ready" | "denied" | "unavailable"

function wsUrl() {
  return BACKEND_URL.replace(/^http/, "ws") + "/ws/call"
}

/** Downsample mono Float32 to 16 kHz and wrap as 16-bit PCM WAV. */
function encodeWav(samples: Float32Array, inputRate: number): ArrayBuffer {
  const targetRate = 16000
  const ratio = inputRate / targetRate
  const length = Math.floor(samples.length / ratio)
  const pcm = new Int16Array(length)
  for (let i = 0; i < length; i++) {
    const s = Math.max(-1, Math.min(1, samples[Math.floor(i * ratio)] ?? 0))
    pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff
  }
  const buffer = new ArrayBuffer(44 + pcm.length * 2)
  const view = new DataView(buffer)
  const write = (offset: number, text: string) => [...text].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)))
  write(0, "RIFF"); view.setUint32(4, 36 + pcm.length * 2, true); write(8, "WAVE"); write(12, "fmt ")
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true)
  view.setUint32(24, targetRate, true); view.setUint32(28, targetRate * 2, true); view.setUint16(32, 2, true)
  view.setUint16(34, 16, true); write(36, "data"); view.setUint32(40, pcm.length * 2, true)
  new Int16Array(buffer, 44).set(pcm)
  return buffer
}

export function useCall() {
  const [status, setStatus] = useState<CallStatus>("idle")
  const [agentState, setAgentState] = useState<AgentState>("listening")
  const [lines, setLines] = useState<Line[]>([])
  const [language, setLanguage] = useState("en")
  const [latency, setLatency] = useState<Latency | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mic, setMic] = useState<MicState>("unknown")
  const [recording, setRecording] = useState(false)
  const [voiceMode, setVoiceMode] = useState<"mock" | "gnani" | null>(null)
  const [outcome, setOutcome] = useState<string | null>(null)

  const ws = useRef<WebSocket | null>(null)
  const lineId = useRef(0)
  const audioEl = useRef<HTMLAudioElement | null>(null)
  const speaking = useRef(false)
  const voiceModeRef = useRef<string | null>(null)
  const mediaStream = useRef<MediaStream | null>(null)
  const audioCtx = useRef<AudioContext | null>(null)
  const processor = useRef<ScriptProcessorNode | null>(null)
  const chunks = useRef<Float32Array[]>([])

  const queue = useRef<string[]>([])  // object URLs of real TTS clips waiting to play

  const stopPlayback = useCallback(() => {
    speaking.current = false
    queue.current = []
    audioEl.current?.pause()
    audioEl.current = null
    if (typeof window !== "undefined") window.speechSynthesis?.cancel()
  }, [])

  const pump = useCallback(() => {
    if (audioEl.current || !queue.current.length) return
    const audio = new Audio(queue.current.shift())
    audioEl.current = audio
    const next = () => { audioEl.current = null; if (queue.current.length) pump(); else speaking.current = false }
    audio.onended = next
    audio.play().catch(() => { next(); setError("Your browser blocked audio playback. Click the page and try again.") })
  }, [])

  // Clips are queued so the consent line is never cut off by the greeting.
  const play = useCallback((event: { mime: string; data: string; mock: boolean }, text: string, lang: string) => {
    speaking.current = true
    if (event.mock) {
      // Mock mode has no real voice: speak the text with the browser's own synthesizer if there is one.
      if (window.speechSynthesis) {
        const utterance = new SpeechSynthesisUtterance(text)
        utterance.lang = lang === "hi" ? "hi-IN" : "en-IN"
        utterance.onend = () => { if (!window.speechSynthesis.speaking) speaking.current = false }
        window.speechSynthesis.speak(utterance)
      }
      return
    }
    const bytes = Uint8Array.from(atob(event.data), c => c.charCodeAt(0))
    queue.current.push(URL.createObjectURL(new Blob([bytes], { type: event.mime })))
    pump()
  }, [pump])

  const releaseMic = useCallback(() => {
    processor.current?.disconnect()
    processor.current = null
    mediaStream.current?.getTracks().forEach(t => t.stop())
    mediaStream.current = null
    void audioCtx.current?.close()
    audioCtx.current = null
  }, [])

  const handle = useCallback((raw: string) => {
    const event = JSON.parse(raw)
    switch (event.type) {
      case "ready":
        setStatus("live"); setLanguage(event.language); setVoiceMode(event.voice_mode); voiceModeRef.current = event.voice_mode
        break
      case "transcript":
        setLines(prev => [...prev, { id: lineId.current++, role: event.role, text: event.text, language: event.language }])
        if (event.role === "agent") { lastAgentText.current = event.text; lastAgentLang.current = event.language }
        setLanguage(event.language)
        break
      case "audio":
        play(event, lastAgentText.current, lastAgentLang.current)
        break
      case "state": setAgentState(event.state); break
      case "latency": setLatency({ stt_ms: event.stt_ms, agent_ms: event.agent_ms, tts_ms: event.tts_ms }); break
      case "error": setError(event.message); break
      case "ended": setOutcome(event.outcome); setStatus("ended"); releaseMic(); break
    }
  }, [play, releaseMic])
  const lastAgentText = useRef("")
  const lastAgentLang = useRef("en")

  const start = useCallback((lang: "auto" | "en" | "hi") => {
    setError(null); setLines([]); setLatency(null); setOutcome(null); setStatus("connecting")
    let socket: WebSocket
    try { socket = new WebSocket(wsUrl()) } catch { setStatus("idle"); setError("Could not open a connection to the receptionist."); return }
    ws.current = socket
    socket.onopen = () => socket.send(JSON.stringify({ type: "start", language: lang }))
    socket.onmessage = e => handle(String(e.data))
    socket.onerror = () => { setError(`Cannot reach the backend at ${BACKEND_URL}. Is it running?`); setStatus("idle") }
    socket.onclose = () => { setStatus(s => (s === "live" || s === "connecting" ? "ended" : s)); releaseMic() }
  }, [handle, releaseMic])

  const send = (payload: object) => ws.current?.readyState === WebSocket.OPEN && ws.current.send(JSON.stringify(payload))

  const sendText = useCallback((text: string) => {
    if (!text.trim()) return
    stopPlayback()
    send({ type: "text", text })
  }, [stopPlayback])

  const startTalk = useCallback(async () => {
    if (recording || status !== "live") return
    if (speaking.current) { stopPlayback(); send({ type: "interrupt" }) } // barge-in
    if (!navigator.mediaDevices?.getUserMedia) { setMic("unavailable"); setError("This browser cannot access a microphone."); return }
    try {
      const stream = mediaStream.current ?? await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      mediaStream.current = stream
      setMic("ready")
      const ctx = audioCtx.current ?? new AudioContext()
      audioCtx.current = ctx
      const source = ctx.createMediaStreamSource(stream)
      const node = ctx.createScriptProcessor(4096, 1, 1)
      chunks.current = []
      node.onaudioprocess = e => chunks.current.push(new Float32Array(e.inputBuffer.getChannelData(0)))
      source.connect(node); node.connect(ctx.destination)
      processor.current = node
      setRecording(true)
    } catch (err) {
      const denied = err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "SecurityError")
      setMic(denied ? "denied" : "unavailable")
      setError(denied ? "Microphone access was blocked. Allow it in your browser, or type instead." : "No microphone was found. You can type instead.")
    }
  }, [recording, status, stopPlayback])

  const stopTalk = useCallback(() => {
    if (!recording) return
    setRecording(false)
    processor.current?.disconnect(); processor.current = null
    const rate = audioCtx.current?.sampleRate ?? 48000
    const total = chunks.current.reduce((n, c) => n + c.length, 0)
    if (total < rate * 0.3) { setError("That was too short. Hold the button while you speak."); return }
    const samples = new Float32Array(total)
    let offset = 0
    for (const c of chunks.current) { samples.set(c, offset); offset += c.length }
    chunks.current = []
    const wav = encodeWav(samples, rate)
    if (ws.current?.readyState === WebSocket.OPEN) {
      ws.current.send(wav)
      send({ type: "audio_end", mime: "audio/wav" })
    }
  }, [recording])

  const end = useCallback(() => {
    stopPlayback()
    send({ type: "end" })
    ws.current?.close()
    releaseMic()
    setStatus("ended")
  }, [stopPlayback, releaseMic])

  useEffect(() => () => { stopPlayback(); ws.current?.close(); releaseMic() }, [stopPlayback, releaseMic])

  return { status, agentState, lines, language, latency, error, mic, recording, voiceMode, outcome, start, sendText, startTalk, stopTalk, end, dismissError: () => setError(null) }
}
