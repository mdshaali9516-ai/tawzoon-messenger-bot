# 🤖 TawZoon Messenger Bot — AI helper for the TawZoon Page

A customer writes to the **TawZoon (Marketplace)** Facebook Page on
Messenger. This bot reads the message, finds an answer, and sends
**one reply back — always in Bangla, never in English.**

Written in Python (Flask), same simple style as the Discord bot
(`~/workspace/discord-bot/bot.py`). Every part has comments in
simple English.

## What it can do

| What | How |
|---|---|
| 💬 Answer customers | In Bangla only — even if the customer writes in English |
| 🛍️ Prices | Points to the website, never invents a price |
| 💵 Cash on delivery | Says yes — pay when the product arrives |
| 🚚 Delivery | All across Bangladesh; charge depends on the address |
| 🤝 Resellers | 10 resellers, free to join — sign up on the TawZoon app, never a form link |
| 🆘 Help / problems | Hands the chat to Sha Ali and gives 01722-439516 |
| 🔁 Failover chain | 5 levels, one after another (see below) |

## The 5-level failover chain

The bot tries each level in order and uses the **first one that works**.
It sends exactly **one reply** per customer message.

| Level | What | Needs a key? |
|---|---|---|
| 1 | Primary AI — Google Gemini (free tier) | Yes — `GEMINI_API_KEY` |
| 2 | Backup AI #1 — Groq (free tier) | Yes — `GROQ_API_KEY` |
| 3 | Backup AI #2 — OpenRouter (free models, names end in `:free`) | Yes — `THIRD_AI_API_KEY` |
| 4 | Built-in Bangla FAQ (price, COD, delivery, reseller, help) | No |
| 5 | Hand off to Sha Ali, the human owner | No |

Each free AI needs **its own free API key** — Sha Ali signs up himself,
one key per provider. A provider with **no key is simply skipped**, it
never crashes the bot. Levels 4 and 5 need no key at all, so the bot
always has an answer — even with zero AI keys set, it still answers
from the FAQ and hands off to Sha Ali when it has to.

Extra safety: every AI reply is checked for Bengali letters. If an AI
answers in English, that reply is thrown away and the next level is
tried — so a customer never gets an English reply.

## Setup (do it once)

### 1. Install Python 3.10 or newer
Check: `python3 --version`

### 2. Install the libraries
```bash
cd messenger-bot
python3 -m venv venv
source venv/bin/activate        # on Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Create the Meta app (Sha Ali does this himself)
1. Go to https://developers.facebook.com and log in with your own account.
2. **Create App** → choose **Other** → type **Business** → name it `TawZoon Bot`.
3. Add the **Messenger** product (left menu → Add Product → Messenger → Set up).
4. Under Messenger → **Connect a Page**: pick the **TawZoon (Marketplace)** Page.
5. Under **Access Tokens**, click **Generate Token** for that Page.
   This is the `PAGE_ACCESS_TOKEN`. **Paste it yourself into `.env`
   (or into Railway Variables). Never send it in a chat, screenshot,
   or any file you share.**
6. Copy the **App Secret** from Settings → Basic into `.env` as
   `APP_SECRET` (optional, but recommended).
7. Pick any random word as your `VERIFY_TOKEN` and put it in `.env`.

### 4. Set the secrets
```bash
cp .env.example .env
```
Open `.env` and fill in your values. You can leave any AI key empty —
that level is just skipped. You need at least `VERIFY_TOKEN` and
`PAGE_ACCESS_TOKEN` for the bot to start.

Get the free AI keys here (each is a free signup, Sha Ali does it himself):
- Gemini: https://aistudio.google.com/apikey
- Groq: https://console.groq.com/keys
- OpenRouter: https://openrouter.ai/keys

### 5. Set the webhook
1. In the Meta app, go to Messenger → **Webhooks** → **Add Callback URL**.
2. Callback URL: your hosted bot address + `/webhook`
   (example: `https://your-bot.up.railway.app/webhook`)
3. Verify token: the same word you put in `.env` as `VERIFY_TOKEN`.
4. Click **Verify and Save**. Meta checks the URL once — the bot
   answers the check automatically.
5. Under **Webhook Subscriptions**, tick **messages**, then click
   **Subscribe** next to your TawZoon Page.

### 6. Run it
```bash
python bot.py
```
You should see:
```
🤖 TawZoon Messenger Bot starting...
   Page ID: 61561144460273
   Website: https://tawzoon.ai.studio/
   Help number: 01722-439516
```

Test it: send a message to the TawZoon Page from another Facebook
account. The bot should reply in Bangla.

If you see `ERROR: VERIFY_TOKEN not set` (or `PAGE_ACCESS_TOKEN`),
your `.env` file is missing or the line is empty — check step 4.

## Keep it running 24/7

**Option A — Railway (free trial, same as the Discord bot):**
1. Push this folder to a GitHub repo
2. https://railway.app → New Project → Deploy from GitHub
3. In Variables, add your secrets from `.env`:
   `VERIFY_TOKEN`, `PAGE_ACCESS_TOKEN`, `APP_SECRET`,
   `GEMINI_API_KEY`, `GROQ_API_KEY`, `THIRD_AI_API_KEY`
   (add only the keys you have — missing ones are skipped)
4. Deploy — Railway keeps it running. The `railway.json` file in
   this folder already tells Railway to run `python bot.py`.

**Option B — your own Linux server / VPS (free if you already have one):**
run it with `systemd` like the Discord bot's `.service` file, or
simply `nohup python bot.py &`.

**Option C — Render (free tier):**
1. Push to GitHub, then https://render.com → New → Web Service
2. Build command: `pip install -r requirements.txt`
3. Start command: `python bot.py`
4. Add the same environment variables as in Option A.

## Honest limits — read this before going live

- **Meta app review:** a new Meta app starts in development mode.
  Real customers can only use it after Meta approves the
  `pages_messaging` permission (App Review). The review needs a
  short video showing the bot working and a privacy policy URL.
  Until approval, only people you add as testers in the app can
  message the bot. This can take a few days — plan for it.
- **Free AI limits:** each free AI has a monthly/daily limit.
  That is exactly why there are 3 AI levels + FAQ + handoff:
  when one limit runs out, the next level takes over. The free
  allowances reset monthly — unused allowance does not roll over.
- **Meta's Messenger allowances** also reset monthly. The bot
  itself never pays Meta anything; only Meta's own paid plans
  (like Meta One / Business Agent) cost money.
- **One bot at a time:** this bot and Meta's own Business Agent
  cannot both answer the same Page. Keep the Business Agent
  **paused** while this bot is live (it is paused now).

## Files

- `bot.py` — the webhook server (the whole bot, read the comments)
- `ai.py` — the AI layer: Gemini, Groq, OpenRouter + the Bangla safety check
- `faq.py` — built-in Bangla FAQ answers + the handoff message
- `requirements.txt` — the libraries to install
- `.env.example` — copy to `.env` and put your secrets there
- `railway.json` — tells Railway how to run the bot

## Changing things (for learning)

- **Change an answer:** edit the text in `faq.py` (the `FAQ` list)
  or the rules in `ai.py` (the `SYSTEM_PROMPT` text).
- **Change the help number or website:** edit the top
  `CONFIG` section in `bot.py` — and the same facts in `ai.py`
  and `faq.py`, so all three places agree.
- **Add a 4th AI provider:** copy the `ask_groq` function in
  `ai.py`, change the key/URL/model, and add one line in
  `get_ai_reply`.
- **Change the AI model:** change `GEMINI_MODEL`, `GROQ_MODEL`
  or `THIRD_AI_MODEL` in `.env` — no code change needed.
