"use client"

import type { ReactNode } from "react"
import { AlertTriangle, Headphones, RefreshCw } from "lucide-react"

export const INTENT_LABEL: Record<string, string> = { book: "Booking", reschedule: "Reschedule", cancel: "Cancellation", faq: "Question", handoff: "Wants a person", other: "Other", unknown: "Unknown" }
export const OUTCOME_LABEL: Record<string, string> = { booked: "Booked", answered: "Answered", handoff: "Handoff", dropped: "Dropped", unknown: "Unknown" }
export const LANG_LABEL: Record<string, string> = { en: "English", hi: "Hindi" }
export const REASON_LABEL: Record<string, string> = {
  caller_requested_human: "Asked for a person", out_of_scope_medical: "Medical advice request", out_of_scope_complaint: "Complaint",
  out_of_scope_billing: "Billing question", frustration_detected: "Caller frustrated", low_confidence: "Not understood",
  unclear_request: "Not understood", slot_collection_failed: "Couldn't get details", appointment_not_found: "Appointment not found",
  no_availability: "No free slot", faq_no_answer: "Question not covered", tool_error: "Booking system error", agent_error: "Assistant error",
}

export function formatWhen(iso: string | null | undefined, opts: { clinicLocal?: boolean } = {}) {
  if (!iso) return "—"
  // Appointments are clinic-local wall-clock times with no zone: show them as written.
  const date = opts.clinicLocal ? new Date(iso.replace("T", " ").replace(/-/g, "/")) : new Date(iso)
  if (Number.isNaN(date.getTime())) return "—"
  return date.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true, ...(opts.clinicLocal ? {} : { timeZone: "Asia/Kolkata" }) })
}

export function formatDuration(seconds: number | null) {
  if (seconds == null) return "—"
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

export function Badge({ tone = "neutral", children }: { tone?: "good" | "warn" | "bad" | "neutral"; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  const tone = outcome === "booked" ? "good" : outcome === "answered" ? "neutral" : outcome === "handoff" ? "warn" : outcome === "dropped" ? "bad" : "neutral"
  return <Badge tone={tone}>{OUTCOME_LABEL[outcome ?? "unknown"] ?? outcome}</Badge>
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="state-box" role="status" aria-live="polite"><span className="spinner" aria-hidden="true" /><span>{label}…</span></div>
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div className="state-box state-error" role="alert"><AlertTriangle size={20} aria-hidden="true" /><strong>Couldn’t load this</strong><p>{message}</p>{onRetry && <button className="outline-button" onClick={onRetry}><RefreshCw size={14} /> Try again</button>}</div>
}

export function Empty({ title, detail, children }: { title: string; detail: string; children?: ReactNode }) {
  return <div className="state-box"><div className="empty-icon"><Headphones size={21} aria-hidden="true" /></div><strong>{title}</strong><p>{detail}</p>{children}</div>
}

export function PageHeading({ eyebrow, title, description, children }: { eyebrow: string; title: string; description: string; children?: ReactNode }) {
  return <div className="page-heading detail-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{children}</div>
}

/** Renders text from callers as plain text only. React escapes it; never use dangerouslySetInnerHTML for transcripts. */
export function PlainText({ text }: { text: string }) {
  return <>{text}</>
}
