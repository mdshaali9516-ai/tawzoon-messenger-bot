import re
# ============================================================
#  TawZoon Messenger Bot (NEW, 14 Dec 2026)
#  Page: TawZoon, Page ID 370627092795447
#
#  A customer writes to the Page. The bot understands the
#  message first (intent), then replies in Bangla only —
#  the name TawZoon always in English letters.
#
#  HOW A REPLY IS CHOSEN:
#    1. Known intent (greeting, kaj/reseller, moderator,
#       salary confusion, registration/download help,
#       reference, team, product/price, emergency)
#       -> built-in human Bangla reply (faq.py), links
#          always correct, no hashtags.
#    2. Screenshot or unknown/complex message
#       -> AI chain (ai.py): multiple Gemini keys, Groq,
#          OpenRouter, any custom provider — 6-7+ slots,
#          first good Bangla reply wins.
#    3. Every AI slot failed -> faq.py fallback reply.
#  A reply therefore NEVER fails. Exactly one reply per
#  customer message.
#
#  SECRETS (env vars only, Sha Ali pastes them himself):
#    VERIFY_TOKEN, PAGE_ACCESS_TOKEN, APP_SECRET (optional)
#    AI keys: see ai.py / .env.example. Never hardcode,
#    never send in chat/screenshot.
#
#  RUN: pip install -r requirements.txt && python bot.py
#  DEPLOY: see README.md (GitHub -> Railway -> webhook).
# ============================================================

import hashlib
import hmac
import os
import sys
from collections import deque

import requests
from dotenv import load_dotenv
from flask import Flask, request

from ai import get_ai_reply
from faq import detect_intent, intent_reply, faq_reply, LINKS_BLOCK

load_dotenv()

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN", "")
APP_SECRET = os.getenv("APP_SECRET", "")
PORT = int(os.getenv("PORT", "5000"))

PAGE_ID = "370627092795447"  # TawZoon Page ("Marketplace" is only a nickname)
SEND_API_URL = "https://graph.facebook.com/v21.0/me/messages"

# Meta sometimes sends the same message twice — remember the
# last 500 message IDs so a customer never gets two replies.
SEEN_MESSAGE_IDS = deque(maxlen=500)
# Customers who asked for a human: bot stops replying to them
# so Sha Ali / support team can take over that chat.
HUMAN_PAUSED = {}  # sender -> expiry time
import time as _time
LINKS_SENT = set()


def already_seen(mid):
    if mid in SEEN_MESSAGE_IDS:
        return True
    SEEN_MESSAGE_IDS.append(mid)
    return False


app = Flask(__name__)


@app.route("/", methods=["GET"])
def home():
    return "TawZoon Messenger Bot is running!", 200


@app.route("/webhook", methods=["GET"])
def verify_webhook():
    """Meta checks the webhook URL once at setup."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")
    if mode == "subscribe" and VERIFY_TOKEN and token == VERIFY_TOKEN:
        print("Webhook verified by Meta.")
        return challenge, 200
    print("Webhook verification failed (wrong token).")
    return "Verification token mismatch", 403


def signature_is_valid(payload):
    """Check Meta's X-Hub-Signature-256 if APP_SECRET is set."""
    if not APP_SECRET:
        return True
    header = request.headers.get("X-Hub-Signature-256", "")
    if not header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode("utf-8"), payload,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


@app.route("/webhook", methods=["POST"])
def receive_webhook():
    payload = request.get_data()
    if not signature_is_valid(payload):
        print("Bad signature — ignored (not from Meta).")
        return "Invalid signature", 403
    data = request.get_json(silent=True) or {}
    if data.get("object") != "page":
        return "OK", 200
    for entry in data.get("entry", []):
        for event in entry.get("messaging", []):
            handle_event(event)
    return "OK", 200  # answer fast or Meta resends


def extract_image_url(message):
    """First image/screenshot attachment URL, or None."""
    for attachment in message.get("attachments") or []:
        if attachment.get("type") == "image":
            url = (attachment.get("payload") or {}).get("url")
            if url:
                return url
    return None


def handle_event(event):
    message = event.get("message")
    if not message:
        return
    if message.get("is_echo"):
        if str(message.get("app_id"))=="1699271991830346": return
        # Owner/Page replied manually -> pause bot in that chat
        rid = event.get("recipient", {}).get("id")
        if rid and rid != PAGE_ID:
            HUMAN_PAUSED[rid]=_time.time()+60 if "bot off" not in (message.get("text") or "").lower() else _time.time()+60
            if "bot on" in (message.get("text") or "").lower(): HUMAN_PAUSED.pop(rid,None); print("Owner took over chat — bot paused there.")
        return
    sender_id = event.get("sender", {}).get("id")
    if not sender_id or sender_id == PAGE_ID:
        return
    mid = message.get("mid")
    if mid and already_seen(mid):
        return

    if HUMAN_PAUSED.get(sender_id,0) > _time.time():
        print("Owner/human chat — bot silent 5 min.")
        return
    text = (message.get("text") or "").strip()
    image_url = extract_image_url(message)
    if not text and not image_url:
        # Sticker / voice note / etc. — ask them to write it.
        send_message(sender_id,
                     "আপনার মেসেজটি পেয়েছি। 😊 আপনি কি জানতে চাচ্ছেন "
                     "একটু লিখে পাঠাবেন? তাহলে বুঝিয়ে দিতে পারব।")
        return

    send_typing(sender_id)
    name = customer_name(sender_id)
    reply = build_reply(text, image_url=image_url, customer_name=name)
    _intent=detect_intent(text, has_image=bool(image_url))
    if _intent in ("product_buy","screenshot") and "01337176925" not in reply:
        reply=reply.rstrip()+" হোয়াটসঅ্যাপ: 01337176925"
    if _intent in ("kaj_reseller","registration_help","download_help"):
        reply=re.sub(r"https?://\S+","",reply)
        reply=re.sub(r"\n*প্রথমে অ্যাপ.*","",reply,flags=re.S).strip()+"\n\n"+LINKS_BLOCK; LINKS_SENT.add(sender_id)
    if _intent in ("unknown","screenshot"):
        import re as _r2; reply=_r2.sub(r"\s*(এখানে|লিংক)?:?\s*$","।",_r2.sub(r"https?://\S+","",reply).strip())
    if "tawzoon.ai.studio/download" in reply: LINKS_SENT.add(sender_id)
    _low=text.lower()
    if "pai nai" in _low or "পাই নাই" in text:
        reply="দুঃখিত, আবার পাঠিয়ে দিচ্ছি।\n\n"+LINKS_BLOCK
    elif "product kinbo" in _low or "প্রোডাক্ট কিনব" in text:
        reply="আপনি কোন প্রোডাক্টটা নিতে চান বলুন। স্যার, এই নাম্বারে কথা বলুন, আপনার প্রোডাক্টটা দ্রুত ডেলিভারি হয়ে যাবে: 01337176925"
    elif "malik" in _low or "মালিক কে" in text:
        reply="TawZoon অ্যাপের মালিক শাহ আলী।"
    elif "customer" in _low or "কাস্টমার" in text or "তথ্য" in text:
        reply="কাস্টমারের কাছ থেকে এই তথ্যগুলো নিন:\n\nনাম:\nমোবাইল নাম্বার:\nজেলা:\nথানা/উপজেলা:\nগ্রাম/এলাকা:\nবাসা/হোল্ডিং:\nপ্রোডাক্টের নাম:\nপরিমাণ:"
    elif "order" in _low or "অর্ডার" in text:
        reply="অ্যাপের ভিতরে যান, ড্যাশবোর্ডে রিসেলিং ভিডিও আছে, দেখে নিতে পারেন। প্রোডাক্টের উপরে ক্লিক করে অর্ডার করতে পারবেন, প্রসেসটা খুবই সহজ, দেখলেই বুঝতে পারবেন।"
    elif "moderator" in _low or "মডারেটর" in text:
        reply="আপাতত মডারেটর লাগতেছে না, তবে লাগলে অবশ্যই আপনাকে জানাবো। এখন রিসেলার হিসেবে কাজ করতে চাইলে এই ফর্মগুলো পূরণ করুন।\n\n"+LINKS_BLOCK
    elif "assalamu" in _low or "salam" in _low or "আসসালামু" in text or "সালাম" in text:
        reply="ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। কেমন আছেন? TawZoon নিয়ে কি জানতে চান?"
    reply = add_respect(reply, name)
    send_message(sender_id, reply)
    if detect_intent(text, has_image=bool(image_url)) == "human_handoff":
        HUMAN_PAUSED[sender_id]=_time.time()+60
        print("Human requested — bot paused for this chat.")


FEMALE_HINTS = ("fatema","ayesha","rahima","nasrin","sharmin","sumaiya","sadia","priya","rina","mina","akhi","achin","pakhi","mim","tania","farhana","shirin","ruma","nipa","sultana","begum","khatun","akter","islam raisa","hafsa","maliha","sanjida","nova","khushi","hadia","afrina","taskiya","mostofa srabon","alisa","rahman")
def customer_name(sender_id):
    try:
        r = requests.get(f"https://graph.facebook.com/v21.0/{sender_id}", params={"fields":"first_name,last_name","access_token":PAGE_ACCESS_TOKEN}, timeout=8)
        if r.status_code==200:
            d=r.json(); return ((d.get("first_name") or "")+" "+(d.get("last_name") or "")).strip()
    except Exception: pass
    return ""
def add_respect(reply, name):
    reply=re.sub(r"শাহ আলী,?\s*","",reply); reply=re.sub(r"Ша Али!?\s*","",reply); reply=re.sub(r"আসসালাম[ুุ] আলাইকুম[!।,]?\s*","",reply)
    reply=re.sub(r"ওয়ালাইকুম আসসালাম[!।,]?\s*","",reply)
    reply=re.sub(r"^(হ্যালো\s*)?(স্যার|ম্যাম)[!।,]?\s*","",reply.strip())
    reply=re.sub(r"([\u0980-\u09FF]+\s+){1,2}(স্যার|ম্যাম)","",reply)
    reply=re.sub(r"\s+স্যার(?=[।!?,])","",reply)
    title = "ম্যাম" if any(h in (name or "").lower() for h in FEMALE_HINTS) else "স্যার"
    # short: keep first 2 sentences before link block
    parts=reply.split("\n\nপ্রথমে অ্যাপটা")
    body=parts[0].strip()
    sents=re.split(r"(?<=[।!?])\s+",body)
    body=" ".join(sents[:2]).strip()
    reply=body+(("\n\nপ্রথমে অ্যাপটা"+parts[1]) if len(parts)>1 else "")
    reply=re.sub(r",\s*([?!।])",r"\1",reply); reply=re.sub(r"\s+([?!।])",r"\1",reply)
    reply=re.sub(r"^[\s,।!]+","",reply)
    return f"হ্যালো {title}, " + reply

def build_reply(text, image_url=None, customer_name=""):
    """Understand first, then reply. Always returns Bangla text."""
    intent = detect_intent(text, has_image=bool(image_url))

    # Screenshot or unknown: let the AI look at it / work it out.
    if intent not in ("human_handoff",):
        reply, provider = get_ai_reply(text, image_url=image_url, customer_name=customer_name)
        if reply:
            print(f"Answered by {provider} (intent={intent}).")
            return reply
        print(f"AI unavailable, FAQ fallback (intent={intent}).")
        return intent_reply(intent) if intent!="unknown" else faq_reply(text, has_image=bool(image_url))

    # Known intent: built-in human reply, links always right.
    print(f"Answered by intent rules (intent={intent}).")
    return intent_reply(intent)


def send_typing(recipient_id):
    if not PAGE_ACCESS_TOKEN:
        return
    try:
        requests.post(
            SEND_API_URL,
            params={"access_token": PAGE_ACCESS_TOKEN},
            json={"recipient": {"id": recipient_id},
                  "sender_action": "typing_on"},
            timeout=10,
        )
    except requests.RequestException:
        pass  # typing indicator is cosmetic — never block the reply


def send_message(recipient_id, text):
    if not PAGE_ACCESS_TOKEN:
        print("PAGE_ACCESS_TOKEN not set — cannot send reply.")
        return False
    try:
        response = requests.post(
            SEND_API_URL,
            params={"access_token": PAGE_ACCESS_TOKEN},
            json={"recipient": {"id": recipient_id},
                  "message": {"text": text}},
            timeout=15,
        )
    except requests.RequestException as error:
        print(f"Could not reach Meta to send reply: {error}")
        return False
    if response.status_code == 200:
        return True
    print(f"Meta refused reply ({response.status_code}): {response.text}")
    return False


if __name__ == "__main__":
    if not VERIFY_TOKEN or not PAGE_ACCESS_TOKEN:
        print("ERROR: VERIFY_TOKEN and PAGE_ACCESS_TOKEN must be set "
              "(see .env.example / README.md). Sha Ali pastes them himself.")
        sys.exit(1)
    print("TawZoon Messenger Bot starting...")
    print(f"   Page ID: {PAGE_ID}")
    app.run(host="0.0.0.0", port=PORT)
