# ============================================================
#  TawZoon Messenger Bot — AI helper for the TawZoon
#  Facebook Page (TawZoon, Page ID 370627092795447)
#
#  WHAT IT DOES:
#    A customer writes to the TawZoon Page on Messenger.
#    This bot reads the message, asks the AI for a reply,
#    and sends the reply back — always in Bangla.
#
#  HOW TO RUN:
#    1. Copy .env.example to a file named .env
#    2. Put your secrets in .env (see .env.example).
#       NEVER share the tokens with anyone, and never put
#       them in this file, in a screenshot, or in a chat.
#    3. pip install -r requirements.txt
#    4. python bot.py
#
#  HOW IT ANSWERS (failover chain — 5 levels, read top to bottom):
#    1. Primary AI (Google Gemini, free tier)
#    2. Backup AI #1 (Groq, free tier)
#    3. Backup AI #2 (OpenRouter free models)
#    4. Built-in Bangla FAQ (see faq.py, no AI needed)
#    5. Hand off to Sha Ali, the human owner
#  The bot tries each level in order and uses the first one
#  that works. It sends EXACTLY ONE reply per customer message,
#  and the reply is ALWAYS in Bangla — never in English.
#
#  SETUP ON META (Sha Ali does this himself, see README.md):
#    developers.facebook.com -> create an app -> add the
#    Messenger product -> connect the TawZoon Page -> copy
#    the Page access token into .env (or Railway Variables)
#    -> set the webhook URL + verify token -> subscribe
#    the Page to messages.
# ============================================================

import hashlib
import hmac
import os
import sys
from collections import deque

import requests
from dotenv import load_dotenv
from flask import Flask, request

# Our own modules (same folder)
from ai import get_ai_reply          # the AI layer (Gemini first, fallback second)
from faq import faq_reply, HANDOFF_REPLY  # built-in Bangla FAQ + handoff text

# ---------- Load secrets from the .env file ----------
load_dotenv()

# The token YOU choose for the webhook. Meta sends it back when
# it checks your webhook URL — it must match exactly.
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")

# The Page access token from Meta (Sha Ali pastes this himself).
# The bot uses it to send replies through the Messenger Send API.
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN")

# Optional but recommended: your Meta app secret. If it is set,
# every incoming message is checked against it, so only real
# Meta requests are accepted. Leave it empty to skip the check.
APP_SECRET = os.getenv("APP_SECRET", "")

# Port for the web server (Railway sets PORT for you).
PORT = int(os.getenv("PORT", "5000"))

if not VERIFY_TOKEN:
    print("ERROR: VERIFY_TOKEN not set.")
    print("Create a file named .env next to bot.py and add this line:")
    print("    VERIFY_TOKEN=pick_a_random_secret_word")
    print("You can copy .env.example to .env and edit it.")
    sys.exit(1)

if not PAGE_ACCESS_TOKEN:
    print("ERROR: PAGE_ACCESS_TOKEN not set.")
    print("Create a file named .env next to bot.py and add this line:")
    print("    PAGE_ACCESS_TOKEN=your_page_access_token_here")
    print("You can copy .env.example to .env and edit it.")
    sys.exit(1)

# ============================================================
#  CONFIG — the business facts. Change them here and the
#  bot's answers change too. Keep the phone number and the
#  app link exactly as they are — the bot must never give
#  out any other number, and never give a Google Form link.
# ============================================================
PAGE_ID = "370627092795447"           # TawZoon Facebook Page (connected to the Meta app 10 Dec 2026; "Marketplace" is only a nickname)
SHOP_WEBSITE = "https://tawzoon.ai.studio/"
SHOP_EMAIL = "tawzoonbd@gmail.com"
HELP_PHONE = "01722-439516"          # Sha Ali's main number — the ONLY number the bot gives

# Meta's Messenger Send API (v18.0). The reply goes here.
SEND_API_URL = "https://graph.facebook.com/v18.0/me/messages"

# ============================================================
#  ANTI-DOUBLE-REPLY — Meta sometimes sends the same
#  message twice. We remember the last 500 message IDs
#  (mids) and ignore repeats, so a customer never gets
#  two replies to one message.
# ============================================================
SEEN_MESSAGE_IDS = deque(maxlen=500)


def already_seen(mid):
    """True if we already answered this message ID."""
    if mid in SEEN_MESSAGE_IDS:
        return True
    SEEN_MESSAGE_IDS.append(mid)
    return False


# ============================================================
#  WEB SERVER
# ============================================================
app = Flask(__name__)


@app.route("/", methods=["GET"])
def home():
    """Health check — open the bot's URL in a browser to see this."""
    return "✅ TawZoon Messenger Bot is running!", 200


@app.route("/webhook", methods=["GET"])
def verify_webhook():
    """Meta checks the webhook URL once when you set it up.

    Meta sends: ?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...
    We only answer the challenge if the token matches ours.
    """
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        print("✅ Webhook verified by Meta.")
        return challenge, 200

    print("❌ Webhook verification failed (wrong token).")
    return "Verification token mismatch", 403


def signature_is_valid(payload):
    """Check Meta's X-Hub-Signature-256 header with the app secret.

    Returns True when APP_SECRET is empty (check skipped) or when
    the signature matches. Returns False on a mismatch.
    """
    if not APP_SECRET:
        return True  # no secret set — accept the request

    header = request.headers.get("X-Hub-Signature-256", "")
    if not header.startswith("sha256="):
        return False
    their_signature = header[7:]

    # HMAC-SHA256 of the raw request body, using the app secret
    expected = hmac.new(
        APP_SECRET.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, their_signature)


@app.route("/webhook", methods=["POST"])
def receive_webhook():
    """Meta sends every Page message here. We answer each one once."""
    payload = request.get_data()

    if not signature_is_valid(payload):
        print("❌ Bad signature — ignored (not from Meta).")
        return "Invalid signature", 403

    data = request.get_json(silent=True) or {}

    # Only Page events matter to us
    if data.get("object") != "page":
        return "OK", 200

    for entry in data.get("entry", []):
        for event in entry.get("messaging", []):
            handle_event(event)

    # Always answer 200 quickly, or Meta will resend the event
    return "OK", 200


# ============================================================
#  MESSAGE HANDLING — one customer message -> one reply
# ============================================================
def handle_event(event):
    """Pick out a real customer text message and answer it."""
    message = event.get("message")
    if not message:
        return  # not a message (e.g. a delivery receipt) — ignore it

    if message.get("is_echo"):
        return  # our own sent message coming back — ignore it

    sender_id = event.get("sender", {}).get("id")
    if not sender_id or sender_id == PAGE_ID:
        return  # no sender, or a message from the Page itself

    mid = message.get("mid")
    if mid and already_seen(mid):
        print(f"Skipping duplicate message {mid}")
        return  # Meta sent it twice — we already answered it

    text = (message.get("text") or "").strip()

    if not text:
        # Photo, sticker, voice note... ask them to write it in words.
        reply = (
            "আপনার মেসেজটি পেয়েছি। দয়া করে আপনার প্রশ্নটি লিখে পাঠান, "
            "তাহলে আমি সাহায্য করতে পারব। সাহায্যের জন্য কল করুন: 01722-439516।"
        )
        send_message(sender_id, reply)
        return

    reply = build_reply(text)
    send_message(sender_id, reply)


def build_reply(text):
    """The failover chain — 5 levels, first answer that works wins.

    1. Primary AI (Gemini) -> 2. Backup AI #1 (Groq)
    -> 3. Backup AI #2 (OpenRouter) -> 4. Built-in FAQ
    -> 5. Hand off to Sha Ali. Only ONE reply is ever returned.
    """
    # 1 + 2 + 3. Ask the AI layer (it tries Gemini, then Groq,
    # then OpenRouter, and returns None if all three fail or hit
    # their limit).
    reply, provider = get_ai_reply(text)
    if reply:
        print(f"Answered by {provider}.")
        return reply

    # 3. Built-in Bangla FAQ — no internet AI needed.
    reply = faq_reply(text)
    if reply:
        print("Answered by built-in FAQ.")
        return reply

    # 4. Nothing fit — hand off to the human owner, do not guess.
    print("No answer found — handing off to Sha Ali.")
    return HANDOFF_REPLY


# ============================================================
#  SENDING — one reply through the Messenger Send API
# ============================================================
def send_message(recipient_id, text):
    """Send one text message to a customer. Returns True on success."""
    try:
        response = requests.post(
            SEND_API_URL,
            params={"access_token": PAGE_ACCESS_TOKEN},
            json={
                "recipient": {"id": recipient_id},
                "message": {"text": text},
            },
            timeout=15,
        )
    except requests.RequestException as error:
        print(f"❌ Could not reach Meta to send the reply: {error}")
        return False

    if response.status_code == 200:
        return True

    # Log the error so Sha Ali can see what went wrong.
    # (Common cause: the Page access token expired — make a new one.)
    print(f"❌ Meta refused the reply ({response.status_code}): {response.text}")
    return False


# ============================================================
#  START THE SERVER
# ============================================================
if __name__ == "__main__":
    print("🤖 TawZoon Messenger Bot starting...")
    print(f"   Page ID: {PAGE_ID}")
    print(f"   Website: {SHOP_WEBSITE}")
    print(f"   Help number: {HELP_PHONE}")
    app.run(host="0.0.0.0", port=PORT)
