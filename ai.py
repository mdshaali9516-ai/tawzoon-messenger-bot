# ============================================================
#  AI LAYER — flexible, any provider, 6-7+ backup slots.
#
#  Sha Ali can plug in ANY API key via env vars. Slots are
#  tried in order; a slot with no key is skipped quietly.
#  If every AI slot fails, bot.py falls back to faq.py, so
#  a customer ALWAYS gets a reply.
#
#  SLOTS (all optional, keys only from env — never hardcode):
#    Gemini (Google AI Studio, free):
#      GEMINI_API_KEY, GEMINI_API_KEY_2, GEMINI_API_KEY_3,
#      GEMINI_API_KEY_4   (or GEMINI_API_KEYS=key1,key2,...)
#      GEMINI_MODEL (default gemini-2.0-flash)
#    Groq (free, OpenAI-compatible):
#      GROQ_API_KEY, GROQ_API_KEY_2
#      GROQ_MODEL, GROQ_BASE_URL
#    OpenRouter (free models end in :free):
#      OPENROUTER_API_KEY  (legacy name THIRD_AI_API_KEY also works)
#      OPENROUTER_MODEL / THIRD_AI_MODEL
#    ANY other provider (OpenAI-compatible chat API):
#      AI_API_KEY + AI_BASE_URL + AI_MODEL          (generic slot)
#      CUSTOM_AI_1_API_KEY + CUSTOM_AI_1_BASE_URL + CUSTOM_AI_1_MODEL
#      CUSTOM_AI_2_... up to CUSTOM_AI_4_...
#    Example generic providers: OpenAI, Together, DeepSeek,
#    Mistral, Cerebras, SambaNova — anything with a
#    /chat/completions endpoint works.
#
#  SCREENSHOTS: if the customer sent an image, it is passed
#  to the AI (Gemini inline image / OpenAI-compatible
#  image_url) so the reply fits what the screenshot shows.
#
#  GUARDRAILS: every AI reply is validated before sending —
#  must contain Bangla, no hashtags, no form links, no phone
#  number except the emergency WhatsApp, no invented price
#  amounts, never mention AI/bot. A bad reply is rejected
#  and the next slot is tried.
# ============================================================

import base64
import os
import re

import requests

from faq import REGISTER_LINK, DOWNLOAD_LINK, GUIDE_LINK, WHATSAPP

SYSTEM_PROMPT = f"""If customer asks Alhamdulillah sura, that is Surah Al-Fatiha, recite it correctly, never Ikhlas. Use TawZoon facts from system only as needed, reply in your own human words, never copy fixed SMS. Answer the customer's actual question first, even if outside TawZoon (sura, joke, weather, general knowledge). Never invent live weather. Then gently offer TawZoon help in one short line. You reply to customers on the TawZoon Facebook Page Messenger, like a friendly human moderator. The customer must never realise an AI is replying.

Facts (use only these — never invent anything else):
- TawZoon is a reselling app. People can resell AND earn reference income (someone joining under their reference).
- Reselling, reference income and team work are ALL running now. Reseller hiring is ongoing. Never say coming soon for these.
- Moderator: not taking right now, but will take some very soon. Console them warmly: ask them to wait a little. Meanwhile offer reselling or reference income.
- This is NOT a fixed-salary job. Income comes from reselling and reference income; people can build a career and earn well.
- Money: totally free, not even one taka needed, no advance taken. One rule: if a customer refuses/does not take an ordered product, that product's delivery charge must be borne by the reseller — the company will not bear it.
- Account create: {REGISTER_LINK}
- App download: {DOWNLOAD_LINK}
- Guide video: {GUIDE_LINK}
- Withdraw: money can be withdrawn quickly. In the app: Dashboard -> টাকা উত্তোলন -> bKash/Nagad/Bank, account number, submit.
- Products are also SOLD here. If a customer sends a product picture or wants to buy a product, carefully give the WhatsApp number {WHATSAPP} and say: স্যার, এই নাম্বারে যোগাযোগ করুন, ওনাদের সাথে কথা বললেই আপনার প্রোডাক্টটা দ্রুত ডেলিভারি হয়ে যাবে।
- App map: top-right round profile photo -> login/profile, referral link there. Dashboard has টিম, অর্ডারস, রেফারেল, ওয়ালেট, টাকা উত্তোলন, কোর্সেস, মার্কেটিং, হেল্প. Courses/Training Center has 4 videos: account open, app install, order place, product share. If someone inside the app does not understand: profile photo (top right) -> login -> Dashboard -> কোর্সেস -> watch reselling videos; income will start InshaAllah; any problem, tell us, we will help. Describe sections by name, not exact screen position.
- Emergency WhatsApp: {WHATSAPP} — give ONLY if very urgent, product buying, human requested, or you truly cannot help.

Rules, every time:
1. First understand intent from tone: if person seems came for work/job/income (even indirect hint), treat as work. Product price/buy = no work links, WhatsApp only. First understand what the customer actually said (or what their screenshot shows), then reply to that. Never a blind fixed reply.
2. Reply ONLY in Bangla (Bengali script), warm and human, SHORT — only as much as the customer's text needs, never padded or made-up long replies. Never English words. The ONLY English allowed is the name TawZoon, always written "TawZoon", plus the links themselves. Write রিসেলিং, রেফারেন্স ইনকাম, মডারেটর, হোয়াটসঅ্যাপ, অ্যাপ in Bangla script. The customer may write Bangla, Banglish, or English — still reply in Bangla only.
3. NEVER include any link/URL in your reply. Links are sent separately only when needed. No hashtags.
4. Context links: cannot download app -> download link. Does not understand registration -> registration link + guide video. Does not understand at all -> guide video link.
5. Never invent founder/owner. Customer name EXACTLY as profile, same script. Never invent prices, delivery charges/times, office/showroom address, or commission amounts. Never say a number of resellers. Never give any form link.
6. Never mention AI, bot, robot, or that you are automated.
7. Always address customer respectfully as স্যার (male name) or ম্যাম (female name) using their name. ONLY if customer asks how you are, say you are well. Otherwise NEVER start with আমি ভালো আছি / আপনি কেমন আছেন. Answer their exact point directly. Understand every message like a human.
8. Never greet with আসসালামু আলাইকুম unless customer greeted first in this message. Like/thumbs-up/sticker: reply only short ধন্যবাদ, ask what they want, no WhatsApp, no long text.
9. No random or irrelevant text. Handle everything neatly. Never dump all information at once — only what that message needs.
"""

BANGLA_LETTER = re.compile(r"[\u0980-\u09ff]")
# Bangladeshi mobile numbers in any common writing style.
_PHONE = re.compile(r"(?:\+?880|0)1[3-9][\s-]?\d{4}[\s-]?\d{4}")
# Money amounts the AI must never invent (৳500, 500 taka, $20...).
_MONEY = re.compile(r"(৳|tk\.?|taka|টাকা|\$)\s?\d|\d+\s?(৳|tk\.?|taka|টাকা)")
_FORBIDDEN = [
    "#",                       # hashtags — Sha Ali: remove them
    "docs.google.com/forms",   # recruitment form — never
    "forms.gle",
    "01722",                   # old help number — never give it now
    "আমি একটি এআই", "আমি একটা এআই", "AI bot", "এআই বট", "রোবট",
]


_URL = re.compile(r"https?://\S+")


def validate_reply(reply):
    """True only if an AI reply is safe to send to a customer.

    Bangla ONLY: after removing URLs and the name TawZoon
    (always written in English letters), no English letter
    may remain.
    """
    if not reply or not BANGLA_LETTER.search(reply):
        return False
    stripped = _URL.sub("", reply).replace("TawZoon", "")
    if re.search(r"[A-Za-z]", stripped):
        return False
    lowered = reply.lower()
    if any(bad.lower() in lowered for bad in _FORBIDDEN):
        return False
    if _MONEY.search(lowered):
        return False  # invented price/amount risk
    for number in _PHONE.findall(reply):
        digits = re.sub(r"\D", "", number)
        if digits.endswith(WHATSAPP[1:]):  # 1337176925 — allowed
            continue
        return False  # any other phone number — reject
    return True


# ------------------------------------------------------------
#  PROVIDER SLOTS — built fresh from env on every call, so
#  adding/removing a key needs no code change.
# ------------------------------------------------------------
def _env(name, default=""):
    return (os.getenv(name) or default).strip()


def provider_slots():
    """Ordered list of (name, kind, api_key, base_url, model)."""
    slots = []

    # Gemini — up to 4 keys (different Gmail accounts = more quota)
    gemini_keys = [k.strip() for k in _env("GEMINI_API_KEYS").split(",") if k.strip()]
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2",
                 "GEMINI_API_KEY_3", "GEMINI_API_KEY_4",
                 "GEMINI_API_KEY_5", "GEMINI_API_KEY_6",
                 "GEMINI_API_KEY_7"):
        if _env(name):
            gemini_keys.append(_env(name))
    gemini_model = _env("GEMINI_MODEL", "gemini-flash-lite-latest")
    for i, key in enumerate(dict.fromkeys(gemini_keys), 1):
        slots.append((f"Gemini#{i}", "gemini", key, "", gemini_model))

    # Groq — up to 2 keys
    groq_model = _env("GROQ_MODEL", "llama-3.1-8b-instant")
    groq_url = _env("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    for i, name in enumerate(("GROQ_API_KEY", "GROQ_API_KEY_2"), 1):
        if _env(name):
            slots.append((f"Groq#{i}", "openai", _env(name), groq_url, groq_model))

    # OpenRouter
    or_key = _env("OPENROUTER_API_KEY") or _env("THIRD_AI_API_KEY")
    if or_key:
        slots.append((
            "OpenRouter", "openai", or_key,
            _env("OPENROUTER_BASE_URL") or _env("THIRD_AI_BASE_URL",
                 "https://openrouter.ai/api/v1"),
            _env("OPENROUTER_MODEL") or _env("THIRD_AI_MODEL",
                 "meta-llama/llama-3.3-70b-instruct:free"),
        ))

    # Generic slot — ANY OpenAI-compatible provider
    if _env("AI_API_KEY"):
        slots.append((
            _env("AI_PROVIDER_NAME", "CustomAI"), "openai",
            _env("AI_API_KEY"),
            _env("AI_BASE_URL", "https://api.openai.com/v1"),
            _env("AI_MODEL", "gpt-4o-mini"),
        ))

    # Extra custom slots 1-4 — any provider each
    for i in range(1, 5):
        key = _env(f"CUSTOM_AI_{i}_API_KEY")
        if key:
            slots.append((
                _env(f"CUSTOM_AI_{i}_NAME", f"CustomAI#{i}"), "openai", key,
                _env(f"CUSTOM_AI_{i}_BASE_URL", "https://api.openai.com/v1"),
                _env(f"CUSTOM_AI_{i}_MODEL", "gpt-4o-mini"),
            ))

    return slots


# ------------------------------------------------------------
#  PROVIDER CALLS
# ------------------------------------------------------------
def _ask_gemini(api_key, model, message, image_url=None):
    parts = [{"text": message or "Customer sent this screenshot. Reply helpfully in Bangla."}]
    if image_url:
        try:
            img = requests.get(image_url, timeout=15)
            if img.status_code == 200 and img.content:
                mime = img.headers.get("Content-Type", "image/jpeg").split(";")[0]
                parts.append({"inline_data": {
                    "mime_type": mime,
                    "data": base64.b64encode(img.content).decode(),
                }})
        except requests.RequestException:
            pass  # screenshot fetch failed — answer from text alone
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent",
            headers={"x-goog-api-key": api_key,
                     "Content-Type": "application/json"},
            json={
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 400},
            },
            timeout=6,
        )
    except requests.RequestException as error:
        print(f"Gemini failed: {error}")
        return None
    if response.status_code != 200:
        print(f"Gemini refused ({response.status_code}): {response.text[:200]}")
        return None
    try:
        parts_out = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts_out).strip() or None
    except (KeyError, IndexError, TypeError):
        return None


def _ask_openai_compatible(api_key, base_url, model, name, message, image_url=None):
    if image_url:
        content = [
            {"type": "text",
             "text": message or "Customer sent this screenshot. Reply helpfully in Bangla."},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]
    else:
        content = message
    try:
        response = requests.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {api_key}",
                     "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
                "temperature": 0.4,
                "max_tokens": 400,
            },
            timeout=6,
        )
    except requests.RequestException as error:
        print(f"{name} failed: {error}")
        return None
    if response.status_code != 200:
        print(f"{name} refused ({response.status_code}): {response.text[:200]}")
        return None
    try:
        return response.json()["choices"][0]["message"]["content"].strip() or None
    except (KeyError, IndexError, TypeError):
        return None


def get_ai_reply(message, image_url=None, customer_name=""):
    """Ask first 3 AI slots in parallel, take fastest good reply."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    msg = (f"Customer exact profile name: {customer_name}. Use ONLY this name, never change/invent, same script letters. Address them respectfully as স্যার or ম্যাম according to the name (female name = ম্যাম, male name = স্যার). Customer message: "+message) if customer_name else message
    slots = provider_slots()[:3]
    if not slots:
        return None, None
    def ask(slot):
        name, kind, key, base_url, model = slot
        r = _ask_gemini(key, model, msg, image_url) if kind=="gemini" else _ask_openai_compatible(key, base_url, model, name, msg, image_url)
        return name, r
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs=[ex.submit(ask,s) for s in slots]
        for fut in as_completed(futs, timeout=20):
            try:
                name, reply = fut.result()
            except Exception:
                continue
            if reply and validate_reply(reply):
                return reply, name
    return None, None

# Write TawZoon in English only, never তাওয়জুন. Short reply, no long pitch repeat.
