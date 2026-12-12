"use client"

import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { ThemeToggle } from "@/components/theme-provider"
import { Activity, ArrowDownLeft, ArrowRight, AudioLines, BookOpen, CalendarDays, ChevronDown, CircleHelp, Clock3, Headphones, LayoutDashboard, LogOut, MessageSquareText, Mic, PanelLeftClose, PanelLeftOpen, Phone, PhoneCall, Settings2, ShieldCheck, Sparkles, UsersRound, X } from "lucide-react"

const navigation = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Call history", icon: PhoneCall },
  { label: "Appointments", icon: CalendarDays },
  { label: "Handoffs", icon: UsersRound },
  { label: "Knowledge base", icon: BookOpen },
  { label: "Insights", icon: Activity },
]

const sectionContent: Record<string, { eyebrow: string; title: string; description: string; empty: string; detail: string }> = {
  "Call history": { eyebrow: "YOUR CONVERSATIONS", title: "Call history", description: "Every conversation, all in one place.", empty: "No call history available", detail: "Call summaries and transcripts will appear here when a voice service and data storage are connected." },
  Appointments: { eyebrow: "YOUR SCHEDULE", title: "Appointments", description: "A little more room to focus on your patients.", empty: "No appointments available", detail: "Your receptionist’s bookings will appear here when appointment storage is connected." },
  Handoffs: { eyebrow: "NEEDS YOUR ATTENTION", title: "Handoffs", description: "The conversations that need a human touch.", empty: "No handoffs available", detail: "Calls that need your attention will appear here when handoff notifications are connected." },
  "Knowledge base": { eyebrow: "WHAT YOUR RECEPTIONIST KNOWS", title: "Knowledge base", description: "The details behind a helpful first impression.", empty: "No knowledge base connected", detail: "Connect a source of clinic information to answer questions about services, hours, and policies." },
  Insights: { eyebrow: "A CLOSER LOOK", title: "Insights", description: "Understand the conversations happening around your clinic.", empty: "No insights available yet", detail: "Real call outcomes and model evaluation results will appear here once they are available." },
  Settings: { eyebrow: "YOUR WORKSPACE", title: "Settings", description: "Make your receptionist feel right at home.", empty: "Setup is not connected", detail: "Voice, storage, notifications, and clinic settings have not been configured." },
}

function Brand() {
  return <Link href="/" className="brand" aria-label="Hellodesk home"><div className="brand-mark"><AudioLines size={22} strokeWidth={2.3} /></div><div><div className="brand-name">hello<span>desk</span><span className="brand-period">.</span></div><div className="brand-caption">YOUR AI FRONT DESK</div></div></Link>
}

function Sidebar({ active, onChange, collapsed }: { active: string; onChange: (section: string) => void; collapsed: boolean }) {
  return <aside id="workspace-sidebar" className={collapsed ? "sidebar sidebar-collapsed" : "sidebar"}>
    <Brand />
    <div className="workspace"><div className="workspace-icon">S</div><div className="workspace-copy"><strong>Smile Dental</strong><span>Clinic workspace</span></div><ChevronDown size={15} /></div>
    <div className="nav-label">WORKSPACE</div>
    <nav aria-label="Workspace navigation" className="nav-list">{navigation.map(({ label, icon: Icon }) => <button key={label} onClick={() => onChange(label)} className={active === label ? "nav-item active" : "nav-item"} aria-label={label} title={label} aria-current={active === label ? "page" : undefined}><Icon size={18} /><span>{label}</span></button>)}</nav>
    <div className="sidebar-bottom"><button className={active === "Settings" ? "nav-item active" : "nav-item"} onClick={() => onChange("Settings")} aria-label="Settings" title="Settings"><Settings2 size={18} /><span>Settings</span></button><div className="help-card"><div className="help-icon"><CircleHelp size={17} /></div><strong>A little help?</strong><p>Everything your front desk needs, in one place.</p><button onClick={() => onChange("Settings")}>View setup <ArrowRight size={14} /></button></div><div className="profile"><div className="avatar">SD</div><div><strong>Smile Dental</strong><span>Clinic workspace</span></div></div></div>
  </aside>
}

function Metric({ icon: Icon, label, note }: { icon: typeof Phone; label: string; note: string }) {
  return <article className="metric"><div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon size={17} /></span></div><div className="metric-number">—</div><div className="metric-note">{note}</div></article>
}

function RecentCalls({ onChange }: { onChange: (section: string) => void }) {
  return <section className="panel calls-panel"><div className="panel-heading"><div><h2>Recent calls</h2><p>The latest conversations with your receptionist</p></div><button className="text-link" onClick={() => onChange("Call history")}>View all <ArrowRight size={15} /></button></div><div className="table-head"><span>CALLER</span><span>DATE & TIME</span><span>INTENT</span><span>OUTCOME</span><span /></div><div className="empty-calls"><div className="empty-icon"><Phone size={21} /></div><strong>No calls to show yet</strong><p>When calls come in, you’ll find their details here.</p><span>Call data is not connected</span></div></section>
}

function Overview({ onChange, onTry }: { onChange: (section: string) => void; onTry: () => void }) {
  return <><div className="page-heading"><div><div className="eyebrow">YOUR FRONT DESK, AT A GLANCE</div><h1>Good to see you</h1><p>Here’s what’s happening at your clinic.</p></div><button className="outline-button" onClick={onTry}><Phone size={16} /> Try a call</button></div>
    <section className="welcome-banner"><div className="welcome-content"><div className="banner-kicker"><Sparkles size={14} /> MEET YOUR AI RECEPTIONIST</div><h2>A warmer welcome,<br />even when you’re busy.</h2><p>Your front desk companion is designed to answer questions, manage appointments, and be there when you can’t.</p><button onClick={onTry}>Meet your receptionist <ArrowRight size={16} /></button></div><div className="banner-art" aria-hidden="true"><div className="art-ring ring-one" /><div className="art-ring ring-two" /><div className="art-circle"><div className="art-wave"><i /><i /><i /><i /><i /><i /><i /></div></div><div className="art-chip"><span className="chip-icon"><Phone size={15} /></span><span><b>A helping hand</b><small>For every hello</small></span></div></div></section>
    <div className="section-heading"><div><h2>Your overview</h2><p>A snapshot of your front desk activity</p></div><span className="date-pill"><CalendarDays size={15} /> All time <ChevronDown size={14} /></span></div>
    <div className="metrics-grid"><Metric icon={PhoneCall} label="Total calls" note="Calls handled by your receptionist" /><Metric icon={CalendarDays} label="Appointments" note="Bookings made from calls" /><Metric icon={UsersRound} label="Human handoffs" note="Calls needing your attention" /><Metric icon={Clock3} label="Time saved" note="Estimated time back for your team" /></div>
    <div className="lower-grid"><RecentCalls onChange={onChange} /><section className="panel assistant-panel"><div className="panel-heading"><div><h2>Your receptionist</h2><p>A quick look at your setup</p></div><span className="status-pill"><span /> Not connected</span></div><div className="assistant-identity"><div className="assistant-icon"><AudioLines size={23} /></div><div><strong>Hello, I’m your AI receptionist.</strong><p>Here to make every call count.</p></div></div><div className="setup-list"><div><span><Mic size={16} /> Voice & language</span><strong>Not connected</strong></div><div><span><CalendarDays size={16} /> Appointment booking</span><strong>Not connected</strong></div><div><span><MessageSquareText size={16} /> Human handoff</span><strong>Not connected</strong></div></div><button className="setup-button" onClick={() => onChange("Settings")}>View setup details <ArrowRight size={15} /></button></section></div>
    <div className="footnote"><ShieldCheck size={15} /> Built with thoughtful conversations in mind <span>•</span> Your clinic, your care.</div></>
}

function DetailSection({ section, onChange }: { section: string; onChange: (section: string) => void }) {
  const content = sectionContent[section]
  return <><div className="page-heading detail-heading"><div><div className="eyebrow">{content.eyebrow}</div><h1>{content.title}</h1><p>{content.description}</p></div></div><section className="panel detail-panel"><div className="empty-icon"><Headphones size={22} /></div><h2>{content.empty}</h2><p>{content.detail}</p><button className="outline-button" onClick={() => onChange("Overview")}><ArrowDownLeft size={16} /> Back to overview</button></section></>
}

function CallPanel({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialog?.showModal()
    return () => {
      dialog?.close()
      previousFocus?.focus()
    }
  }, [])

  return <dialog ref={dialogRef} className="call-backdrop" aria-labelledby="call-title" aria-describedby="call-description" onCancel={event => { event.preventDefault(); onClose() }} onClick={event => { if (event.target === event.currentTarget) onClose() }}><section className="call-panel"><div className="call-top"><span>HELLODESK RECEPTIONIST</span><button aria-label="Close call panel" onClick={onClose}><X size={19} /></button></div><div className="call-avatar"><AudioLines size={32} /></div><h2 id="call-title">Let’s talk, soon.</h2><p id="call-description">The browser calling experience needs a voice service before it can connect. No microphone audio is being recorded.</p><div className="call-notice"><span /> Voice service not connected</div><button className="call-close" onClick={onClose}>Got it</button><div className="call-languages">Designed for English & Hindi conversations</div></section></dialog>
}

export default function ReceptionDashboard() {
  const [active, setActive] = useState("Overview")
  const [showCall, setShowCall] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const changeSection = (section: string) => { setActive(section); window.scrollTo({ top: 0, behavior: "smooth" }) }
  return <div className="app-shell"><Sidebar active={active} onChange={changeSection} collapsed={sidebarCollapsed} /><div className="main-shell"><header className="topbar"><div className="topbar-start"><button className="sidebar-toggle" type="button" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!sidebarCollapsed} aria-controls="workspace-sidebar" onClick={() => setSidebarCollapsed(value => !value)}>{sidebarCollapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}</button><div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{active}</strong></div></div><div className="topbar-right"><ThemeToggle /><span className="connection"><i /> Demo workspace</span><Link href="/" className="sign-out-link"><LogOut size={16} aria-hidden="true" /> Leave demo</Link><button className="top-avatar" onClick={() => changeSection("Settings")} aria-label="Open workspace settings">SD</button></div></header><main className="content">{active === "Overview" ? <Overview onChange={changeSection} onTry={() => setShowCall(true)} /> : <DetailSection section={active} onChange={changeSection} />}</main></div>{showCall && <CallPanel onClose={() => setShowCall(false)} />}</div>
}
