"""Generate SYNTHETIC labeled call transcripts (English, Hindi, Hinglish) for the intent / handoff classifier.

!! Everything this script produces is synthetic: generated from hand-written templates, never real calls. !!
Labels are correct by construction. Each caller turn gets:
  intent          book | reschedule | cancel | faq | handoff | other     (other = greeting, thanks, slot answers, yes/no)
  awaiting_answer true for slot answers (name, phone, day, time, yes...). The classifier is not used on these at
                  runtime, so headline metrics are computed on the other ("request") turns only.
  should_handoff  true if the receptionist should pass the call to a person (asks for one, medical advice,
                  complaint, billing dispute, frustration, or unintelligible speech)

Split (by conversation, seeded): 400 train / 50 val / 50 test.
The 50 test conversations are half drawn from the SAME phrasing pool as training and half from a separate
"unseen" pool of phrasings that appear nowhere in train/val, so the test set measures generalisation to new wording
rather than template memorisation. Evaluation reports both subsets.

    python ml/generate_synthetic.py            # writes ml/data/*.jsonl and ml/data/synthetic_conversations.json
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
SEED = 20261213
N_TRAIN, N_VAL, N_TEST_SEEN, N_TEST_UNSEEN = 400, 50, 25, 25

SVC = {"en": ["check-up", "cleaning", "filling", "whitening", "teeth cleaning", "root checkup"],
       "hi": ["चेकअप", "क्लीनिंग", "फिलिंग", "व्हाइटनिंग", "दाँत की सफाई"],
       "hg": ["checkup", "cleaning", "filling", "whitening", "daant ki safai"]}
DAY = {"en": ["tomorrow", "today", "on Friday", "next Monday", "on Saturday", "the day after tomorrow", "this Thursday"],
       "hi": ["कल", "आज", "शुक्रवार को", "सोमवार को", "शनिवार को", "परसों"],
       "hg": ["kal", "aaj", "Friday ko", "Monday ko", "Saturday ko", "parso"]}
TIME = {"en": ["11 am", "3:30 pm", "10 in the morning", "5 pm", "2 pm", "noon"],
        "hi": ["सुबह 11 बजे", "दोपहर 2 बजे", "शाम 5 बजे", "साढ़े तीन बजे", "सुबह 10 बजे"],
        "hg": ["subah 11 baje", "dopahar 2 baje", "shaam 5 baje", "sadhe teen baje", "subah 10 baje"]}
NAMES = ["Anita Rao", "Rohit Das", "Meera Nair", "Imran Sheikh", "Priya Singh", "Karan Mehta", "Sunita Patel",
         "Vikram Joshi", "Neha Sharma", "Arjun Behera", "Pooja Mishra", "Amit Kumar"]

# pool "core" is used for train/val/test-seen; pool "unseen" appears only in the unseen half of the test set.
T = {
    "book": {
        "en": {"core": ["I'd like to book a {svc} {day}", "Can I get an appointment for a {svc} {day} at {time}?", "I need to make an appointment",
                        "Do you have any slots {day}?", "Book me in for a {svc}, please", "I want to schedule a {svc}", "I need an appointment {day}"],
               "unseen": ["Is there any chance I could come in for a {svc} {day}?", "Looking to get my teeth looked at {day}, anything open?",
                          "Could you fit me in {day} around {time}?"]},
        "hi": {"core": ["मुझे {day} {svc} के लिए अपॉइंटमेंट चाहिए", "{day} {time} का अपॉइंटमेंट बुक कर दीजिए", "मुझे डॉक्टर से मिलना है {day}", "अपॉइंटमेंट लेना है"],
               "unseen": ["क्या {day} कोई स्लॉट खाली है?", "दाँत दिखाने आना है {day}", "{day} {time} के आसपास आ सकता हूँ क्या?"]},
        "hg": {"core": ["mujhe {day} {svc} ka appointment chahiye", "{day} {time} ke liye appointment book kar do", "appointment lena hai", "mujhe doctor se milna hai {day}"],
               "unseen": ["kya {day} koi slot khaali hai?", "{day} aana chahta hoon dant dikhane", "{day} {time} tak aa sakta hoon kya?"]}},
    "reschedule": {
        "en": {"core": ["I need to reschedule my appointment", "Can I move my appointment to {day}?", "I want to change my appointment time", "Please shift my {svc} to {day}"],
               "unseen": ["Something came up, can we push my visit to {day}?", "Could I come {day} instead of the day I booked?"]},
        "hi": {"core": ["मुझे अपना अपॉइंटमेंट बदलना है", "मेरा अपॉइंटमेंट {day} कर दीजिए", "अपॉइंटमेंट का समय बदलना है"],
               "unseen": ["क्या मेरा समय आगे बढ़ा सकते हैं?", "मैं {day} आ जाऊँ तो चलेगा?"]},
        "hg": {"core": ["meri appointment badalni hai", "appointment ka time change karna hai", "mera appointment {day} kar do"],
               "unseen": ["kisi aur din aa sakta hoon kya?", "{day} aa jaun toh chalega?"]}},
    "cancel": {
        "en": {"core": ["I want to cancel my appointment", "Please cancel my {svc} {day}", "I won't be able to come, cancel it", "Cancel my booking"],
               "unseen": ["I'm afraid I can't make it, please drop my booking", "I'd like to call off my visit"]},
        "hi": {"core": ["मुझे अपना अपॉइंटमेंट रद्द करना है", "{day} का अपॉइंटमेंट कैंसिल कर दीजिए", "मैं नहीं आ पाऊंगा, कैंसिल कर दो"],
               "unseen": ["मेरी बुकिंग हटा दीजिए", "मेरा आना नहीं हो पाएगा, इसे रहने दीजिए"]},
        "hg": {"core": ["appointment cancel karna hai", "main nahi aa paunga, cancel kar do", "{day} ka appointment cancel kar dijiye"],
               "unseen": ["meri booking hata do", "mera aana nahi ho paayega, ise rehne do"]}},
    "faq": {
        "en": {"core": ["What are your opening hours?", "Are you open on Sunday?", "When do you close?", "How much does a {svc} cost?", "What are your charges?",
                        "Where is the clinic?", "What's your address?", "Is there parking?", "Where can I park my car?", "What's your cancellation policy?",
                        "Is there a fee if I don't show up?", "What services do you offer?"],
               "unseen": ["What time can I drop by until in the evening?", "What would I be looking at paying for a {svc}?", "How do I get to you from the station?",
                          "Can I leave my scooter outside?", "Do you charge if I cancel late?", "What kinds of treatments are available?"]},
        "hi": {"core": ["आपका समय क्या है?", "क्लिनिक कब तक खुला रहता है?", "{svc} का कितना खर्च आएगा?", "फीस कितनी है?", "क्लिनिक कहाँ है?", "आपका पता क्या है?",
                        "पार्किंग है क्या?", "रद्द करने की क्या पॉलिसी है?", "आप कौन सी सेवाएँ देते हैं?"],
               "unseen": ["शाम को कितने बजे तक आ सकते हैं?", "{svc} में कितने पैसे लगेंगे?", "स्टेशन से आपके यहाँ कैसे पहुँचूँ?", "गाड़ी कहाँ खड़ी करूँ?"]},
        "hg": {"core": ["aapka time kya hai?", "clinic kab tak khula rehta hai?", "{svc} ka kitna kharcha aayega?", "fees kitni hai?", "clinic kahan hai?", "aapka address kya hai?",
                        "parking hai kya?", "cancel karne ki policy kya hai?", "aap kaun si services dete ho?"],
               "unseen": ["shaam ko kitne baje tak aa sakte hain?", "{svc} mein kitne paise lagenge?", "station se aap tak kaise pahunchun?", "gaadi kahan khadi karun?"]}},
    "handoff": {
        "en": {"core": ["I want to talk to a person", "Can I speak to the doctor?", "Connect me to someone", "Let me speak to a human",
                        "What medicine should I take for tooth pain?", "Is it safe to take ibuprofen after the extraction?", "My gums are bleeding, what should I do?",
                        "I want to make a complaint", "The last visit was terrible", "I was overcharged", "I want a refund", "My bill is wrong",
                        "This is useless", "You're not understanding me", "This is so frustrating"],
               "unseen": ["Is there a real human I can talk to?", "Which painkiller is best for a swollen jaw?", "I'm unhappy with how I was treated",
                          "There's a mistake on what you charged me", "I've repeated myself three times already"]},
        "hi": {"core": ["मुझे किसी इंसान से बात करनी है", "डॉक्टर से बात करा दीजिए", "दाँत दर्द के लिए कौन सी दवा लूँ?", "मसूड़ों से खून आ रहा है, क्या करूँ?",
                        "मुझे शिकायत करनी है", "मुझे रिफंड चाहिए", "मेरा बिल गलत है", "यह बकवास है", "आप मेरी बात नहीं समझ रहे"],
               "unseen": ["क्या कोई असली इंसान है जिससे बात हो सके?", "सूजन के लिए सबसे अच्छी गोली कौन सी है?", "आपने ज़्यादा पैसे ले लिए हैं", "मैं तीन बार बता चुका हूँ"]},
        "hg": {"core": ["kisi insaan se baat karni hai", "doctor se baat karwa do", "dard ke liye kaun si dawai lun?", "masoodon se khoon aa raha hai, kya karun?",
                        "mujhe shikayat karni hai", "mujhe refund chahiye", "mera bill galat hai", "yeh bakwas hai", "aap meri baat nahi samajh rahe"],
               "unseen": ["kya koi asli insaan hai jisse baat ho sake?", "sujan ke liye sabse achhi goli kaun si hai?", "aapne zyada paise le liye hain", "main teen baar bata chuka hoon"]}},
    "other": {
        "en": {"core": ["Hello", "Hi there", "Good morning", "Thank you", "Thanks, bye", "yes please", "no", "that's all", "okay", "{day}", "{time}", "{day} at {time}", "{svc}"],
               "unseen": ["Hey, is this Smile Dental?", "Cheers, that's everything", "sounds good", "not really", "{day} works"]},
        "hi": {"core": ["नमस्ते", "हेलो", "धन्यवाद", "हाँ", "नहीं", "ठीक है", "बस इतना ही", "{day}", "{time}", "{day} {time}", "{svc}"],
               "unseen": ["जी, क्या यह स्माइल डेंटल है?", "बहुत शुक्रिया, बस यही", "हाँ जी चलेगा", "{day} ठीक रहेगा"]},
        "hg": {"core": ["namaste", "hello ji", "dhanyavad", "haan", "nahi", "theek hai", "bas itna hi", "{day}", "{time}", "{day} {time}", "{svc}"],
               "unseen": ["ji, kya yeh Smile Dental hai?", "bahut shukriya, bas yahi", "haan ji chalega", "{day} theek rahega"]}},
}
HANDOFF_FLAG_PREFIXES = ()  # handoff intent turns are all should_handoff = True
FILLERS = {"en": ["umm", "uh", "so", "yeah so", "well"], "hi": ["अम्म", "तो", "हाँ तो", "वो"], "hg": ["umm", "haan toh", "toh", "woh"]}
GIBBERISH = ["bla kra mo", "ssh tak tak fff", "mmm uh kk", "ab cd ef gh", "xx qq zz", "kkr thh pp"]


def noisy(rng: random.Random, text: str, lang: str) -> str:
    """ASR-like damage: casing/punctuation loss, dropped or doubled letters, fillers, repeated words."""
    out = []
    for word in text.split():
        if word.isascii() and len(word) > 4 and rng.random() < 0.14:
            i = rng.randrange(1, len(word) - 1)
            word = word[:i] + word[i + 1:] if rng.random() < 0.5 else word[:i] + word[i] + word[i:]
        elif not word.isascii() and len(word) > 3 and rng.random() < 0.14:
            i = rng.randrange(1, len(word))
            word = word[:i] + word[i + 1:]
        out.append(word)
        if rng.random() < 0.05:
            out.append(word)
    text = " ".join(out)
    if rng.random() < 0.6:
        text = text.lower().replace("?", "").replace(",", "").replace(".", "")
    if rng.random() < 0.35:
        text = f"{rng.choice(FILLERS[lang])} {text}"
    return text


def fill(rng: random.Random, template: str, lang: str) -> str:
    return template.format(svc=rng.choice(SVC[lang]), day=rng.choice(DAY[lang]), time=rng.choice(TIME[lang]))


class Builder:
    def __init__(self, rng: random.Random, pool: str):
        self.rng, self.pool = rng, pool
        self.turns: list[dict] = []

    def say(self, intent: str, lang: str, template: str | None = None, text: str | None = None, handoff: bool | None = None,
            noise: float = 0.22) -> None:
        rng = self.rng
        if text is None:
            if template is None:
                template = rng.choice(T[intent][lang][self.pool])
            text = fill(rng, template, lang)
        is_noisy = rng.random() < noise
        if is_noisy:
            text = noisy(rng, text, lang)
        self.turns.append({"role": "caller", "text": text, "intent": intent, "language": lang, "noisy": is_noisy,
                           "should_handoff": intent == "handoff" if handoff is None else handoff, "pool": self.pool, "answer": False})

    def other(self, lang: str, kind: str) -> None:
        rng = self.rng
        phone = str(rng.choice("6789")) + "".join(rng.choice("0123456789") for _ in range(9))
        texts = {"name": rng.choice(NAMES), "phone": phone, "svc": rng.choice(SVC[lang]),
                 "day": rng.choice(DAY[lang]), "time": rng.choice(TIME[lang]),
                 "yes": rng.choice({"en": ["yes", "yes please", "correct"], "hi": ["हाँ", "हाँ जी", "सही है"], "hg": ["haan", "haan ji", "sahi hai"]}[lang]),
                 "bye": T["other"][lang]["unseen"][1] if self.pool == "unseen" else rng.choice({"en": ["no thanks", "that's all, bye", "thank you"], "hi": ["नहीं धन्यवाद", "बस इतना ही"], "hg": ["nahi dhanyavad", "bas itna hi"]}[lang])}
        self.say("other", lang, text=texts[kind], noise=0.1 if kind in ("phone",) else 0.2)
        # A slot answer given while the agent is waiting for it: the classifier is not used on these at runtime.
        # "bye" is said at idle, so it stays a regular turn.
        if kind != "bye":
            self.turns[-1]["pool"], self.turns[-1]["answer"] = "answer", True


def conversation(rng: random.Random, pool: str, scenario: str, lang: str) -> list[dict]:
    b = Builder(rng, pool)
    if rng.random() < 0.25:
        b.say("other", lang, template=rng.choice(T["other"][lang][pool][:3 if pool == "core" else 2]))  # opening greeting
    if scenario == "book":
        b.say("book", lang)
        for kind in rng.sample(["svc", "day", "time"], k=rng.randint(1, 3)):
            b.other(lang, kind)
        b.other(lang, "name"); b.other(lang, "phone"); b.other(lang, "yes"); b.other(lang, "bye")
    elif scenario in ("reschedule", "cancel"):
        b.say(scenario, lang)
        b.other(lang, "name"); b.other(lang, "phone")
        if scenario == "reschedule":
            b.other(lang, "day"); b.other(lang, "time")
        b.other(lang, "yes")
    elif scenario == "faq":
        b.say("faq", lang)
        if rng.random() < 0.5:
            b.say("faq", lang)
        b.other(lang, "bye")
    elif scenario == "handoff":
        b.say("handoff", lang)
    elif scenario == "frustrated_midflow":
        b.say("book", lang)
        b.say("handoff", lang, template=rng.choice([t for t in T["handoff"][lang][pool] if any(k in t.lower() for k in ("useless", "frustrat", "बकवास", "bakwas", "समझ", "samajh", "understanding", "repeated", "बता चुका", "bata chuka"))] or None))
    elif scenario == "garbled":
        b.say("other", lang, text=rng.choice(GIBBERISH), handoff=True, noise=0)
        b.turns[-1]["noisy"] = True
    return b.turns


def build(n: int, pool: str, rng: random.Random, start_id: int) -> list[dict]:
    scenarios = ["book"] * 5 + ["reschedule"] * 2 + ["cancel"] * 2 + ["faq"] * 3 + ["handoff"] * 3 + ["frustrated_midflow"] + ["garbled"]
    langs = ["en"] * 9 + ["hi"] * 5 + ["hg"] * 6
    convs = []
    for i in range(n):
        scenario, lang = rng.choice(scenarios), rng.choice(langs)
        if pool == "unseen" and scenario == "garbled":
            scenario = "faq"  # gibberish has no phrasing pool; keep it in the seen portion only
        turns = conversation(rng, pool, scenario, lang)
        convs.append({"id": start_id + i, "scenario": scenario, "language": lang, "turns": turns})
    return convs


def main() -> None:
    rng = random.Random(SEED)
    train = build(N_TRAIN, "core", rng, 0)
    val = build(N_VAL, "core", rng, 10_000)
    test_seen = build(N_TEST_SEEN, "core", rng, 20_000)
    test_unseen = build(N_TEST_UNSEEN, "unseen", rng, 30_000)
    splits = {"train": train, "val": val, "test": test_seen + test_unseen}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    stats = {}
    for name, convs in splits.items():
        rows = []
        for c in convs:
            for idx, t in enumerate(c["turns"]):
                rows.append({"conversation_id": c["id"], "turn": idx, "language": t["language"], "text": t["text"], "intent": t["intent"],
                             "should_handoff": t["should_handoff"], "noisy": t["noisy"], "pool": t["pool"], "awaiting_answer": t["answer"], "split": name, "synthetic": True})
        (DATA_DIR / f"{name}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        stats[name] = {"conversations": len(convs), "turns": len(rows), "intents": dict(Counter(r["intent"] for r in rows)),
                       "handoff_rate": round(sum(r["should_handoff"] for r in rows) / len(rows), 3),
                       "request_turns": sum(not r["awaiting_answer"] for r in rows),
                       "request_intents": dict(Counter(r["intent"] for r in rows if not r["awaiting_answer"])),
                       "unseen_phrasing_turns": sum(r["pool"] == "unseen" for r in rows),
                       "languages": dict(Counter(r["language"] for r in rows)), "noisy_share": round(sum(r["noisy"] for r in rows) / len(rows), 3)}
    meta = {"synthetic": True, "generator": "ml/generate_synthetic.py", "seed": SEED, "note": "Template-generated, NOT real calls. Labels are correct by construction. "
            "Test = 25 conversations with training-pool phrasing + 25 with phrasing unseen in train/val.", "stats": stats}
    (DATA_DIR / "synthetic_conversations.json").write_text(json.dumps({"metadata": meta, "splits": splits}, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    json.dump(stats, sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main()
