# Local tests — no keys, no network, no deploy.
# Run: python3 test_bot.py
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# No AI keys in tests: proves FAQ fallback always replies.
for name in list(os.environ):
    if "API_KEY" in name or name.startswith("CUSTOM_AI"):
        del os.environ[name]
os.environ["VERIFY_TOKEN"] = "test-verify-token"

import ai
import bot
import faq

FAILURES = []


def check(label, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + label + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(label)


def bangla_only(reply):
    stripped = re.sub(r"https?://\S+", "", reply).replace("TawZoon", "")
    return not re.search(r"[A-Za-z]", stripped) and bool(re.search(r"[\u0980-\u09ff]", reply))


CASES = [
    ("hi", None, "greeting"),
    ("আসসালামু আলাইকুম", None, "greeting"),
    ("moderator lagbe?", None, "moderator"),
    ("আমি কাজ করতে চাই", None, "kaj_reseller"),
    ("kaj korte chai, link dan", None, "kaj_reseller"),
    ("app download korte parsi na", None, "download_help"),
    ("registration bujhi na, kivabe khulbo", None, "registration_help"),
    ("eta ki salary job? beton koto?", None, "salary"),
    ("reference income kivabe hobe?", None, "reference"),
    ("team hisabe kaj korte chai", None, "team"),
    ("product er dam koto?", None, "product_price"),
    ("", "https://example.com/screenshot.png", "screenshot"),
    ("account khulechi, please active korun", None, "emergency"),
]

print("=" * 60)
for text, image, expected in CASES:
    intent = faq.detect_intent(text, has_image=bool(image))
    reply = bot.build_reply(text, image_url=image)
    print(f"\n--- customer: {text or '[screenshot]'}  (intent={intent})")
    print(reply)
    check(f"intent {text or 'screenshot'}", intent == expected, f"got {intent}")
    check(f"bangla-only {text or 'screenshot'}", bangla_only(reply))
    check(f"no hashtag {text or 'screenshot'}", "#" not in reply)
    check(f"no form link {text or 'screenshot'}",
          "forms" not in reply and "forms.gle" not in reply)
    if expected != "emergency":
        check(f"whatsapp hidden {text or 'screenshot'}", faq.WHATSAPP not in reply)
    check(f"old number hidden {text or 'screenshot'}", "01722" not in reply)

# Links in serial for reseller reply
reply = bot.build_reply("kaj korte chai")
check("3 links in serial",
      reply.index(faq.REGISTER_LINK) < reply.index(faq.DOWNLOAD_LINK) < reply.index(faq.GUIDE_LINK))
check("emergency gives whatsapp", faq.WHATSAPP in bot.build_reply("urgent problem, active korun"))
check("moderator offers reselling", "রিসেলিং" in bot.build_reply("moderator lagbe"))
check("salary clarified", "ফিক্সড স্যালারির চাকরি না" in bot.build_reply("salary job?"))

# Every built-in reply is Bangla-only (TawZoon + URLs excepted)
for intent, text in faq._REPLIES.items():
    check(f"reply bangla-only: {intent}", bangla_only(text))

# AI guardrails
check("guardrail ok bangla", ai.validate_reply("হ্যাঁ, TawZoon-এ রিসেলিং করতে পারবেন।"))
check("guardrail rejects english", not ai.validate_reply("হ্যাঁ, you can do reselling."))
check("guardrail rejects hashtag", not ai.validate_reply("হ্যাঁ পারবেন #TawZoon"))
check("guardrail rejects form", not ai.validate_reply("এখানে যান https://docs.google.com/forms/x"))
check("guardrail rejects other phone", not ai.validate_reply("কল করুন 01722439516"))
check("guardrail allows emergency whatsapp", ai.validate_reply("যোগাযোগ করুন 01337176925"))
check("guardrail rejects invented price", not ai.validate_reply("দাম মাত্র ৫০০ টাকা।".replace("৫০০", "500")))
check("guardrail rejects ai mention", not ai.validate_reply("আমি একটি এআই বট।"))

# Provider slots: multiple Gemini + any custom provider via env
os.environ.update({
    "GEMINI_API_KEY": "g1", "GEMINI_API_KEY_2": "g2",
    "GEMINI_API_KEY_3": "g3", "GROQ_API_KEY": "gr1",
    "OPENROUTER_API_KEY": "or1",
    "AI_API_KEY": "any1", "AI_BASE_URL": "https://api.example.com/v1",
    "AI_MODEL": "some-model", "AI_PROVIDER_NAME": "AnyProvider",
    "CUSTOM_AI_1_API_KEY": "c1",
    "CUSTOM_AI_1_BASE_URL": "https://api.deepseek.com/v1",
    "CUSTOM_AI_1_MODEL": "deepseek-chat",
})
slots = ai.provider_slots()
print("\nProvider slots:", [s[0] for s in slots])
check("7 provider slots", len(slots) == 7, f"got {len(slots)}")
check("3 gemini slots", [s[0] for s in slots[:3]] == ["Gemini#1", "Gemini#2", "Gemini#3"])
check("generic any-provider slot", any(s[0] == "AnyProvider" for s in slots))
for name in list(os.environ):
    if "API_KEY" in name or name.startswith(("CUSTOM_AI", "AI_")):
        del os.environ[name]
check("no keys = no slots, faq still replies",
      ai.provider_slots() == [] and bool(bot.build_reply("hi")))

# Webhook verify + message handling (send mocked)
client = bot.app.test_client()
ok = client.get("/webhook?hub.mode=subscribe&hub.verify_token=test-verify-token&hub.challenge=12345")
check("webhook verify ok", ok.status_code == 200 and ok.get_data(as_text=True) == "12345")
bad = client.get("/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=12345")
check("webhook verify rejects wrong token", bad.status_code == 403)

sent = []
bot.send_message = lambda rid, text: sent.append((rid, text)) or True
bot.send_typing = lambda rid: None
event = {"sender": {"id": "customer1"},
         "message": {"mid": "m1", "text": "moderator lagbe?"}}
bot.handle_event(event)
bot.handle_event(event)  # duplicate mid — must not reply twice
check("one reply, dedupe works", len(sent) == 1 and "শীঘ্রই কিছু মডারেটর নিবো" in sent[0][1])

sent.clear()
bot.handle_event({"sender": {"id": "customer2"},
                  "message": {"mid": "m2", "attachments": [
                      {"type": "image",
                       "payload": {"url": "https://example.com/shot.png"}}]}})
check("screenshot gets reply", len(sent) == 1 and "স্ক্রিনশট" in sent[0][1])

print("\n" + "=" * 60)
if FAILURES:
    print(f"{len(FAILURES)} FAILURES: {FAILURES}")
    sys.exit(1)
print("ALL TESTS PASSED")

# --- 14 Dec additions ---
import faq as _f
assert _f.detect_intent("ami AI er sathe kotha bolbo na") == "human_handoff"
assert "একটু অপেক্ষা করুন" in _f.intent_reply("human_handoff")
assert "01337176925" in _f.intent_reply("human_handoff")
assert _f.detect_intent("taka withdraw kivabe") == "withdraw"
assert "বিকাশ" in _f.intent_reply("withdraw")
assert _f.detect_intent("ami eta nibo") == "product_buy"
assert "দ্রুত ডেলিভারি" in _f.intent_reply("product_buy")
assert _f.detect_intent("app er vitore bujhtesi na") == "app_help"
assert "কোর্সেস" in _f.intent_reply("app_help")
print("PASS 14 Dec additions (handoff/withdraw/product/app)")
