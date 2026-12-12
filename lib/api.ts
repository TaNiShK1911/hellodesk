"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { BACKEND_URL } from "@/lib/use-call"

export type Outcome = "booked" | "answered" | "handoff" | "dropped"
export type Intent = "book" | "reschedule" | "cancel" | "faq" | "handoff" | "other"
export const INTENTS: Intent[] = ["book", "reschedule", "cancel", "faq", "handoff", "other"]

export type CallRow = {
  id: number; started_at: string; ended_at: string | null; duration_s: number | null; caller: string; language: string
  intent: string | null; outcome: Outcome | null; summary: string | null; handoff_reason: string | null
  consent_recorded: boolean; channel: string; turn_count: number | null
}
export type Correction = { id: number; kind: "intent" | "handoff"; corrected_intent: string | null; should_handoff: boolean | null }
export type Turn = {
  id: number; idx: number; role: "caller" | "agent"; text: string; language: string | null; predicted_intent: string | null
  confidence: number | null; predicted_handoff: boolean | null; stt_ms: number | null; agent_ms: number | null
  tts_ms: number | null; corrections: Correction[]
}
export type CallDetail = CallRow & {
  turns: Turn[]
  handoff: { id: number; reason: string; summary: string; status: string; notified_via: string | null } | null
  appointments: { id: number; service: string; starts_at: string; status: string }[]
}
export type Overview = {
  total_calls: number; appointments_booked: number; handoffs: number; open_handoffs: number; time_saved_minutes: number
  time_saved_formula: string; recent_calls: CallRow[]
  setup: { key: string; label: string; state: "live" | "mock" | "off"; detail: string }[]
}
export type Appointment = {
  id: number; customer_name: string; customer_phone: string; service: string; starts_at: string; ends_at: string
  status: string; source_call_id: number | null; is_seed: boolean
}
export type HandoffRow = {
  id: number; call_id: number; caller: string; language: string; reason: string; summary: string
  status: "open" | "resolved"; notified_via: string | null; created_at: string; resolved_at: string | null
}
export type Knowledge = {
  doc: { id: number; title: string; content: string; updated_at: string }; chunks: number
  services: { id: number; name: string; duration_min: number; price_inr: number }[]
}
export type ModelMetrics = {
  intent_accuracy: number; handoff_precision: number | null; handoff_recall: number | null
  avg_latency_ms: number | null; cost_per_1k_usd: number | null
}
export type Evaluation = {
  generated_at?: string; generation?: number; tag?: string; subsets?: Record<string, Record<string, ModelMetrics & { n?: number }>>; dataset?: { name?: string; synthetic?: boolean; test_size?: number; test_conversations?: number; note?: string }
  path?: string; models: Record<string, ModelMetrics>; note?: string
}
export type RetrainStatus = {
  state: "idle" | "running" | "finished" | "failed"; message: string; updated_at?: string; changed?: boolean; pending_corrections: number
  last: null | { promoted: boolean; corrections_used: number; fixed: number; broken: number; seconds: number
    test_intent_accuracy: { old: number | null; new: number }; examples: { text: string; correct: string; old: string; new: string; fixed: boolean; broken: boolean }[]; note: string }
}
export type Insights = {
  total_calls: number; calls_per_day: { date: string; count: number }[]; outcomes: Record<string, number>
  intents: Record<string, number>; languages: Record<string, number>; handoff_rate: number | null
  corrections_pending: number; evaluation: Evaluation | null
}
export type SettingsData = {
  business: { name: string; timezone: string; open_time: string; close_time: string; open_days: string; slot_minutes: number; handoff_threshold: number; classifier: string }
  integrations: { key: string; label: string; mode: "live" | "mock" | "off"; detail: string }[]
}

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message) }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(BACKEND_URL + path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers }, cache: "no-store" })
  } catch {
    throw new ApiError(`Cannot reach the backend at ${BACKEND_URL}. Is it running?`, 0)
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === "string") detail = body.detail
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) detail = body.detail[0].msg
    } catch { /* keep default */ }
    throw new ApiError(detail, res.status)
  }
  return res.status === 204 ? (undefined as T) : res.json()
}

export const post = <T,>(path: string, body?: unknown) => api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) })
export const put = <T,>(path: string, body: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) })
export const del = (path: string) => api<void>(path, { method: "DELETE" })

/** Fetches `path`, refetches when `refreshKey` changes, and polls so new calls appear without a reload. */
export function useApi<T>(path: string | null, opts: { pollMs?: number; refreshKey?: number } = {}) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const seq = useRef(0)
  const load = useCallback(async (silent: boolean) => {
    if (!path) return
    const mine = ++seq.current
    if (!silent) setLoading(true)
    try {
      const result = await api<T>(path)
      if (mine === seq.current) { setData(result); setError(null) }
    } catch (err) {
      if (mine === seq.current) setError(err instanceof Error ? err.message : "Something went wrong")
    } finally {
      if (mine === seq.current) setLoading(false)
    }
  }, [path])
  useEffect(() => { setData(null); void load(false) }, [load, opts.refreshKey])
  useEffect(() => {
    if (!opts.pollMs || !path) return
    const id = setInterval(() => { if (document.visibilityState === "visible") void load(true) }, opts.pollMs)
    return () => clearInterval(id)
  }, [load, opts.pollMs, path])
  return { data, error, loading, reload: () => load(true), setData }
}
