"""Scripted regression conversations (mock LLM, deterministic). Clock: Monday 2026-12-14 09:00 (see conftest).

Seed schedule (working days after Mon 14th):
  Tue 15: 10:00 Check-up Anita Rao 9000000001 | 11:30 Cleaning Rohit Das ...02 | 15:00-16:00 Filling Meera Nair ...03
  Wed 16: 10:30-11:30 Whitening Imran Sheikh ...04 | 14:00 Check-up Sunita Patel ...05
  Thu 17: 12:00 Cleaning Vikram Singh ...06 | 16:30 Check-up Priya Mishra ...07
  Fri 18: 10:00-11:00 Filling Arjun Behera ...08 | Sat 19: 11:00 Cleaning Kavita Joshi ...09
Each scenario: turns = what the caller says; says[i] = substrings (all must appear, case-insensitive) in the reply
to turn i (index 0 = reply to the first caller turn); the rest check final DB state.
"""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Scenario:
    name: str
    turns: list[str]
    outcome: str
    intent: str | None = None
    says: dict[int, list[str]] = field(default_factory=dict)
    handoff: str | None = None  # expected handoff reason
    booked: list[tuple[str, datetime, str]] = field(default_factory=list)  # (customer, start, service) newly booked
    cancelled: list[str] = field(default_factory=list)  # seed customers whose appointment is now cancelled
    moved: dict[str, datetime] = field(default_factory=dict)  # seed customer -> new start
    hindi: bool = False  # every agent reply after the consent line contains Devanagari
    done: bool = True  # the agent ended the call itself


def dt(day: int, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 12, day, h, m)


SCENARIOS = [
    Scenario("en_book_happy_path",
             ["Hi", "I want to book a check-up", "tomorrow", "11 am", "Neha Sharma", "9876543210", "yes", "no thanks"],
             "booked", "book",
             says={0: ["would you like to book"], 1: ["which day"], 2: ["what time"], 3: ["name"], 4: ["mobile"],
                   5: ["Tuesday, 15 December", "11:00 AM", "Check-up"], 6: ["Done"], 7: ["Goodbye"]},
             booked=[("Neha Sharma", dt(15, "11:00"), "Check-up")]),
    Scenario("en_book_one_shot",
             ["book a cleaning tomorrow at 2 pm", "Karan Mehta", "98765 43211", "yes"],
             "booked", "book", says={0: ["name"], 2: ["2:00 PM", "Cleaning"]},
             booked=[("Karan Mehta", dt(15, "14:00"), "Cleaning")], done=False),
    Scenario("hi_book_devanagari",
             ["मुझे कल शाम 4 बजे फिलिंग के लिए अपॉइंटमेंट चाहिए", "रीता", "९८७६५४३२१२", "हाँ", "नहीं धन्यवाद"],
             "booked", "book", says={2: ["मंगलवार, 15 दिसंबर", "शाम 4:00 बजे"], 3: ["हो गया"]},
             booked=[("रीता", dt(15, "16:00"), "Filling")], hindi=True),
    Scenario("hinglish_book",
             ["mujhe kal subah 11 baje cleaning ka appointment chahiye", "Amit", "9876543213", "haan", "nahi dhanyavad"],
             "booked", "book", booked=[("Amit", dt(15, "11:00"), "Cleaning")], hindi=True),
    Scenario("en_book_conflict_offers_next_slot",
             ["book a check-up tomorrow at 10 am", "Pooja Rao", "9876543214", "yes"],
             "booked", "book", says={2: ["taken", "10:30 AM"]},
             booked=[("Pooja Rao", dt(15, "10:30"), "Check-up")], done=False),
    Scenario("en_book_overlap_with_long_service",
             ["I want to book a filling on wednesday at 10 am", "Dev Patel", "9876543215", "yes"],
             "booked", "book", says={2: ["taken", "11:30 AM"]},
             booked=[("Dev Patel", dt(16, "11:30"), "Filling")], done=False),
    Scenario("en_book_outside_hours_then_decline",
             ["book a check-up tomorrow at 8 pm", "Sita Roy", "9876543216", "no", "tomorrow at 12:30 pm", "yes"],
             "booked", "book", says={2: ["open 10 AM to 6 PM"], 3: ["other day"], 4: ["12:30 PM"]},
             booked=[("Sita Roy", dt(15, "12:30"), "Check-up")], done=False),
    Scenario("en_book_closed_sunday",
             ["book a cleaning on sunday at 11 am", "Om Das", "9876543217", "yes"],
             "booked", "book", says={2: ["closed", "Monday, 21 December"]},
             booked=[("Om Das", dt(21, "10:00"), "Cleaning")], done=False),
    Scenario("en_book_time_already_passed",
             ["book a check-up today at 8 am", "Lata Jain", "9876543218", "yes"],
             "booked", "book", says={2: ["already passed", "10:00 AM"]},
             booked=[("Lata Jain", dt(14, "10:00"), "Check-up")], done=False),
    Scenario("en_book_bad_phone_is_reasked",
             ["book a whitening on friday at 2 pm", "Ravi Kumar", "12345", "9876543219", "yes"],
             "booked", "book", says={2: ["doesn't look right"], 3: ["Friday, 18 December", "2:00 PM"]},
             booked=[("Ravi Kumar", dt(18, "14:00"), "Whitening")], done=False),
    Scenario("en_reschedule",
             ["I want to reschedule my appointment", "Anita Rao", "9000000001", "friday at 3 pm", "yes", "that's all"],
             "booked", "reschedule", says={2: ["Check-up", "What new day"], 3: ["Friday, 18 December", "3:00 PM"], 4: ["now"]},
             moved={"Anita Rao": dt(18, "15:00")}),
    Scenario("hinglish_reschedule",
             ["meri appointment badalni hai", "Rohit Das", "9000000002", "kal dopahar 2 baje", "haan"],
             "booked", "reschedule", moved={"Rohit Das": dt(15, "14:00")}, hindi=True, done=False),
    Scenario("en_cancel",
             ["I need to cancel my appointment", "Rohit Das", "9000000002", "yes", "no"],
             "answered", "cancel", says={2: ["Cleaning", "cancel"], 3: ["cancelled"]}, cancelled=["Rohit Das"]),
    Scenario("hi_cancel_devanagari",
             ["मुझे अपना अपॉइंटमेंट रद्द करना है", "सुनीता पटेल", "9000000005", "हाँ"],
             "answered", "cancel", cancelled=["Sunita Patel"], hindi=True, done=False),
    Scenario("en_cancel_not_found_twice_hands_off",
             ["cancel my appointment", "John Smith", "9111111111", "John Smith", "9111111111"],
             "handoff", "cancel", handoff="appointment_not_found", says={2: ["couldn't find"]}),
    Scenario("faq_hours_en", ["what are your opening hours", "thanks bye"], "answered", "faq",
             says={0: ["10 AM to 6 PM"], 1: ["Goodbye"]}),
    Scenario("faq_price_hi", ["व्हाइटनिंग की कीमत कितनी है", "धन्यवाद"], "answered", "faq",
             says={0: ["4000"]}, hindi=True),
    Scenario("faq_parking_en", ["is there parking available", "ok bye"], "answered", "faq", says={0: ["parking"]}),
    Scenario("faq_cancellation_policy_en", ["what is your cancellation policy", "bye"], "answered", "faq",
             says={0: ["4 hours"]}),
    Scenario("handoff_asks_for_human", ["I want to talk to a person"], "handoff", "handoff",
             handoff="caller_requested_human", says={0: ["pass you to our team"]}),
    Scenario("handoff_medical_advice", ["what medicine should I take for my toothache"], "handoff", "handoff",
             handoff="out_of_scope_medical"),
    Scenario("handoff_billing_hi", ["मुझे रिफंड चाहिए"], "handoff", "handoff", handoff="out_of_scope_billing", hindi=True),
    Scenario("handoff_frustration_mid_booking", ["book a check-up", "this is useless"], "handoff", "book",
             handoff="frustration_detected", says={1: ["sorry"]}),
    Scenario("handoff_low_confidence", ["blah blah blah"], "handoff", "other", handoff="low_confidence"),
    Scenario("handoff_slot_collection_fails_twice", ["book a check-up", "umm", "I don't know"], "handoff", "book",
             handoff="slot_collection_failed", says={1: ["which day"]}),
    Scenario("faq_mid_booking_returns_to_flow", ["book a check-up", "what are your opening hours", "tomorrow"],
             "answered", "book", says={1: ["10 AM to 6 PM", "continue"], 2: ["what time"]}, done=False),
]
