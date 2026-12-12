"use client"

import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { ThemeToggle } from "@/components/theme-provider"
import { CallPanel } from "@/components/call-panel"
import { useApi, type CallRow, type Overview as OverviewData, type SettingsData } from "@/lib/api"
import { CallHistory } from "@/components/dashboard/call-history"
import { Appointments, Handoffs } from "@/components/dashboard/lists"
import { Knowledge } from "@/components/dashboard/knowledge"
import { Insights } from "@/components/dashboard/insights"
import { Settings } from "@/components/dashboard/settings"
import { ErrorBox, INTENT_LABEL, OutcomeBadge, formatWhen } from "@/components/dashboard/shared"
import { Activity, ArrowDownLeft, ArrowRight, AudioLines, BookOpen, CalendarDays, ChevronDown, CircleHelp, Clock3, Headphones, LayoutDashboard, LogOut, MessageSquareText, Mic, PanelLeftClose, PanelLeftOpen, Phone, PhoneCall, Settings2, ShieldCheck, Sparkles, UsersRound, X } from "lucide-react"

const navigation = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Call history", icon: PhoneCall },
  { label: "Appointments", icon: CalendarDays },
  { label: "Handoffs", icon: UsersRound },
  { label: "Knowledge base", icon: BookOpen },
  { label: "Insights", icon: Activity },
]

function Brand() {
  return <Link href="/" className="brand" aria-label="Hellodesk home"><div className="brand-mark"><AudioLines size={22} strokeWidth={2.3} /></div><div><div className="brand-name">hello<span>desk</span><span className="brand-period">.</span></div><div className="brand-caption">YOUR AI FRONT DESK</div></div></Link>
}

function Sidebar({ active, onChange, collapsed, clinic }: { active: string; onChange: (section: string) => void; collapsed: boolean; clinic: string }) {
  return <aside id="workspace-sidebar" className={collapsed ? "sidebar sidebar-collapsed" : "sidebar"}>
    <Brand />
    <div className="workspace"><div className="workspace-icon">{clinic[0]?.toUpperCase()}</div><div className="workspace-copy"><strong>{clinic}</strong><span>Clinic workspace</span></div><ChevronDown size={15} /></div>
    <div className="nav-label">WORKSPACE</div>
    <nav aria-label="Workspace navigation" className="nav-list">{navigation.map(({ label, icon: Icon }) => <button key={label} onClick={() => onChange(label)} className={active === label ? "nav-item active" : "nav-item"} aria-label={label} title={label} aria-current={active === label ? "page" : undefined}><Icon size={18} /><span>{label}</span></button>)}</nav>
    <div className="sidebar-bottom"><button className={active === "Settings" ? "nav-item active" : "nav-item"} onClick={() => onChange("Settings")} aria-label="Settings" title="Settings"><Settings2 size={18} /><span>Settings</span></button><div className="help-card"><div className="help-icon"><CircleHelp size={17} /></div><strong>A little help?</strong><p>Everything your front desk needs, in one place.</p><button onClick={() => onChange("Settings")}>View setup <ArrowRight size={14} /></button></div><div className="profile"><div className="avatar">{clinic.split(" ").map(w => w[0]).join("").slice(0, 2).toUpperCase()}</div><div><strong>{clinic}</strong><span>Clinic workspace</span></div></div></div>
  </aside>
}

function Metric({ icon: Icon, label, note, value, hint }: { icon: typeof Phone; label: string; note: string; value: string; hint?: string }) {
  return <article className="metric" title={hint}><div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon size={17} /></span></div><div className="metric-number">{value}</div><div className="metric-note">{note}</div></article>
}

function RecentCalls({ rows, onChange, onOpenCall }: { rows: CallRow[]; onChange: (section: string) => void; onOpenCall: (id: number) => void }) {
  return <section className="panel calls-panel"><div className="panel-heading"><div><h2>Recent calls</h2><p>The latest conversations with your receptionist</p></div><button className="text-link" onClick={() => onChange("Call history")}>View all <ArrowRight size={15} /></button></div><div className="table-head"><span>CALLER</span><span>DATE & TIME</span><span>INTENT</span><span>OUTCOME</span><span /></div>
    {rows.length === 0 ? <div className="empty-calls"><div className="empty-icon"><Phone size={21} /></div><strong>No calls to show yet</strong><p>When calls come in, you’ll find their details here.</p></div>
      : rows.map(c => <button key={c.id} className="data-row recent-row" onClick={() => onOpenCall(c.id)}><span><strong>{c.caller}</strong></span><span>{formatWhen(c.started_at)}</span><span>{INTENT_LABEL[c.intent ?? "unknown"] ?? c.intent}</span><span><OutcomeBadge outcome={c.outcome} /></span><ArrowRight size={14} aria-hidden="true" /></button>)}</section>
}

const SETUP_ICON: Record<string, typeof Mic> = { voice: Mic, booking: CalendarDays, handoff: MessageSquareText }
const SETUP_WORD = { live: "Connected", mock: "Mock mode", off: "Not connected" }

function Overview({ onChange, onTry, onOpenCall, refreshKey }: { onChange: (section: string) => void; onTry: () => void; onOpenCall: (id: number) => void; refreshKey: number }) {
  const { data, error, reload } = useApi<OverviewData>("/api/overview", { pollMs: 5000, refreshKey })
  const hours = data ? Math.floor(data.time_saved_minutes / 60) : 0
  const saved = data ? (hours ? `${hours}h ${data.time_saved_minutes % 60}m` : `${data.time_saved_minutes}m`) : "—"
  const allLive = data?.setup.every(x => x.state === "live")
  return <><div className="page-heading"><div><div className="eyebrow">YOUR FRONT DESK, AT A GLANCE</div><h1>Good to see you</h1><p>Here’s what’s happening at your clinic.</p></div><button className="outline-button" onClick={onTry}><Phone size={16} /> Try a call</button></div>
    <section className="welcome-banner"><div className="welcome-content"><div className="banner-kicker"><Sparkles size={14} /> MEET YOUR AI RECEPTIONIST</div><h2>A warmer welcome,<br />even when you’re busy.</h2><p>Your front desk companion answers questions, manages appointments, and hands the tricky calls to you.</p><button onClick={onTry}>Meet your receptionist <ArrowRight size={16} /></button></div><div className="banner-art" aria-hidden="true"><div className="art-ring ring-one" /><div className="art-ring ring-two" /><div className="art-circle"><div className="art-wave"><i /><i /><i /><i /><i /><i /><i /></div></div><div className="art-chip"><span className="chip-icon"><Phone size={15} /></span><span><b>A helping hand</b><small>For every hello</small></span></div></div></section>
    <div className="section-heading"><div><h2>Your overview</h2><p>A snapshot of your front desk activity</p></div><span className="date-pill"><CalendarDays size={15} /> All time</span></div>
    {error && !data && <ErrorBox message={error} onRetry={reload} />}
    <div className="metrics-grid"><Metric icon={PhoneCall} label="Total calls" note="Calls handled by your receptionist" value={data ? String(data.total_calls) : "—"} /><Metric icon={CalendarDays} label="Appointments" note="Bookings made from calls" value={data ? String(data.appointments_booked) : "—"} /><Metric icon={UsersRound} label="Human handoffs" note={data?.open_handoffs ? `${data.open_handoffs} waiting for you` : "Calls needing your attention"} value={data ? String(data.handoffs) : "—"} /><Metric icon={Clock3} label="Time saved" note="Estimated time back for your team" value={saved} hint={data?.time_saved_formula} /></div>
    {data && <p className="formula-note">Time saved: {data.time_saved_formula}</p>}
    <div className="lower-grid"><RecentCalls rows={data?.recent_calls ?? []} onChange={onChange} onOpenCall={onOpenCall} /><section className="panel assistant-panel"><div className="panel-heading"><div><h2>Your receptionist</h2><p>A quick look at your setup</p></div>{data && <span className={`status-pill ${allLive ? "live" : ""}`}><span /> {allLive ? "All connected" : "Mock mode active"}</span>}</div><div className="assistant-identity"><div className="assistant-icon"><AudioLines size={23} /></div><div><strong>Hello, I’m your AI receptionist.</strong><p>Here to make every call count.</p></div></div><div className="setup-list">{(data?.setup ?? []).map(x => { const Icon = SETUP_ICON[x.key] ?? Mic; return <div key={x.key} title={x.detail}><span><Icon size={16} /> {x.label}</span><strong className={`mode mode-${x.state}`}>{SETUP_WORD[x.state]}</strong></div> })}</div><button className="setup-button" onClick={() => onChange("Settings")}>View setup details <ArrowRight size={15} /></button></section></div>
    <div className="footnote"><ShieldCheck size={15} /> Built with thoughtful conversations in mind <span>•</span> Your clinic, your care.</div></>
}

export default function ReceptionDashboard() {
  const [active, setActive] = useState("Overview")
  const [showCall, setShowCall] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [selectedCall, setSelectedCall] = useState<number | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const { data: settings } = useApi<SettingsData>("/api/settings", { refreshKey })
  const clinic = settings?.business.name ?? "Smile Dental"
  const changeSection = (section: string) => { setActive(section); if (section !== "Call history") setSelectedCall(null); window.scrollTo({ top: 0, behavior: "smooth" }) }
  const openCall = (id: number) => { setSelectedCall(id); setActive("Call history"); window.scrollTo({ top: 0, behavior: "smooth" }) }
  const refresh = () => setRefreshKey(k => k + 1)
  const view = active === "Overview" ? <Overview onChange={changeSection} onTry={() => setShowCall(true)} onOpenCall={openCall} refreshKey={refreshKey} />
    : active === "Call history" ? <CallHistory refreshKey={refreshKey} selectedId={selectedCall} onSelect={setSelectedCall} />
    : active === "Appointments" ? <Appointments refreshKey={refreshKey} onOpenCall={openCall} />
    : active === "Handoffs" ? <Handoffs refreshKey={refreshKey} onOpenCall={openCall} onChanged={refresh} />
    : active === "Knowledge base" ? <Knowledge refreshKey={refreshKey} />
    : active === "Insights" ? <Insights refreshKey={refreshKey} />
    : <Settings refreshKey={refreshKey} onSaved={refresh} />
  return <div className="app-shell"><Sidebar active={active} onChange={changeSection} collapsed={sidebarCollapsed} clinic={clinic} /><div className="main-shell"><header className="topbar"><div className="topbar-start"><button className="sidebar-toggle" type="button" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!sidebarCollapsed} aria-controls="workspace-sidebar" onClick={() => setSidebarCollapsed(value => !value)}>{sidebarCollapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}</button><div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{active}</strong></div></div><div className="topbar-right"><ThemeToggle /><span className="connection"><i /> Demo workspace</span><Link href="/" className="sign-out-link"><LogOut size={16} aria-hidden="true" /> Leave demo</Link><button className="top-avatar" onClick={() => changeSection("Settings")} aria-label="Open workspace settings">{clinic.split(" ").map(w => w[0]).join("").slice(0, 2).toUpperCase()}</button></div></header><main className="content">{view}</main></div>{showCall && <CallPanel onClose={() => { setShowCall(false); refresh() }} />}</div>
}
