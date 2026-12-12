"""Reply templates (English / Hindi). Each stays under ~25 words, asks one question, and reads back
date, time and service before confirming. Also the fallback when a real LLM reply is missing or too long."""
from datetime import date, time

_WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
}
_MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "hi": ["जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
}


def fmt_date(d: date, lang: str) -> str:
    return f"{_WEEKDAYS[lang][d.weekday()]}, {d.day} {_MONTHS[lang][d.month - 1]}"


def fmt_time(t: time, lang: str) -> str:
    if lang == "hi":
        period = "सुबह" if t.hour < 12 else "दोपहर" if t.hour < 16 else "शाम"
        hour = t.hour if t.hour <= 12 else t.hour - 12
        return f"{period} {hour}:{t.minute:02d} बजे"
    hour = t.hour % 12 or 12
    return f"{hour}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


_REASON = {
    "en": {"taken": "That time is taken.", "closed_day": "We're closed that day.", "past": "That time has already passed.",
           "outside_hours": "We're open 10 AM to 6 PM.", "off_grid": "Appointments start on the hour or half hour.",
           "too_far": "That's too far ahead."},
    "hi": {"taken": "वह समय भरा हुआ है।", "closed_day": "उस दिन क्लिनिक बंद रहता है।", "past": "वह समय बीत चुका है।",
           "outside_hours": "हम सुबह 10 से शाम 6 बजे तक खुले हैं।", "off_grid": "अपॉइंटमेंट पूरे या आधे घंटे पर शुरू होते हैं।",
           "too_far": "यह तारीख बहुत आगे की है।"},
}
_SERVICE_HI = {"Check-up": "चेकअप", "Cleaning": "क्लीनिंग", "Filling": "फिलिंग", "Whitening": "व्हाइटनिंग"}

EN = {
    "greet": "Hello, this is Smile Dental. How can I help you today?",
    "hello": "Hello! Would you like to book, change or cancel an appointment, or ask a question?",
    "clarify": "Sorry, I didn't catch that. Do you want to book, change or cancel an appointment, or ask something?",
    "ask_service": "Sure. Which service would you like: check-up, cleaning, filling or whitening?",
    "ask_date": "Which day works for you?",
    "ask_time": "What time would you like?",
    "ask_name": "May I have your name, please?",
    "ask_phone": "And your 10-digit mobile number?",
    "retry_phone": "That number doesn't look right. Please say your 10-digit mobile number again.",
    "retry_name": "Sorry, I missed your name. Could you say it once more?",
    "retry_service": "Sorry, which service: check-up, cleaning, filling or whitening?",
    "retry_date": "Sorry, which day? For example, tomorrow or Friday.",
    "retry_time": "Sorry, what time? For example, 11 AM or 3:30 PM.",
    "propose": "I'll book a {service} on {date} at {time}. Is that correct?",
    "propose_alt": "{reason} The next free {service} slot is {date} at {time}. Shall I book that?",
    "propose_resched": "I'll move your {service} to {date} at {time}. Is that correct?",
    "propose_resched_alt": "{reason} The next free slot is {date} at {time}. Shall I move it there?",
    "booked": "Done! {service} on {date} at {time}. Anything else I can help with?",
    "booked_alt": "That slot was just taken. The next one is {date} at {time}. Shall I book it?",
    "rescheduled": "Done, your {service} is now {date} at {time}. Anything else?",
    "resched_found": "I found your {service} on {date} at {time}. What new day and time would you like?",
    "cancel_confirm": "I found your {service} on {date} at {time}. Shall I cancel it?",
    "cancelled": "Your {service} on {date} is cancelled. Anything else I can help with?",
    "not_found": "I couldn't find an appointment with those details. Please say your name again.",
    "declined": "No problem. What other day and time would suit you?",
    "kept": "Okay, I've kept your appointment as it is. Anything else?",
    "confirm_retry": "Sorry, is that a yes or a no?",
    "faq_hours": "We're open Monday to Saturday, 10 AM to 6 PM, and closed on Sundays.",
    "faq_services": "We offer check-up, cleaning, filling and whitening. Would you like to book one?",
    "faq_none": "I don't have that information, so I'll pass you to our team.",
    "handoff": "I'll pass you to our team. They'll call you back shortly.",
    "handoff_sorry": "I'm sorry about that. I'll pass you to our team, who will call you back shortly.",
    "goodbye": "Thank you for calling Smile Dental. Goodbye!",
    "anything_else": "Is there anything else I can help with?",
}
HI = {
    "greet": "नमस्ते, स्माइल डेंटल में आपका स्वागत है। मैं आपकी कैसे मदद कर सकती हूँ?",
    "hello": "नमस्ते! क्या आप अपॉइंटमेंट बुक, बदलना या रद्द करना चाहते हैं, या कुछ पूछना है?",
    "clarify": "माफ़ कीजिए, मैं समझ नहीं पाई। अपॉइंटमेंट बुक, बदलना, रद्द करना है, या कुछ पूछना है?",
    "ask_service": "ज़रूर। कौन सी सेवा चाहिए: चेकअप, क्लीनिंग, फिलिंग या व्हाइटनिंग?",
    "ask_date": "आप किस दिन आना चाहेंगे?",
    "ask_time": "किस समय आना चाहेंगे?",
    "ask_name": "कृपया अपना नाम बताइए।",
    "ask_phone": "और आपका 10 अंकों का मोबाइल नंबर?",
    "retry_phone": "यह नंबर सही नहीं लग रहा। कृपया अपना 10 अंकों का मोबाइल नंबर फिर से बताइए।",
    "retry_name": "माफ़ कीजिए, नाम समझ नहीं आया। कृपया दोबारा बताइए।",
    "retry_service": "माफ़ कीजिए, कौन सी सेवा: चेकअप, क्लीनिंग, फिलिंग या व्हाइटनिंग?",
    "retry_date": "माफ़ कीजिए, किस दिन? जैसे कल या शुक्रवार।",
    "retry_time": "माफ़ कीजिए, किस समय? जैसे सुबह 11 बजे या शाम 4 बजे।",
    "propose": "मैं {date} को {time} {service} बुक कर रही हूँ। क्या यह सही है?",
    "propose_alt": "{reason} अगला खाली {service} स्लॉट {date}, {time} है। क्या वह बुक कर दूँ?",
    "propose_resched": "मैं आपका {service} {date} को {time} पर कर रही हूँ। क्या यह सही है?",
    "propose_resched_alt": "{reason} अगला खाली स्लॉट {date}, {time} है। क्या वहाँ कर दूँ?",
    "booked": "हो गया! {date} को {time}, {service}। और कुछ मदद चाहिए?",
    "booked_alt": "वह स्लॉट अभी भर गया। अगला {date}, {time} है। क्या बुक कर दूँ?",
    "rescheduled": "हो गया, आपका {service} अब {date} को {time} है। और कुछ?",
    "resched_found": "आपका {service} {date} को {time} मिला। नया दिन और समय क्या चाहिए?",
    "cancel_confirm": "आपका {service} {date} को {time} मिला। क्या रद्द कर दूँ?",
    "cancelled": "आपका {date} का {service} रद्द हो गया। और कुछ मदद चाहिए?",
    "not_found": "इन जानकारियों से कोई अपॉइंटमेंट नहीं मिला। कृपया अपना नाम फिर बताइए।",
    "declined": "कोई बात नहीं। कौन सा दिन और समय ठीक रहेगा?",
    "kept": "ठीक है, आपका अपॉइंटमेंट वैसे ही रखा है। और कुछ?",
    "confirm_retry": "माफ़ कीजिए, हाँ या ना?",
    "faq_hours": "हम सोमवार से शनिवार, सुबह 10 से शाम 6 बजे तक खुले हैं। रविवार बंद रहता है।",
    "faq_services": "हम चेकअप, क्लीनिंग, फिलिंग और व्हाइटनिंग करते हैं। क्या बुक करना चाहेंगे?",
    "faq_none": "मेरे पास यह जानकारी नहीं है, इसलिए मैं आपको हमारी टीम से जोड़ती हूँ।",
    "handoff": "मैं आपको हमारी टीम से जोड़ती हूँ। वे जल्द ही आपको कॉल करेंगे।",
    "handoff_sorry": "इसके लिए माफ़ी चाहती हूँ। मैं हमारी टीम को बताती हूँ, वे जल्द कॉल करेंगे।",
    "goodbye": "स्माइल डेंटल में कॉल करने के लिए धन्यवाद। नमस्ते!",
    "anything_else": "क्या और कुछ मदद चाहिए?",
}
# Facts-dependent FAQ answers: (english, hindi) format strings.
FAQ_FACTS = {
    "price_all": ("Check-up {Check-up}, cleaning {Cleaning}, filling {Filling}, whitening {Whitening} rupees.",
                  "चेकअप {Check-up}, क्लीनिंग {Cleaning}, फिलिंग {Filling}, व्हाइटनिंग {Whitening} रुपये।"),
    "price_one": ("{service} is {price} rupees and takes {minutes} minutes.", "{service} {price} रुपये का है और {minutes} मिनट लगते हैं।"),
    "address": ("We're at 14 Station Road, Bhubaneswar, next to Sunrise Pharmacy.", "हम 14 स्टेशन रोड, भुवनेश्वर में, सनराइज़ फार्मेसी के बगल में हैं।"),
    "parking": ("Free two-wheeler parking in front. Car parking is at the public lot 100 metres away.",
                "सामने दोपहिया पार्किंग मुफ़्त है। कार पार्किंग 100 मीटर दूर सार्वजनिक लॉट में है।"),
    "policy": ("Please cancel at least 4 hours before. Late cancellations may cost 200 rupees.",
               "कृपया कम से कम 4 घंटे पहले रद्द करें। देर से रद्द करने पर 200 रुपये लग सकते हैं।"),
}


def render(kind: str, lang: str, **facts) -> str:
    lang = "hi" if lang == "hi" else "en"
    table = HI if lang == "hi" else EN
    if "service" in facts and lang == "hi":
        facts["service"] = _SERVICE_HI.get(facts["service"], facts["service"])
    if "reason" in facts:
        facts["reason"] = _REASON[lang].get(facts["reason"], "")
    return table[kind].format(**facts)


def render_faq(key: str, lang: str, **facts) -> str:
    en, hi = FAQ_FACTS[key]
    if "service" in facts and lang == "hi":
        facts["service"] = _SERVICE_HI.get(facts["service"], facts["service"])
    return (hi if lang == "hi" else en).format(**facts)
