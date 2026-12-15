# TawZoon Messenger Bot (NEW — 14 Dec 2026)

Bangla-only, human-like replies for the TawZoon Page
(Page ID `370627092795447`). Only the name **TawZoon** is
written in English letters. Spec: `NEW_BOT_SPEC.md`.

## How it answers

1. **Understands first** — intent detection (greeting,
   kaj/reseller, moderator, salary confusion, registration
   help, download help, reference income, team,
   product/price, emergency) in Bangla/Banglish/English.
2. **Known intent** → built-in human Bangla reply (`faq.py`).
   3 links in serial, no hashtags:
   register → app download → guide video.
   WhatsApp `01337176925` only for exact product / photo-not-found / human handoff.
   Moderator not needed now → reselling/reference offered.
   Reselling, reference income and team work all running now; reseller hiring ongoing. Never invents price/delivery/office,
   never says a reseller number, never a form link.
3. **Screenshot / unknown** → AI chain (`ai.py`), 6–7+ backup
   slots tried in order, first good Bangla reply wins.
   Guardrails reject English (except TawZoon), hashtags,
   form links, other phone numbers, invented prices.
4. **All AI fails** → `faq.py` fallback. Reply never fails.

## AI keys — any provider, env vars only

Sha Ali signs up and pastes every key himself (Railway
Variables / local `.env`). Never in chat, never hardcoded.
Empty slot = skipped.

| Slot | Env vars |
|---|---|
| Gemini ×4 (multiple Gmail) | `GEMINI_API_KEY`, `GEMINI_API_KEY_2/3/4` (or `GEMINI_API_KEYS=k1,k2`) |
| Groq ×2 | `GROQ_API_KEY`, `GROQ_API_KEY_2` |
| OpenRouter | `OPENROUTER_API_KEY` |
| Any provider | `AI_API_KEY` + `AI_BASE_URL` + `AI_MODEL` (+ `AI_PROVIDER_NAME`) |
| Extra custom ×4 | `CUSTOM_AI_1_API_KEY/BASE_URL/MODEL` … `CUSTOM_AI_4_*` |

Any OpenAI-compatible `/chat/completions` API works in the
generic/custom slots (OpenAI, DeepSeek, Together, Mistral,
Cerebras, etc.). Free keys: Gemini
https://aistudio.google.com/apikey · Groq
https://console.groq.com/keys · OpenRouter
https://openrouter.ai/keys

## Go live (Sha Ali's steps — not done yet)

1. **GitHub:** push this folder to
   https://github.com/mdshaali9516-ai/tawzoon-messenger-bot
   (repo already exists; code update only).
2. **Railway:** https://railway.com/project/718c2eb6-a4b5-49f1-8608-41acb1aa5afb
   → New Service → Deploy from GitHub repo above.
   (`railway.json` already runs `python bot.py`.)
3. **Railway Variables** (paste himself):
   `VERIFY_TOKEN` (his own random word),
   `PAGE_ACCESS_TOKEN` (from the existing Meta app
   "TawZoon Messenger Bot", Page connected),
   `APP_SECRET` (optional, recommended),
   plus whichever AI keys he has (table above).
4. **Public URL:** Railway service → Settings → Networking →
   Generate Domain. Webhook URL =
   `https://<that-domain>/webhook`
5. **Meta webhook:** developers.facebook.com → app
   "TawZoon Messenger Bot" → Messenger → Webhooks →
   Callback URL = webhook URL above, Verify Token = same
   `VERIFY_TOKEN` → Verify and Save → subscribe Page to
   `messages`.
6. **Test:** message the Page from another account:
   "hi", "moderator lagbe", "kaj korte chai", a screenshot.
   Keep Meta Business Agent OFF (double replies otherwise).

## Local run / tests

```bash
pip install -r requirements.txt
cp .env.example .env   # fill values himself
python bot.py
python3 test_bot.py    # 109 checks, no keys/network needed
```

## Files

- `bot.py` — webhook server, intent routing, Send API
- `faq.py` — intent detection + built-in Bangla replies
- `ai.py` — multi-provider AI chain + guardrails
- `test_bot.py` — local simulated-message tests
- `NEW_BOT_SPEC.md` — Sha Ali's spec (14 Dec 2026)
- `.env.example` — every env var, no values
- `railway.json` — Railway start command

## 15 Dec 2026 night — WhatsApp-final port

AI-first short Bangla, TawZoon-এর এজেন্ট identity, sir/madam title lock, salam only if given, delivery Dhaka 70 / outside 120, exact product picture/SKU/name selling-price only, screenshot/logo/comment reading after exact visual search, absent exact-not-found, stale-event guard, handoff admin + WhatsApp number, no wait/30-min wording (WhatsApp only), NO handoff pause (16 Dec — next message replies normally), only manual-reply 5-min pause. Local tests: `python3 test_bot.py` (149 checks).
