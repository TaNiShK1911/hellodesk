"""LangGraph dialog graph. One invocation handles one caller utterance and ends at a reply.

Nodes: greet, classify_intent, collect_details, check_availability, propose_slot, confirm, book_slot,
reschedule, cancel, faq_lookup, handoff, goodbye (plus `clarify` for unclear / greeting-only input).
Each node returns a state update including `next`, the node to run after it (or END).

Flow state lives in the CallState dict that the runner keeps between invocations:
  stage:   idle | collecting | awaiting_confirm
  pending: book | reschedule | cancel   (what a "yes" will execute)
"""
import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Awaitable, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.agent import phrases, tools
from backend.agent.classifier import Classifier
from backend.agent.llm import LLM
from backend.notify.handoff import HandoffInfo, build_summary, notify_owner
from backend.rag.retrieve import retrieve

log = logging.getLogger("hellodesk.agent")
FLOWS = ("book", "reschedule", "cancel")
ORDER = {"book": ["service", "date", "time", "name", "phone"], "reschedule": ["name", "phone", "date", "time"],
         "cancel": ["name", "phone"]}


class CallState(TypedDict, total=False):
    call_id: int
    language: str
    messages: list[dict]
    intent: str | None
    confidence: float
    slots: dict
    proposed_slot: dict | None
    confirmed: bool
    handoff_reason: str | None
    turn_count: int
    stage: str
    pending: str | None
    awaiting: str | None
    fail_count: int
    lookup_fails: int
    outcome: str | None
    reply: str
    last_kind: str
    done: bool
    summary: str | None
    last_text: str
    und: object
    target: dict | None
    label_intent: str | None
    label_conf: float | None
    handoff_flag: bool
    entry: str
    next: str
    facts: dict


@dataclass
class Ctx:
    business_id: int
    llm: LLM
    classifier: Classifier
    clock: Callable[[], datetime]
    threshold: float
    on_filler: Callable[[str], Awaitable[None]] | None = None


class ToolFailure(Exception):
    """A tool raised an unexpected error twice."""


async def run_tool(fn, *args):
    for attempt in (1, 2):
        try:
            return await asyncio.to_thread(fn, *args)
        except tools.ToolError:
            raise
        except Exception as exc:
            log.warning("tool error", extra={"tool": fn.__name__, "attempt": attempt, "error": type(exc).__name__})
            if attempt == 2:
                raise ToolFailure(fn.__name__) from exc


def _t(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))


def build_graph(ctx: Ctx):
    def say(state: CallState, kind: str, **facts) -> str:
        return phrases.render(kind, state["language"], **facts)

    def readback(state: CallState, start: datetime) -> dict:
        return {"date": phrases.fmt_date(start.date(), state["language"]), "time": phrases.fmt_time(start.time(), state["language"])}

    async def filler(state: CallState) -> None:
        if ctx.llm.slow and ctx.on_filler:
            await ctx.on_filler("एक क्षण, कृपया।" if state["language"] == "hi" else "One moment please.")

    def go_handoff(reason: str, **extra) -> dict:
        return {"handoff_reason": reason, "next": "handoff", **extra}

    def reset_flow(state: CallState) -> dict:
        slots = {k: v for k, v in state.get("slots", {}).items() if k in ("name", "phone")}
        return {"stage": "idle", "pending": None, "intent": None, "slots": slots, "proposed_slot": None, "target": None,
                "awaiting": None, "fail_count": 0, "lookup_fails": 0}

    # ---------- nodes ----------
    async def greet(state: CallState) -> dict:
        return {"reply": say(state, "greet"), "last_kind": "greet", "next": END}

    async def classify_intent(state: CallState) -> dict:
        text = state["last_text"]
        stage = state.get("stage", "idle")
        was_in_flow = stage in ("collecting", "awaiting_confirm")  # before this utterance can start a flow
        und = await ctx.classifier.classify(text, today=ctx.clock().date(), awaiting=state.get("awaiting"),
                                            language=state["language"])
        update: dict = {"und": und, "confidence": und.confidence, "turn_count": state.get("turn_count", 0) + 1}
        slots = {**state.get("slots", {}), **und.slots}
        intent = state.get("intent")
        confident_new = und.intent in (*FLOWS, "faq") and und.confidence >= ctx.threshold  # one rule: below the handoff threshold hand off, at or above it act
        if confident_new and und.intent in FLOWS and und.intent != intent:
            if intent in FLOWS:  # switching flow mid-call: drop the old proposal, keep what we learned
                update.update(proposed_slot=None, target=None, pending=None, fail_count=0)
            intent = und.intent
            stage = "collecting"
            update["awaiting"] = None
        update.update(slots=slots, intent=intent, stage=stage)
        in_flow = stage in ("collecting", "awaiting_confirm")
        update["label_intent"] = intent if was_in_flow and und.intent == "other" else und.intent
        update["label_conf"] = und.confidence

        reason = None
        if und.wants_human:
            reason = "caller_requested_human"
        elif und.out_of_scope:
            reason = f"out_of_scope_{und.out_of_scope}"
        elif und.model_handoff:
            reason = "model_predicted_handoff"
        elif und.frustrated:
            reason = "frustration_detected"
        elif not was_in_flow and und.confidence < ctx.threshold:
            reason = "low_confidence"
        elif state.get("fail_count", 0) >= 2:
            reason = "slot_collection_failed"
        update["handoff_flag"] = reason is not None
        if reason and (reason == "caller_requested_human" or reason.startswith("out_of_scope")):
            update["label_intent"] = "handoff"
        if reason:
            return {**update, **go_handoff(reason)}

        after_done = state.get("last_kind") in ("booked", "rescheduled", "cancelled", "answered_faq")
        if stage == "awaiting_confirm" and not (confident_new and und.intent in FLOWS and und.intent != state.get("intent")):
            nxt = "faq_lookup" if und.intent == "faq" and confident_new else "confirm"
        elif und.intent == "faq" and confident_new:
            nxt = "faq_lookup"
        elif (und.goodbye or (after_done and und.affirm is False)) and not in_flow and und.intent == "other":
            nxt = "goodbye"
        elif intent in FLOWS and stage in ("idle", "collecting"):
            nxt = "collect_details"
        else:
            nxt = "clarify"
        return {**update, "next": nxt}

    async def clarify(state: CallState) -> dict:
        und = state["und"]
        if und.greeting and state.get("turn_count", 0) <= 1:
            return {"reply": say(state, "hello"), "last_kind": "hello", "next": END}
        fails = state.get("fail_count", 0) + 1
        if fails >= 2:
            return go_handoff("unclear_request", fail_count=fails)
        return {"reply": say(state, "clarify"), "last_kind": "clarify", "fail_count": fails, "next": END}

    async def collect_details(state: CallState) -> dict:
        intent, slots, und = state["intent"], dict(state.get("slots", {})), state["und"]
        fails, awaiting = state.get("fail_count", 0), state.get("awaiting")
        invalid: str | None = None
        if "phone" in slots:
            try:
                slots["phone"] = tools.normalize_phone(slots["phone"])
            except tools.ToolError:
                del slots["phone"]
                invalid = "phone"
        if "name" in slots:
            try:
                slots["name"] = tools.validate_name(slots["name"])
            except tools.ToolError:
                del slots["name"]
                invalid = invalid or "name"
        update: dict = {"slots": slots, "stage": "collecting"}
        # The previous question was not answered: count it, and retry with a hint.
        if awaiting and awaiting not in slots:
            fails += 1
            if fails >= 2:
                return {**update, **go_handoff("slot_collection_failed", fail_count=fails)}
            return {**update, "fail_count": fails, "awaiting": awaiting, "reply": say(state, f"retry_{awaiting}"),
                    "last_kind": f"retry_{awaiting}", "next": END}
        if awaiting and awaiting in slots:
            fails = 0
        need = [f for f in ORDER[intent] if f not in slots]
        # Reschedule/cancel identify the booking first (name + phone), then ask for the new day/time.
        if intent in ("reschedule", "cancel") and not state.get("target") and not [f for f in ("name", "phone") if f not in slots]:
            try:
                found = await run_tool(tools.find_appointment, ctx.business_id, slots["name"], slots["phone"], ctx.clock())
            except ToolFailure:
                return {**update, **go_handoff("tool_error")}
            except tools.ToolError:
                found = None
            if not found:
                lookups = state.get("lookup_fails", 0) + 1
                for k in ("name", "phone"):
                    slots.pop(k, None)
                if lookups >= 2:
                    return {**update, **go_handoff("appointment_not_found", lookup_fails=lookups)}
                return {**update, "slots": slots, "fail_count": 0, "lookup_fails": lookups, "awaiting": "name",
                        "reply": say(state, "not_found"),
                        "last_kind": "not_found", "next": END}
            target = {"id": found.id, "service": found.service, "start": found.starts_at.isoformat()}
            rb = readback(state, found.starts_at)
            update.update(target=target, fail_count=0)
            if intent == "cancel":
                return {**update, "stage": "awaiting_confirm", "pending": "cancel", "awaiting": None,
                        "reply": say(state, "cancel_confirm", service=found.service, **rb), "last_kind": "cancel_confirm",
                        "next": END}
            if "date" not in slots or "time" not in slots:
                missing = "date" if "date" not in slots else "time"
                text = say(state, "resched_found", service=found.service, **rb) if missing == "date" else say(state, "ask_time")
                return {**update, "awaiting": missing, "reply": text, "last_kind": "resched_found", "next": END}
            need = []
        if need:
            return {**update, "fail_count": fails, "awaiting": need[0], "reply": say(state, f"ask_{need[0]}"),
                    "last_kind": f"ask_{need[0]}", "next": END}
        return {**update, "fail_count": 0, "awaiting": None, "next": "check_availability"}

    async def check_availability(state: CallState) -> dict:
        slots, intent = state["slots"], state["intent"]
        target = state.get("target")
        service = slots.get("service") or (target or {}).get("service")
        try:
            day, at = date.fromisoformat(slots["date"]), _t(slots["time"])
            av = await run_tool(tools.check_availability, ctx.business_id, service, day, at, ctx.clock(),
                                target["id"] if target else None)
        except ToolFailure:
            return go_handoff("tool_error")
        except (tools.ToolError, ValueError, KeyError):
            return {"awaiting": "date", "slots": {k: v for k, v in slots.items() if k not in ("date", "time")},
                    "reply": say(state, "retry_date"), "last_kind": "retry_date", "next": END}
        start = datetime.combine(day, at)
        if av.ok:
            return {"proposed_slot": {"service": service, "start": start.isoformat(), "alt": False, "reason": None},
                    "next": "propose_slot"}
        if av.alternative is None:
            return go_handoff("no_availability")
        return {"proposed_slot": {"service": service, "start": av.alternative.isoformat(), "alt": True, "reason": av.reason},
                "next": "propose_slot"}

    async def propose_slot(state: CallState) -> dict:
        p = state["proposed_slot"]
        start = datetime.fromisoformat(p["start"])
        resched = state["intent"] == "reschedule"
        kind = ("propose_resched_alt" if resched else "propose_alt") if p["alt"] else ("propose_resched" if resched else "propose")
        facts = {"service": p["service"], **readback(state, start)}
        if p["alt"]:
            facts["reason"] = p["reason"]
        return {"stage": "awaiting_confirm", "pending": "reschedule" if resched else "book", "awaiting": None,
                "confirmed": False, "reply": say(state, kind, **facts), "last_kind": kind, "next": END}

    async def confirm(state: CallState) -> dict:
        und, pending = state["und"], state.get("pending")
        p = state.get("proposed_slot")
        if pending in ("book", "reschedule") and p:
            start = datetime.fromisoformat(p["start"])
            new_date, new_time = und.slots.get("date"), und.slots.get("time")
            if (new_date and new_date != start.date().isoformat()) or (new_time and new_time != start.strftime("%H:%M")):
                slots = {**state["slots"]}
                slots["date"] = new_date or start.date().isoformat()
                slots["time"] = new_time or start.strftime("%H:%M")
                return {"slots": slots, "next": "check_availability"}
        if und.affirm is True:
            return {"confirmed": True, "fail_count": 0, "next": {"book": "book_slot", "reschedule": "reschedule",
                                                                 "cancel": "cancel"}[pending]}
        if und.affirm is False:
            if pending == "cancel":
                return {**reset_flow(state), "reply": say(state, "kept"), "last_kind": "kept", "next": END}
            slots = {k: v for k, v in state["slots"].items() if k not in ("date", "time")}
            return {"slots": slots, "proposed_slot": None, "stage": "collecting", "pending": None, "awaiting": "date",
                    "reply": say(state, "declined"), "last_kind": "declined", "next": END}
        fails = state.get("fail_count", 0) + 1
        if fails >= 2:
            return go_handoff("slot_collection_failed", fail_count=fails)
        return {"fail_count": fails, "reply": say(state, "confirm_retry"), "last_kind": "confirm_retry", "next": END}

    def finish(state: CallState, kind: str, outcome: str, summary: str, **facts) -> dict:
        return {**reset_flow(state), "reply": say(state, kind, **facts), "last_kind": kind,
                "outcome": "booked" if "booked" in (state.get("outcome"), outcome) else outcome, "summary": summary, "next": END}

    async def book_slot(state: CallState) -> dict:
        p, slots = state["proposed_slot"], state["slots"]
        start = datetime.fromisoformat(p["start"])
        try:
            res = await run_tool(tools.book_slot, ctx.business_id, p["service"], slots["name"], slots["phone"], start,
                                 state["call_id"], ctx.clock())
        except ToolFailure:
            return go_handoff("tool_error")
        except tools.ToolError as exc:  # bad name/phone slipped through: ask again
            bad = "phone" if "phone" in str(exc) else "name"
            return {"slots": {k: v for k, v in slots.items() if k != bad}, "stage": "collecting", "awaiting": bad,
                    "reply": say(state, f"retry_{bad}"), "last_kind": f"retry_{bad}", "next": END}
        if res.ok:
            rb = readback(state, start)
            return finish(state, "booked", "booked", f"Booked {p['service']} for {start:%d %b %H:%M}.", service=p["service"], **rb)
        if res.next_slot is None:
            return go_handoff("no_availability")
        alt = {"service": p["service"], "start": res.next_slot.isoformat(), "alt": True, "reason": "taken"}
        return {"proposed_slot": alt, "stage": "awaiting_confirm", "pending": "book", "last_kind": "booked_alt",
                "reply": say(state, "booked_alt", **readback(state, res.next_slot)), "next": END}

    async def reschedule(state: CallState) -> dict:
        p, target = state["proposed_slot"], state["target"]
        start = datetime.fromisoformat(p["start"])
        try:
            res = await run_tool(tools.reschedule, ctx.business_id, target["id"], start, ctx.clock())
        except (ToolFailure, tools.ToolError):
            return go_handoff("tool_error")
        if res.ok:
            return finish(state, "rescheduled", "booked", f"Rescheduled {target['service']} to {start:%d %b %H:%M}.",
                          service=target["service"], **readback(state, start))
        if res.next_slot is None:
            return go_handoff("no_availability")
        alt = {"service": target["service"], "start": res.next_slot.isoformat(), "alt": True, "reason": "taken"}
        return {"proposed_slot": alt, "stage": "awaiting_confirm", "pending": "reschedule", "last_kind": "booked_alt",
                "reply": say(state, "booked_alt", **readback(state, res.next_slot)), "next": END}

    async def cancel(state: CallState) -> dict:
        target = state["target"]
        try:
            await run_tool(tools.cancel, ctx.business_id, target["id"])
        except (ToolFailure, tools.ToolError):
            return go_handoff("tool_error")
        start = datetime.fromisoformat(target["start"])
        return finish(state, "cancelled", "answered", f"Cancelled {target['service']} on {start:%d %b %H:%M}.",
                      service=target["service"], date=phrases.fmt_date(start.date(), state["language"]))

    async def faq_lookup(state: CallState) -> dict:
        und, lang = state["und"], state["language"]
        topic = und.faq_topic
        fallback = None
        if topic == "hours":
            fallback = say(state, "faq_hours")
        elif topic == "services":
            fallback = say(state, "faq_services")
        elif topic == "price":
            fallback = await price_answer(state)
        elif topic in ("address", "parking", "policy"):
            fallback = phrases.render_faq(topic, lang)
        await filler(state)
        chunks = [c for _, c in retrieve(ctx.business_id, state["last_text"], topic=topic)]
        if fallback is None and lang == "en" and chunks:  # unknown topic: first sentences of the best chunk
            body = " ".join(chunks[0].split("\n", 1)[-1].replace("- ", "").split())
            fallback = " ".join(body.split()[:25])
        answer = await ctx.llm.answer_faq(state["last_text"], chunks, lang, fallback or "")
        if not answer:
            return go_handoff("faq_no_answer")
        update: dict = {"outcome": state.get("outcome") or "answered", "last_kind": "answered_faq",
                        "summary": state.get("summary") or "Answered a question about the clinic."}
        stage = state.get("stage", "idle")
        if stage in ("collecting", "awaiting_confirm"):  # answer, then nudge back to the flow
            resume = "क्या हम आगे बढ़ें?" if lang == "hi" else "Shall we continue?"
            return {**update, "reply": f"{answer} {resume}", "last_kind": "faq_resume", "next": END}
        return {**update, **reset_flow(state), "reply": answer, "next": END}

    async def price_answer(state: CallState) -> str:
        from sqlalchemy import select
        from backend.db.models import Service
        from backend.db.session import session_scope
        lang, service = state["language"], state.get("slots", {}).get("service")
        with session_scope() as s:
            rows = {r.name: r for r in s.scalars(select(Service).where(Service.business_id == ctx.business_id))}
        if service in rows:
            return phrases.render_faq("price_one", lang, service=service, price=rows[service].price_inr,
                                      minutes=rows[service].duration_min)
        return phrases.render_faq("price_all", lang, **{n: r.price_inr for n, r in rows.items()})

    async def handoff(state: CallState) -> dict:
        reason = state.get("handoff_reason") or "unspecified"
        kind = "handoff_sorry" if reason == "frustration_detected" else "faq_none" if reason == "faq_no_answer" else "handoff"
        slots = state.get("slots", {})
        summary = build_summary(HandoffInfo(reason, slots.get("name"), slots.get("phone"), state.get("intent"),
                                            slots.get("service")))
        try:  # always record it for the dashboard first, then alert the owner (which never raises)
            handoff_id = await run_tool(tools.handoff_to_human, state["call_id"], reason, summary)
            channel = await notify_owner(summary, handoff_id)
            await run_tool(tools.mark_notified, handoff_id, channel)
        except ToolFailure:
            log.error("could not record handoff", extra={"call_id": state["call_id"]})
        reply = say(state, kind) if kind != "faq_none" else say(state, "faq_none")
        return {"reply": reply, "last_kind": "handoff", "outcome": "handoff", "summary": summary, "done": True, "next": END}

    async def goodbye(state: CallState) -> dict:
        outcome = state.get("outcome") or "answered"
        return {"reply": say(state, "goodbye"), "last_kind": "goodbye", "outcome": outcome, "done": True,
                "summary": state.get("summary") or "Caller ended the call.", "next": END}

    nodes = {"greet": greet, "classify_intent": classify_intent, "clarify": clarify, "collect_details": collect_details,
             "check_availability": check_availability, "propose_slot": propose_slot, "confirm": confirm,
             "book_slot": book_slot, "reschedule": reschedule, "cancel": cancel, "faq_lookup": faq_lookup,
             "handoff": handoff, "goodbye": goodbye}
    graph = StateGraph(CallState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)
        if name not in ("classify_intent",):
            graph.add_conditional_edges(name, lambda s: s["next"], {**{n: n for n in nodes}, END: END})
    graph.add_conditional_edges(START, lambda s: "greet" if s.get("entry") == "greet" else "classify_intent",
                                {"greet": "greet", "classify_intent": "classify_intent"})
    graph.add_conditional_edges("classify_intent", lambda s: s["next"], {n: n for n in nodes if n != "greet"})
    return graph.compile()
