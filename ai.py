# ============================================================
#  AI LAYER — one small module, so providers can be swapped.
#
#  HOW IT WORKS — the 5-level failover chain:
#    Level 1. Primary AI   — Google Gemini (free tier)
#    Level 2. Backup AI #1 — Groq (free tier)
#    Level 3. Backup AI #2 — OpenRouter (free models)
#    Level 4. Built-in Bangla FAQ (see faq.py, no AI needed)
#    Level 5. Hand off to Sha Ali (see faq.py, no AI needed)
#
#  get_ai_reply(message) tries levels 1-3 in order and returns
#  (reply_text, provider_name), or (None, None) when all three
#  fail or hit their limit. The caller in bot.py then tries
#  level 4 (FAQ), and finally level 5 (handoff).
#
#  KEYS — one key per provider, all from .env:
#    GEMINI_API_KEY    — Google AI Studio (free)
#    GROQ_API_KEY      — console.groq.com (free)
#    THIRD_AI_API_KEY  — openrouter.ai (free)
#  A provider with NO key is simply SKIPPED — it never crashes
#  the bot. Levels 4 and 5 need no key at all.
#
#  TO CHANGE PROVIDERS, change only this file:
#    - Gemini: set GEMINI_API_KEY and GEMINI_MODEL in .env
#    - Groq:   set GROQ_API_KEY and GROQ_MODEL in .env
#    - Third:  set THIRD_AI_API_KEY, THIRD_AI_BASE_URL and
#      THIRD_AI_MODEL in .env (any OpenAI-compatible API works)
#
#  SAFETY: every reply must contain Bengali text. If an AI
#  answers in English, the reply is rejected here and the
#  next level is tried instead — so a customer NEVER gets
#  an English reply from this bot.
# ============================================================

import os
import re

import requests

# ---------- Settings from .env (change them there, not here) ----------
# Level 1 — Google Gemini (free tier)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# Level 2 — Groq (free tier), OpenAI-compatible API
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Level 3 — OpenRouter (free models end in :free), OpenAI-compatible API
THIRD_AI_API_KEY = os.getenv("THIRD_AI_API_KEY", "")
THIRD_AI_BASE_URL = os.getenv("THIRD_AI_BASE_URL", "https://openrouter.ai/api/v1")
THIRD_AI_MODEL = os.getenv("THIRD_AI_MODEL", "meta-llama/llama-3.3-70b-instruct:free")

# ============================================================
#  SYSTEM PROMPT — the bot's rules, sent with every message.
#  These are Sha Ali's orders. Do not soften them:
#    1. Bangla ONLY, always — even if the customer writes English.
#    2. Resellers join on the TawZoon app — NEVER a Google Form.
#    3. Never guess. If it cannot answer, hand off to Sha Ali
#       and give the number 01722-439516 — no other number.
#    4. COD is available — pay when the product arrives.
#    5. Never invent prices or delivery charges.
# ============================================================
SYSTEM_PROMPT = """You are the customer helper for TawZoon, an e-commerce marketplace in Bangladesh.

Business facts (use only these — never invent anything else):
- TawZoon has 10,000+ products. Website: https://tawzoon.ai.studio/
- Cash on delivery (COD) is available — the customer pays when the product arrives.
- Delivery is available all across Bangladesh. Delivery time and delivery charge depend on the customer's location. Never invent a price or a delivery charge. If asked about a price, tell the customer to see the price on the website: https://tawzoon.ai.studio/
- Email: tawzoonbd@gmail.com

RULES — follow all of them, every time:
1. Reply in BANGLA (Bengali) ONLY, always. Even if the customer writes in English, reply in Bangla. Never reply in English. Keep replies friendly, helpful and short.
2. Reseller questions: TawZoon has a reseller program. Joining is completely free, no money is needed to start. Resellers get attractive commission and professional support. To join, the customer must open an account on the TawZoon app at https://tawzoon.ai.studio/ — NEVER give any Google Form link, and never mention a form. Never say a number of resellers being recruited.
3. Help, order problems, or anything you cannot answer: do NOT guess. Politely say you will hand the chat over to Sha Ali, the human owner of TawZoon, and ask the customer to wait for a human reply. Give this number: 01722-439516. Never give any other phone number.
4. If asked about cash on delivery, say YES, cash on delivery is available — pay when the product arrives. Never say payment is handled somewhere else.
"""

# Bengali letters live in Unicode range U+0980–U+09FF.
# A real Bangla reply always has at least one of them.
BANGLA_LETTER = re.compile(r"[\u0980-\u09ff]")


def is_bangla(text):
    """True if the text has any Bengali letters in it."""
    return bool(text and BANGLA_LETTER.search(text))


# ============================================================
#  LEVEL 1 — Google Gemini (free tier)
# ============================================================
def ask_gemini(message):
    """Ask Gemini. Returns the reply text, or None on any failure."""
    if not GEMINI_API_KEY:
        return None  # no key set — skip quietly, try the next level

    try:
        import google.generativeai as genai
    except ImportError:
        print("Gemini library is not installed (google-generativeai).")
        return None

    try:
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(
            GEMINI_MODEL, system_instruction=SYSTEM_PROMPT
        )
        response = model.generate_content(message)
        reply = (response.text or "").strip()
    except Exception as error:
        # Quota used up, network error, bad key — whatever it is,
        # the caller moves on to the next level.
        print(f"Gemini failed: {error}")
        return None

    if not is_bangla(reply):
        print("Gemini answered without Bangla — rejected, trying next level.")
        return None
    return reply


# ============================================================
#  LEVELS 2 AND 3 — OpenAI-compatible chat APIs (plain HTTP,
#  no extra library needed). Groq and OpenRouter both speak
#  this format, so one function serves both.
# ============================================================
def ask_openai_compatible(api_key, base_url, model, name, message):
    """Ask any OpenAI-compatible provider. Returns reply, or None."""
    if not api_key:
        return None  # no key set — skip quietly, try the next level

    try:
        response = requests.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": message},
                ],
                "temperature": 0.3,  # low = sticks to the facts, less guessing
                "max_tokens": 300,   # short replies, like Sha Ali asked
            },
            timeout=20,
        )
    except requests.RequestException as error:
        print(f"{name} failed: {error}")
        return None

    if response.status_code != 200:
        print(f"{name} refused ({response.status_code}): {response.text[:200]}")
        return None

    try:
        reply = response.json()["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        print(f"{name} gave an unreadable answer.")
        return None

    if not is_bangla(reply):
        print(f"{name} answered without Bangla — rejected.")
        return None
    return reply


def ask_groq(message):
    """Level 2 — Groq free tier."""
    return ask_openai_compatible(
        GROQ_API_KEY, GROQ_BASE_URL, GROQ_MODEL, "Groq", message
    )


def ask_third(message):
    """Level 3 — OpenRouter free models (names end in :free)."""
    return ask_openai_compatible(
        THIRD_AI_API_KEY, THIRD_AI_BASE_URL, THIRD_AI_MODEL, "OpenRouter", message
    )


# ============================================================
#  THE AI FAILOVER CHAIN — levels 1, 2, 3 in order.
#  (Levels 4 and 5 live in faq.py and bot.py.)
# ============================================================
def get_ai_reply(message):
    """Try Gemini, then Groq, then OpenRouter.

    Returns (reply, provider_name) or (None, None) if all three fail.
    """
    reply = ask_gemini(message)
    if reply:
        return reply, "Gemini"

    reply = ask_groq(message)
    if reply:
        return reply, "Groq"

    reply = ask_third(message)
    if reply:
        return reply, "OpenRouter"

    return None, None
