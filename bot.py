# ============================================================
#  TawZoon Messenger Bot — updated 15 Dec 2026 mirroring
#  WhatsApp bot behaviour. Page ID 370627092795447.
#  Difference: Messenger gives WhatsApp number ONLY when
#  asked, genuine emergency, or human handoff — never
#  first/easily, never for picture/exact product (20 Dec).
# ============================================================
import hashlib, hmac, os, re, sys, tempfile, threading, time
from collections import deque
import requests
from dotenv import load_dotenv
from flask import Flask, request
from ai import (get_ai_reply, extract_screenshot_product_info,
                classify_clear_nonproduct_picture, transcribe_audio,
                DELIVERY_CHARGE_REPLY, DELIVERY_COD_REPLY,
                COD_REPLY, _delivery_charge_ask,
                _delivery_charge_complete, _cod_ask,
                _cod_complete, _total_ask, _total_complete,
                _total_reply)
from product_search import (EXACT_NOT_FOUND_REPLY,
    FALLBACK_REPLY as PRODUCT_FALLBACK, INVALID_SKU_REPLY,
    extract_sku, format_product_reply, is_likely_product_query,
    normalize, search_live_product, search_live_product_result,
    visual_search_live, fetch_catalog, warm_catalog_async)
from faq import detect_intent, intent_reply, LINKS_BLOCK, HANDOFF_REPLY
load_dotenv()
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN", "")
APP_SECRET = os.getenv("APP_SECRET", "")
PORT = int(os.getenv("PORT", "5000"))
PAGE_ID = "370627092795447"
# This bot's own Meta app ("TawZoon Messenger Bot"). Echoes
# carrying THIS app_id are the bot's own replies. Manual
# replies from Messenger / Meta Business Suite also arrive
# as echoes WITH an app_id (a different one) — those are
# team manual replies and must pause the bot (22 Dec fix:
# previously ANY app_id echo was skipped, so manual replies
# never paused). Override via BOT_APP_ID(S) env if needed.
BOT_APP_IDS = {a.strip() for a in (
    os.getenv("BOT_APP_IDS") or os.getenv("BOT_APP_ID")
    or "1699271991830346").split(",") if a.strip()}
SEND_API_URL = "https://graph.facebook.com/v21.0/me/messages"
WHATSAPP_NUMBER = "01337176925"
# Sha Ali 20 Dec 21:40 (supersedes 21:32): number ONLY when
# customer asks for it, genuine emergency, or human handoff.
# Never first reply, never picture/exact product, never AI-down
# or voice-fail. WhatsApp customer bot itself stays OFF.
EMERGENCY_LINE = ("জরুরি দরকার হলে হোয়াটসঅ্যাপে যোগাযোগ "
                  "করুন: " + WHATSAPP_NUMBER)
EMERGENCY_SENT = set()
EMERGENCY_FILE = os.getenv("EMERGENCY_SENT_FILE", os.path.join(
    tempfile.gettempdir(), "tawzoon-messenger-emergency.txt"))
def _load_emergency_sent():
    try:
        with open(EMERGENCY_FILE, encoding="utf-8") as fh:
            for ln in fh:
                if ln.strip(): EMERGENCY_SENT.add(ln.strip())
    except OSError: pass
def _mark_emergency_sent(sender):
    if sender in EMERGENCY_SENT: return
    EMERGENCY_SENT.add(sender)
    try:
        with open(EMERGENCY_FILE, "a", encoding="utf-8") as fh:
            fh.write(str(sender) + chr(10))
    except OSError: pass
def _with_emergency(sender, reply, force=False):
    reply = (reply or "").strip()
    if not reply: return reply
    if WHATSAPP_NUMBER in reply:
        _mark_emergency_sent(sender); return reply
    if force:
        _mark_emergency_sent(sender)
        return reply + "\n" + EMERGENCY_LINE
    return reply
_NUMBER_ASKED = (
    "whatsapp number", "whatsapp er number", "হোয়াটসঅ্যাপ নাম্বার",
    "হোয়াটসঅ্যাপ নম্বর", "whatsapp e kotha", "হোয়াটসঅ্যাপে কথা",
    "contact number", "phone number", "mobile number",
    "number den", "number din", "number dao", "number ta den",
    "number ta din", "namber den", "নাম্বার দেন", "নাম্বার দিন",
    "নাম্বার দাও", "নাম্বারটা দেন", "নম্বর দেন", "নম্বর দিন",
    "যোগাযোগের নাম্বার", "যোগাযোগের নম্বর", "number lagbe",
    "নাম্বার লাগবে", "whatsapp ache", "হোয়াটসঅ্যাপ আছে")
_EMERGENCY_ASKED = ("জরুরি", "urgent", "emergency", "অভিযোগ",
                    "complaint", "প্রতারণা", "fraud")
def _number_allowed(text, intent=""):
    """Number only emergency/asked/human — picture, exact
    product, generic buy/price and first replies: NO number."""
    if intent in ("contact_number", "emergency", "human_handoff"):
        return True
    low = (text or "").lower()
    return any(w in low for w in _NUMBER_ASKED + _EMERGENCY_ASKED)
_REPLY_STATE = threading.local()
def _send_reply(sender, reply, force_emergency=False):
    ok = send_message(sender, _with_emergency(
        sender, reply, force=force_emergency))
    if ok: _REPLY_STATE.sent = True
    return ok
# Pause rule (Sha Ali 16 Dec): Messenger human handoff has
# NO pause at all (and no wait/30-min wording; WhatsApp only)
# — admin + WhatsApp number, then next message replies
# normally. ONLY team manual reply/typing pauses AI, 15 min
# after the last manual echo. Per chat; other chats continue.
ANNOYANCE_WINDOW_SECONDS = 600
ANNOYANCE_EVENTS = {}
def _pause_seconds(env_name, default):
    raw=(os.getenv(env_name) or "").strip()
    if not raw: return default
    try: seconds=int(float(raw))
    except (TypeError,ValueError): return default
    return min(seconds,24*60*60) if seconds>0 else default
def manual_pause_seconds(): return _pause_seconds("MANUAL_PAUSE_SECONDS",900)
MANUAL_PAUSE_SECONDS=manual_pause_seconds()
# Stale webhook replay guard (Messenger event timestamp ms):
# ignore customer events older than 10 min entirely.
STALE_MESSAGE_SECONDS_DEFAULT=1800
def stale_message_seconds():
    raw=(os.getenv("STALE_MESSAGE_SECONDS") or "").strip()
    if not raw: return STALE_MESSAGE_SECONDS_DEFAULT
    try: seconds=int(float(raw))
    except (TypeError,ValueError): return STALE_MESSAGE_SECONDS_DEFAULT
    return min(seconds,24*60*60) if seconds>0 else STALE_MESSAGE_SECONDS_DEFAULT
def _is_stale_event(event, now=None):
    try: ts=float((event or {}).get("timestamp"))/1000.0
    except (TypeError,ValueError): return False
    return ts>0 and (now or time.time())-ts>stale_message_seconds()
_SEEN_SET=set()
SEEN_IDS_FILE=os.getenv("SEEN_MESSAGE_IDS_FILE",os.path.join(tempfile.gettempdir(),"tawzoon-messenger-seen-ids.txt"))
def _load_seen_ids():
    try:
        with open(SEEN_IDS_FILE,encoding="utf-8") as fh:
            ids=[ln.strip() for ln in fh if ln.strip()]
    except OSError: return
    for mid in ids[-5000:]:
        SEEN_MESSAGE_IDS.append(mid); _SEEN_SET.add(mid)
SEEN_MESSAGE_IDS = deque(maxlen=5000)
HUMAN_PAUSED = {}
LINKS_SENT = set()
RECENT_IMAGES = {}
_IMAGE_STATES = {}  # sender -> {mid: state}; latest also in RECENT_IMAGES
_IMAGE_SEQ = [0]
_STATE_LOCK = threading.Lock()
RECENT_IMAGE_TTL = 600
# Caption text may precede the image event by >40s live (round 3
# doubles: text timed out, claimed the PREVIOUS answered picture,
# image then replied again). Wait long enough for the pair image.
FOLLOWUP_WAIT_SECONDS = 45
RECENT_TRIGGERS = {}
IMAGE_DEDUPE_TTL = 120
TEXT_DEDUPE_TTL = 10
RECENT_PRODUCT_REPLIES = {}
PRODUCT_REPLY_DEDUPE_TTL = 120
_SENDER_LOCKS = {}
_SENDER_LOCKS_GUARD = threading.Lock()
app = Flask(__name__)
_load_seen_ids()
_load_emergency_sent()

def already_seen(mid):
    if not mid: return False
    mid=str(mid)
    with _STATE_LOCK:
        if mid in _SEEN_SET: return True
        if len(SEEN_MESSAGE_IDS)==SEEN_MESSAGE_IDS.maxlen:
            _SEEN_SET.discard(SEEN_MESSAGE_IDS[0])
        SEEN_MESSAGE_IDS.append(mid); _SEEN_SET.add(mid)
        try:
            with open(SEEN_IDS_FILE,"a",encoding="utf-8") as fh: fh.write(mid+chr(10))
        except OSError: pass
    return False
    with _STATE_LOCK:
        if mid in SEEN_MESSAGE_IDS: return True
        SEEN_MESSAGE_IDS.append(mid); return False


def _claim_image(state, by):
    """Atomically claim one picture for exactly one handler.
    Only the claimer searches/sends; every other handler for the
    same image+caption pair suppresses, whatever SKU it would
    have found. An answered picture can never be re-claimed."""
    with _STATE_LOCK:
        if state.get("state") != "pending":
            return False
        state["state"] = "claimed"; state["claimed_by"] = by
        return True

@app.route("/", methods=["GET"])
def home(): return "TawZoon Messenger Bot is running!", 200

@app.route("/webhook", methods=["GET"])
def verify_webhook():
    mode=request.args.get("hub.mode"); token=request.args.get("hub.verify_token"); challenge=request.args.get("hub.challenge")
    if mode=="subscribe" and VERIFY_TOKEN and token==VERIFY_TOKEN: return challenge,200
    return "Verification token mismatch",403

def signature_is_valid(payload):
    if not APP_SECRET: return True
    header=request.headers.get("X-Hub-Signature-256","")
    if not header.startswith("sha256="): return False
    expected=hmac.new(APP_SECRET.encode(),payload,hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected,header[7:])

@app.route("/webhook", methods=["POST"])
def receive_webhook():
    payload=request.get_data()
    if not signature_is_valid(payload): return "Invalid signature",403
    data=request.get_json(silent=True) or {}
    if data.get("object")!="page": return "OK",200
    for entry in data.get("entry",[]):
        for event in entry.get("messaging",[]): handle_event(event)
    return "OK",200

_AUDIO_EXTS=(".ogg",".oga",".opus",".mp3",".m4a",".mp4",".wav",
             ".amr",".aac",".flac")
def _is_audio_url(url):
    path=(url or "").split("?")[0].lower()
    return path.endswith(_AUDIO_EXTS)
def extract_image_url(message):
    for a in message.get("attachments") or []:
        url=(a.get("payload") or {}).get("url")
        if url and a.get("type") in ("image","file","sticker",None) \
                and not _is_audio_url(url):
            return url
    return None
def extract_audio_url(message):
    for a in message.get("attachments") or []:
        url=(a.get("payload") or {}).get("url")
        if url and (a.get("type")=="audio"
                    or (a.get("type")=="file" and _is_audio_url(url))):
            return url
    return None

def fetch_image_bytes(url):
    if not url: return None,None
    for timeout in (8,5):
        try:
            r=requests.get(url,timeout=timeout)
            if r.status_code==200 and r.content:
                return r.content, r.headers.get("Content-Type","image/jpeg").split(";")[0]
        except requests.RequestException: pass
    return None,None

_IMAGE_FOLLOWUP = re.compile(
    r"^\s*(ata|eta|eita|oita|oi\s*ta|product\s*ta|এটা|এইটা|ওইটা|ওটা|প্রোডাক্টটা)?\s*"
    r"(ki\s*)?(ase|ache|ace|available|আছে|আসে)?\s*(ki)?\s*"
    r"(nibo|kinbo|kinte\s*chai|nite\s*chai|dam|price|link|নিবো|কিনবো|দাম|লিংক)?\s*[?.!]*\s*$",
    re.IGNORECASE)


def is_image_followup(text):
    """Short follow-up referring to the picture just sent:
    'ata ase', 'eta ache?', 'এটা আছে', 'eta nibo', 'dam koto'."""
    t = (text or "").strip().lower()
    if not t or len(t) > 40:
        return False
    if "dam koto" in t or "দাম কত" in t:
        # "hoodie kinte chai dam koto" names the product — that
        # is a category price ask, not a picture follow-up.
        if any(w in t for w in ("hoodie","হুডি","jacket","জ্যাকেট",
                "shirt","শার্ট","pant","প্যান্ট","panjabi","পাঞ্জাবি",
                "shoes","জুতা","saree","শাড়ি","watch","ঘড়ি",
                "bag","ব্যাগ","product","প্রোডাক্ট")):
            return False
        return True
    if any(w in t for w in ("এটা কি নাই","এটা আছে নি","আছে নি","কি নাই","ache ni","ase ni","ki nai","বলছি এ","eta ki nai")):
        return True
    m = _IMAGE_FOLLOWUP.match(t)
    # Must contain a demonstrative or an availability word —
    # a bare "nibo"/"link" alone is not a picture follow-up.
    return bool(m and (m.group(1) or m.group(3)))


_AVAIL_WORDS=("ache ni","ase ni","ache ki","ase ki","ki nai","ache?","ase?","available","stock ache","stock ase","আছে নি","আসে নি","কি নাই","আছে কি","স্টক আছে","পাওয়া যাবে","pawa jabe")
def is_availability_question(text):
    t=(text or "").strip().lower()
    return bool(t) and (is_image_followup(t) or any(w in t for w in _AVAIL_WORDS))
def is_explicit_availability(text):
    t=(text or "").lower()
    return any(w in t for w in ("আছে নি","আসে নি","কি নাই","ache ni","ase ni","ki nai","বলছি এ"))
RECENT_AVAILABILITY={}
_AVAIL_CLAIM_LOCK=threading.Lock()
def _availability_duplicate(sender):
    # Atomic claim: live double reply 15 Dec ("product ta ache?"
    # got generic ack + correct ask). Claim BEFORE the followup
    # wait/sender lock so a concurrent duplicate webhook/retry
    # pair can only ever produce ONE reply.
    now=time.time()
    with _AVAIL_CLAIM_LOCK:
        if now-RECENT_AVAILABILITY.get(sender,0)<=45:
            return True
        RECENT_AVAILABILITY[sender]=now
        return False

RECENT_CONTEXT={}  # sender -> [(role,text,at)] last turns, 2h
# In-process "brain" summary per sender: topic / correction /
# last ask survive turn-trimming (a restart still loses it —
# no DB; the summary at least keeps the thread's point while
# the process lives, instead of only raw last lines).
TOPIC_MEMORY={}  # sender -> {topic, correction, last_ask, at}
_TOPIC_WORDS=(("product","প্রোডাক্ট","hoodie","হুডি","dam","দাম","price","ছবি","photo","sku"),
 ("order","অর্ডার","delivery","ডেলিভারি","ferot","ফেরত"),
 ("office","অফিস"),("balance","ব্যালেন্স","withdraw","টাকা","commission","কমিশন"),
 ("account","অ্যাকাউন্ট","register","login","download","অ্যাপ"),
 ("kaj","কাজ","resell","রিসেল","income","ইনকাম","team","টিম","reference","রেফারেন্স"))
_TOPIC_NAMES=("product/price","order/delivery","office","money/balance",
              "account/app","work/reselling")
def _remember(sender,role,text):
    if not sender or not str(text or "").strip(): return
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=7200]
    turns.append((role,str(text).strip()[:300],time.time()))
    RECENT_CONTEXT[sender]=turns[-20:]
    if role=="customer":
        low=str(text).lower()
        mem=TOPIC_MEMORY.get(sender) or {}
        for words,name in zip(_TOPIC_WORDS,_TOPIC_NAMES):
            if any(w in low for w in words):
                mem["topic"]=name; break
        if _is_correction(text):
            mem["correction"]=str(text).strip()[:200]
        mem["last_ask"]=str(text).strip()[:200]
        mem["at"]=time.time()
        TOPIC_MEMORY[sender]=mem
def _context_text(sender):
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=7200]
    lines=[]
    mem=TOPIC_MEMORY.get(sender) or {}
    if mem and time.time()-mem.get("at",0)<=7200:
        bits=[f"topic={mem['topic']}"] if mem.get("topic") else []
        if mem.get("correction"):
            bits.append(f"customer corrected us: {mem['correction']}")
        if bits:
            lines.append("memory summary (remember this, do not "
                         "re-ask it): " + "; ".join(bits))
    lines+=[f"{r}: {t}" for r,t,_ in turns[-12:]]
    img=RECENT_IMAGES.get(sender) or {}
    if img and time.time()-img.get("at",0)<=RECENT_IMAGE_TTL:
        lines.append("context: customer/business recently shared a product photo"
                     +(" (quoted/referenced)" if img.get("owner_sent") else "")
                     +(f" caption={img.get('caption')}" if img.get("caption") else ""))
    return "\n".join(lines)

def _is_duplicate_trigger(sender, kind, digest, ttl):
    now = time.time()
    for key in [k for k, exp in RECENT_TRIGGERS.items() if exp <= now]:
        del RECENT_TRIGGERS[key]
    key = (sender, kind, digest)
    if RECENT_TRIGGERS.get(key, 0) > now:
        return True
    RECENT_TRIGGERS[key] = now + ttl
    return False


def _sender_lock(sender):
    with _SENDER_LOCKS_GUARD:
        return _SENDER_LOCKS.setdefault(sender, threading.Lock())


def handle_event(event):
    message=event.get("message")
    if not message: return
    if message.get("is_echo"):
        _app_id=str(message.get("app_id") or "").strip()
        if _app_id and _app_id in BOT_APP_IDS:
            return  # bot's own echo, not a manual reply
        # No app_id, or another app's id (Messenger/Business
        # Suite manual reply): team manual -> pause 15 min.
        if _is_stale_event(event): return
        rid=str(event.get("recipient",{}).get("id") or "")
        if rid and rid!=PAGE_ID:
            if "bot on" in (message.get("text") or "").lower():
                HUMAN_PAUSED.pop(rid,None)
            else: HUMAN_PAUSED[rid]=time.time()+manual_pause_seconds()
        return
    if _is_stale_event(event): return
    sender=str(event.get("sender",{}).get("id") or "")
    if not sender or sender==PAGE_ID: return
    if already_seen(message.get("mid")): return  # webhook retry
    # Caption race (live 15 Dec doubles): the "ata ase" text event
    # can arrive long BEFORE the image event. Round 3: text waited
    # 20-40s, timed out, then claimed the PREVIOUS answered
    # picture (grid got the prior SKU-34375, then the grid image
    # replied SKU-34696; maroon/green doubles looked identical
    # because the previous picture was the same product).
    # Fix: the image handler atomically claims its own picture at
    # registration; a follow-up text only waits/suppresses, and
    # an answered picture is NEVER re-claimed by a follow-up.
    _url=extract_image_url(message)
    _claimed_state=None
    if _url:
        with _STATE_LOCK:
            _IMAGE_SEQ[0]+=1
            _st={"bytes":None,"mime":None,"url":_url,
                "caption":(message.get("text") or "").strip(),
                "at":time.time(),"answered_at":0,"seq":_IMAGE_SEQ[0],
                "mid":message.get("mid"),"state":"claimed",
                "claimed_by":message.get("mid")}
            _IMAGE_STATES.setdefault(sender,{})[message.get("mid")]=_st
            RECENT_IMAGES[sender]=_st
    elif is_image_followup((message.get("text") or "").strip()):
        # Wait (before the sender lock, so the image event can
        # register/claim/answer meanwhile) for the pair image.
        _start=time.time()
        while True:
            with _STATE_LOCK:
                _r=RECENT_IMAGES.get(sender)
            if _r and time.time()-_r.get("at",0)<=RECENT_IMAGE_TTL:
                if _r.get("state") in ("claimed","answered"):
                    # An image handler owns the one reply for this
                    # picture; if this text is the caption of a
                    # NEXT picture not yet arrived, that picture's
                    # handler will reply. Either way text must not
                    # search (round 3: it searched the stale one).
                    return
                if _claim_image(_r, message.get("mid")):
                    _claimed_state=_r; break
                return  # lost the claim race: other handler replies
            if time.time()-_start>=FOLLOWUP_WAIT_SECONDS:
                break  # no pair image: locked handler decides
            time.sleep(0.1)
    _REPLY_STATE.sent = False
    try:
        with _sender_lock(sender):
            _handle_locked(sender,message,_claimed_state)
    except Exception:
        import traceback; traceback.print_exc()
        if not getattr(_REPLY_STATE, "sent", False) \
                and not _manual_paused(sender):
            try:
                _send_reply(sender, "দুঃখিত, একটু সমস্যা "
                    "হয়েছে। আপনার কথাটা আবার লিখে পাঠাবেন? "
                    "ঠিক করে জানিয়ে দিচ্ছি।")
            except Exception:
                pass

def _handle_locked(sender,message,claimed_state=None):
    if _manual_paused(sender): return
    text=(message.get("text") or "").strip()
    _audio_url=extract_audio_url(message)
    if _audio_url and not text:
        _ab,_am=fetch_image_bytes(_audio_url)
        text=transcribe_audio(_ab,_am)
        print(f"Voice transcript: {text[:120]!r}",flush=True)
        if not text:
            _vf=_voice_fail_reply(sender)
            if _vf: _send_reply(sender,add_respect(_vf,customer_name(sender),sender=sender))
            return
        _voice_fail_reset(sender)
    image_url=extract_image_url(message)
    is_image=bool(image_url); image_bytes=image_mime=None
    recent_image_url=None
    _state=claimed_state
    if is_image:
        # Own state by mid: a newer picture registering meanwhile
        # must not overwrite this handler's claim/answered flags.
        with _STATE_LOCK:
            _state=(_IMAGE_STATES.get(sender) or {}).get(message.get("mid"))
            if _state is None:
                _IMAGE_SEQ[0]+=1
                _state={"bytes":None,"mime":None,"url":image_url,
                    "caption":text,"at":time.time(),"answered_at":0,
                    "seq":_IMAGE_SEQ[0],"mid":message.get("mid"),
                    "state":"pending","claimed_by":None}
                _IMAGE_STATES.setdefault(sender,{})[message.get("mid")]=_state
                RECENT_IMAGES[sender]=_state
        if _state.get("state")=="answered":
            return
        if _state.get("state")=="claimed" \
                and _state.get("claimed_by")!=message.get("mid"):
            return  # follow-up text claimed this picture; it replies
        _claim_image(_state, message.get("mid"))
        # A NEW screenshot (new mid) always gets a reply, even if
        # the same product/bytes were answered before.
        image_bytes,image_mime=fetch_image_bytes(image_url)
        _state["bytes"],_state["mime"]=image_bytes,image_mime
    elif is_image_followup(text):
        if _state is not None:
            # Claimed a pending pair picture in handle_event.
            is_image=True; image_bytes,image_mime=_state.get("bytes"),_state.get("mime")
            recent_image_url=_state.get("url")
            if not image_bytes:
                image_bytes,image_mime=fetch_image_bytes(recent_image_url)
                _state["bytes"],_state["mime"]=image_bytes,image_mime
        else:
            with _STATE_LOCK:
                recent=RECENT_IMAGES.get(sender)
            if recent and recent.get("state")=="pending" \
                    and time.time()-recent.get("at",0)<=RECENT_IMAGE_TTL \
                    and _claim_image(recent, message.get("mid")):
                _state=recent; is_image=True
                image_bytes,image_mime=recent.get("bytes"),recent.get("mime")
                recent_image_url=recent.get("url")
                if not image_bytes:
                    image_bytes,image_mime=fetch_image_bytes(recent_image_url)
                    recent["bytes"],recent["mime"]=image_bytes,image_mime
            elif recent and is_availability_question(text) and _availability_duplicate(sender):
                return  # repeated stock question: one reply only
            elif recent and recent.get("state") in ("claimed","answered") \
                    and time.time()-recent.get("answered_at",0)<=60 \
                    and not is_explicit_availability(text):
                return  # pair/previous picture already owns a reply;
                        # NEVER re-claim an answered picture (grid bug)
            elif recent and recent.get("state")=="claimed":
                return  # image handler still searching; it will reply
            elif recent and is_explicit_availability(text) \
                    and time.time()-recent.get("at",0)<=RECENT_IMAGE_TTL:
                _state=recent; is_image=True
                image_bytes,image_mime=recent.get("bytes"),recent.get("mime")
                recent_image_url=recent.get("url")
                if not image_bytes:
                    image_bytes,image_mime=fetch_image_bytes(recent_image_url)
                    recent["bytes"],recent["mime"]=image_bytes,image_mime
            # else: no picture at all / long-answered -> ask-photo below
    if text and not is_image:
        digest=hashlib.sha256(re.sub(r"\s+"," ",text.strip().lower()).encode()).hexdigest()
        if _is_duplicate_trigger(sender,"text",digest,TEXT_DEDUPE_TTL): return
    name=customer_name(sender)
    if not text and not is_image:
        _send_reply(sender,add_respect("আপনার মেসেজটি পেয়েছি। আপনি কি জানতে চাচ্ছেন একটু লিখে পাঠাবেন? তাহলে বুঝিয়ে দিতে পারব।",name,sender=sender)); return
    send_typing(sender)
    if is_image_followup(text) and not is_image:
        reply="ছবিটা এখনো পাই নাই। প্রোডাক্টের ছবিটা আবার পাঠাবেন? ছবি পেলেই নাম, কোড আর দাম জানিয়ে দিচ্ছি।"
        _send_reply(sender,add_respect(reply,name,sender=sender,context=_context_text(sender),customer_text=text)); return
    _ctx=_context_text(sender)
    _ht=_handoff_trigger(sender,text) if not is_image else None
    if _ht:
        _remember(sender,"customer",text)
        _reply=_human_handoff_reply(sender,_ht)
        _remember(sender,"business",_reply)
        _send_reply(sender,_reply,force_emergency=True); return
    try:
        _remember(sender,"customer",text or "[product photo]")
        reply=build_reply(text,has_image=is_image,image_bytes=image_bytes,image_mime=image_mime,context=_ctx)
    except Exception:
        # Claimer must always send the one reply; other handlers
        # have already suppressed themselves for this picture.
        reply=EXACT_NOT_FOUND_REPLY if is_image else _ai_down_fallback(_ctx)
    intent=detect_intent(text,has_image=is_image)
    if "tawzoon.ai.studio/download" in reply: LINKS_SENT.add(sender)
    low=text.lower()
    reply=_apply_overrides(text,reply,_ctx)
    # Number rule (Sha Ali 20 Dec 21:40): ONLY emergency /
    # asked / human handoff gets the number, and then it MUST
    # be given. Picture, exact product, generic buy/price,
    # first reply: NO number — strip it if AI/template pushed.
    _exact_product = "?product=SKU-" in reply
    _num_ok = _number_allowed(text, intent)
    if _num_ok and WHATSAPP_NUMBER not in reply:
        reply=reply.rstrip()+"\nহোয়াটসঅ্যাপে যোগাযোগ করুন: "+WHATSAPP_NUMBER
    elif WHATSAPP_NUMBER in reply and not _num_ok:
        reply="\n".join(ln for ln in reply.splitlines()
                        if WHATSAPP_NUMBER not in ln).strip()
    if intent in ("product_buy","product_price") and not _exact_product:
        # Generic buy/price ask: no site/product link push either.
        reply="\n".join(ln for ln in reply.splitlines()
                        if "tawzoon.ai.studio" not in ln).strip()
    if is_image and _state is not None:
        # Mark THIS picture answered, not whatever newer picture
        # may have registered while the search was running.
        with _STATE_LOCK:
            _state["state"]="answered"; _state["answered_at"]=time.time()
    reply=_final_guard(reply,customer_text=text,context=_ctx,name=name)
    _remember(sender,"business",reply)
    _force_em = _number_allowed(text, intent)
    if reply.startswith("ওয়ালাইকুমুস সালাম") or "whatsapp.com/channel" in reply:
        _send_reply(sender,reply,force_emergency=_force_em)
    else:
        _send_reply(sender,add_respect(reply,name,sender=sender,context=_ctx,customer_text=text),force_emergency=_force_em)


# --- Human handoff: no wait wording, NO pause (16 Dec) ---
# Customer says bot/automation er sathe kotha bolte chai na,
# human/admin/manush er sathe kotha chai, or is excessively
# annoyed -> one short admin + WhatsApp number reply, and the
# bot keeps replying normally to the next message. Only a
# team manual reply pauses AI (15 min). A single "faltu" is
# NOT enough (normal sorry reply).
_BOT_WORDS = ("bot", "automation", "automatic", "robot", "ai",
              "বট", "অটোমেশন", "অটোমেটিক", "রোবট", "এআই")
_BOT_REFUSAL = ("chai na", "chao na", "bolbo na", "bolte chai na",
                "kotha bolbo na", "kotha chai na", "bondho", "off",
                "tham", "stop", "dio na", "চাই না", "বলবো না",
                "বলতে চাই না", "কথা বলবো না", "বন্ধ", "থাম",
                "দিও না", "না")
_HUMAN_WORDS = ("human", "admin", "manush", "manusher", "agent",
                "representative", "malik", "owner", "মানুষ",
                "মানুষের", "অ্যাডমিন", "এডমিন", "মালিক", "প্রতিনিধি")
_STOP_WORDS = ("bondho", "off", "tham", "stop", "ar na", "dio na",
               "reply na", "message na", "বন্ধ", "থাম", "আর না",
               "দিও না", "রিপ্লাই না", "মেসেজ না")
_STRONG_ANNOYANCE = (
    "birokto", "biroktikor", "বিরক্ত", "বিরক্তিকর",
    "khub faltu", "ekdom faltu", "onek faltu", "khub baje",
    "ekdom baje", "onek baje", "khub kharap", "ekdom kharap",
    "faltu service", "baje service", "service faltu",
    "service baje", "ফালতু সার্ভিস", "বাজে সার্ভিস",
    "খুব ফালতু", "একদম ফালতু", "খুব বাজে", "একদম বাজে",
    "খুব খারাপ", "একদম খারাপ", "sojjo hocche na",
    "সহ্য হচ্ছে না", "matha kharap", "মাথা খারাপ")
_MEDIUM_ANNOYANCE = ("faltu", "baje", "kharap", "ফালতু", "বাজে",
                     "খারাপ", "useless", "rubbish")



def _handoff_norm(text):
    return " ".join(re.sub(r"[^\w\u0980-\u09ff ]", " ",
                           (text or "").lower()).split())


def _phrase_in(t, phrases):
    """Whole-phrase match: "ai" must not fire inside "bhai/chai",
    "off" must not fire inside "office", "na" not inside words."""
    return any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", t)
               for p in phrases)


def _explicit_human_handoff(text):
    """Customer explicitly refuses bot/automation or asks for a
    human/admin/manush. Bangla + Banglish, voice transcript too
    (same text path)."""
    t = _handoff_norm(text)
    if not t:
        return False
    # "bot/automation/ai er sathe kotha bolte chai na" etc.
    _bot = re.search(
        r"(?<!\w)(bot|automation|automatic|robot|ai)(er|ta|tar)?(?!\w)"
        r"|(বট|অটোমেশন|অটোমেটিক|রোবট|এআই)(ের|টা|টার)?", t)
    if _bot and _phrase_in(t, _BOT_REFUSAL):
        return True
    # "human/admin/manush er sathe kotha bolbo/chai"
    if _phrase_in(t, _HUMAN_WORDS) and _phrase_in(t, (
            "sathe kotha", "সাথে কথা", "sathe bolbo", "সাথে বলব",
            "sathe bolte", "সাথে বলতে")):
        return True
    # "admin chai / human lagbe / manush den" (not admin panel)
    if not _phrase_in(t, ("panel", "page", "dashboard", "link",
                          "প্যানেল", "পেজ", "ড্যাশবোর্ড", "লিংক")) and \
            any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)"
                          rf"[^.?!]{{0,20}}(?<!\w)"
                          rf"(chai|lagbe|den|din|চাই|লাগবে|দেন|দিন)(?!\w)", t)
                for w in _HUMAN_WORDS):
        return True
    if _phrase_in(t, (
            "karo sathe kotha", "কারো সাথে কথা", "real person",
            "asol manush", "আসল মানুষ", "customer care",
            "কাস্টমার কেয়ার", "support team", "সাপোর্ট টিম",
            "shorasori kotha", "সরাসরি কথা",
            "reply bondho", "রিপ্লাই বন্ধ", "automatic bondho",
            "ar reply dio na", "আর রিপ্লাই দিও না",
            "ar message dio na", "আর মেসেজ দিও না")):
        return True
    return False


def _annoyance_score(text):
    """2 = strong (birokto / khub-ekdom faltu-baje / faltu
    service), 1 = medium (single faltu/baje), 0 = none."""
    t = _handoff_norm(text)
    if any(w in t for w in _STRONG_ANNOYANCE):
        return 2
    if any(w in t for w in _MEDIUM_ANNOYANCE):
        return 1
    return 0


def _handoff_trigger(sender, text, now=None):
    """'explicit' / 'annoyed' / None. Excessive annoyance =
    strong + stop in one message, or repeated annoyance
    scoring >=4 within 10 minutes (2 strong, or e.g. faltu +
    faltu service + faltu). One faltu/baje service alone
    never triggers handoff."""
    now = time.time() if now is None else now
    score = _annoyance_score(text)
    t = _handoff_norm(text)
    # Strong annoyance + stop wins the sorry wording even when
    # the stop phrase also reads as an explicit refusal.
    if score >= 2 and _phrase_in(t, _STOP_WORDS):
        return "annoyed"
    if _explicit_human_handoff(text):
        return "explicit"
    if not score:
        return None
    events = [(at, s) for at, s in ANNOYANCE_EVENTS.get(sender, [])
              if now - at <= ANNOYANCE_WINDOW_SECONDS]
    events.append((now, score))
    ANNOYANCE_EVENTS[sender] = events
    if sum(s for _, s in events) >= 4:
        return "annoyed"
    return None


def _human_handoff_reply(sender, reason):
    # No pause: next customer message gets a normal reply.
    ANNOYANCE_EVENTS.pop(sender, None)
    print(f"Human handoff ({reason}) — admin + WhatsApp "
          "number sent, bot NOT paused.", flush=True)
    if reason == "annoyed":
        return ("দুঃখিত, বিরক্ত করে ফেললাম। অ্যাডমিন আপনার "
                "সাথে কথা বলবে। জরুরি দরকার হলে "
                f"হোয়াটসঅ্যাপে যোগাযোগ করুন: {WHATSAPP_NUMBER}")
    return HANDOFF_REPLY


def _manual_paused(sender, now=None):
    """Team manual chat: AI off until 15 min after the last
    manual reply in THIS chat, then auto-reconnects."""
    now = time.time() if now is None else now
    expiry = HUMAN_PAUSED.get(sender, 0)
    if expiry > now:
        return expiry
    if expiry:
        HUMAN_PAUSED.pop(sender, None)  # auto-reconnect
    return 0



def customer_name(sender_id):
    try:
        r=requests.get(f"https://graph.facebook.com/v21.0/{sender_id}",params={"fields":"first_name,last_name","access_token":PAGE_ACCESS_TOKEN},timeout=8)
        if r.status_code==200:
            d=r.json(); return ((d.get("first_name") or "")+" "+(d.get("last_name") or "")).strip()
    except Exception: pass
    return ""

FEMALE_HINTS = ("fatema", "ayesha", "rahima", "nasrin", "sharmin", "sumaiya",
                "sadia", "priya", "rina", "mina", "akhi", "achin", "pakhi",
                "mim", "tania", "farhana", "shirin", "ruma", "nipa", "sultana",
                "begum", "khatun", "akter", "hafsa", "maliha", "sanjida",
                "nova", "khushi", "hadia", "afrina", "taskiya", "alisa")



_ADDRESS_TURN = {}
_TITLE_LOCK = {}  # sender -> "স্যার"/"ম্যাম" locked for the chat


_MADAM_CORRECTION = (
    "madam bolen", "madam bolben", "madam bole dakben",
    "madam dakben", "amake madam", "ami madam", "ami to madam",
    "ma'am bolen", "ma'am bolben", "mam bolen", "ম্যাম বলেন",
    "ম্যাম বলবেন", "ম্যাম বলে ডাকবেন", "ম্যাম ডাকবেন",
    "আমাকে ম্যাম", "আমি ম্যাডাম", "ami meye", "আমি মেয়ে",
    "ami mohila", "আমি মহিলা", "apu bolen", "আপু বলেন",
    "sir na madam", "স্যার না ম্যাম", "madam hobe", "ম্যাম হবে")
_SIR_CORRECTION = (
    "sir bolen", "sir bolben", "sir bole dakben", "sir dakben",
    "amake sir", "ami sir", "ami to sir", "স্যার বলেন",
    "স্যার বলবেন", "স্যার বলে ডাকবেন", "স্যার ডাকবেন",
    "আমাকে স্যার", "ami chele", "আমি ছেলে", "ami purush",
    "আমি পুরুষ", "bhaiya bolen", "ভাইয়া বলেন", "madam na sir",
    "ম্যাম না স্যার", "sir hobe", "স্যার হবে")


def _title_correction(text):
    """Title the customer asked for in THIS text, else "".
    Latest marker wins when both appear."""
    low = (text or "").lower()
    best, title = -1, ""
    for markers, want in ((_MADAM_CORRECTION, "ম্যাম"),
                          (_SIR_CORRECTION, "স্যার")):
        for m in markers:
            pos = low.rfind(m)
            if pos > best:
                best, title = pos, want
    return title


def _locked_title(name, sender=None, context="", customer_text=""):
    """One title per sender, locked for the chat: an explicit
    correction in the CURRENT message re-locks it; after that
    the lock persists — old context lines or a later sir/ম্যাম
    inside an AI reply never flip it back (live A-Z: office
    reply flipped to স্যার after a madam correction). Context
    is consulted only before any lock exists (e.g. restart)."""
    title = _title_correction(customer_text)
    if not title and sender and sender in _TITLE_LOCK:
        return _TITLE_LOCK[sender]
    if not title:
        said = " ".join(ln for ln in (context or "").splitlines()
                        if ln.startswith("customer:"))
        title = _title_correction(said)
    if not title:
        # Audit 19 Dec: women were called স্যার, titles flipped.
        # Known female name / customer says আপু -> ম্যাম.
        # Unknown -> NEUTRAL, no title at all (never guess স্যার).
        said_low = (customer_text or "").lower()
        if any(h in re.findall(r"[a-z]+", (name or "").lower())
               for h in FEMALE_HINTS) \
                or "আপু" in said_low or "apu" in said_low.split():
            title = "ম্যাম"
        else:
            return ""
    if sender:
        _TITLE_LOCK[sender] = title
    return title


def _apply_locked_title(reply, name, sender=None, context="",
                        customer_text=""):
    """Swap any wrong title to the locked one (salam replies
    bypass add_respect, so they need this on their own)."""
    title = _locked_title(name, sender, context, customer_text)
    if not title:  # neutral: strip any guessed title
        return re.sub(r"\s*(স্যার|ম্যাম)(?=[,।!?\s]|$)", "", reply or "")
    other = "ম্যাম" if title == "স্যার" else "স্যার"
    return (reply or "").replace(other, title)


def _varied_address(reply, title, sender=None, context="",
                    customer_text=""):
    """Human address, never a fixed prefix (Sha Ali 15 Dec 17:20:
    every reply starting "হ্যালো স্যার" is wrong/fixed).

    hi/hello alone never gets হ্যালো স্যার or a welcome pitch,
    even as the first message. Every reply rotates
    জি স্যার / no title / হ্যাঁ স্যার / title at end / no title, so
    respect is present but natural and never re-greets each time.
    """
    reply = reply.strip()
    if not title:  # neutral address, no guessed স্যার/ম্যাম
        reply = re.sub(r"(^|\s)(জি|হ্যাঁ)?\s*(স্যার|ম্যাম)[,।!]?\s*", r"\1", reply)
        return re.sub(r",\s*([।!?])", r"\1", reply).strip(" ,")
    if sender:
        turn = _ADDRESS_TURN.get(sender, 0)
        _ADDRESS_TURN[sender] = turn + 1
    else:
        turn = 0
    # Locked title only: the other title never goes out with
    # it (live: স্যার+ম্যাম in one reply). Replace, then dedupe.
    _other = "ম্যাম" if title == "স্যার" else "স্যার"
    reply = reply.replace(_other, title)
    # Double comma / double title never goes out (live dashboard).
    reply = re.sub(r",\s*,+", ",", reply)
    reply = re.sub(rf"({title})(\s*[,।]?\s*\1)+", r"\1", reply)
    _parts = reply.split(title)
    if len(_parts) > 2:  # title once only, keep the first
        reply = _parts[0] + title + "".join(_parts[1:])
        reply = re.sub(r"\s+([।,!?])", r"\1", reply)
        reply = re.sub(r",\s*([।!?])", r"\1", reply)
    reply = reply.lstrip(" ,")
    # Sir/Mam VERY rarely (Sha Ali): most replies NO title.
    # Keep once only on explicit correction, else 1 in 10.
    if not _title_correction(customer_text) and turn % 10 != 9:
        reply = re.sub(r"\s*(স্যার|ম্যাম)(?=[,।!?\s]|$)", "", reply)
        return re.sub(r",\s*([।!?])", r"\1", reply).strip(" ,")
    if reply.startswith(("দুঃখিত " + title, "সরি " + title)):
        return reply
    if title in reply:
        return reply
    form = turn % 5
    if form == 3:
        # Title at the end of the first sentence, before any
        # link block, e.g. "অফিস মোহাম্মদপুর, স্যার।"
        if title in reply:
            return reply
        lines = reply.splitlines()
        for i, ln in enumerate(lines):
            if ln.strip() and "http" not in ln:
                m = re.search(r"([।!?])\s*$", ln)
                if m:
                    lines[i] = ln[:m.start()].rstrip(" ,") + f", {title}" + m.group(1)
                else:
                    lines[i] = ln.rstrip() + f", {title}।"
                return "\n".join(lines)
        return reply
    return reply  # forms 1 and 4: no sir/ma'am this time


_GUIDE_VIDEO_URL = "https://youtube.com/shorts/In_FoAMyM7Q?feature=share"


def _video_link_only_asked(text):
    """'video link dao' = ONLY the guide video link (20 Dec):
    no download/register extra, even in a reselling context.
    False when the same message also asks to join/work or for
    the download/register link, or is about course/campaign
    video (those keep their own replies)."""
    low = (text or "").lower()
    if any(w in low for w in ("campaign", "ক্যাম্পেইন", "course",
            "কোর্স", "training video", "ট্রেনিং ভিডিও",
            "video generator", "ভিডিও জেনারেটর", "video edit",
            "ভিডিও এডিট", "download link", "ডাউনলোড লিংক",
            "register link", "রেজিস্ট্রেশন লিংক", "account link",
            "অ্যাকাউন্ট লিংক", "kaj korte chai", "কাজ করতে চাই",
            "kaj chai", "কাজ চাই", "join korte", "যোগ দিতে চাই")):
        return False
    return any(w in low for w in (
        "video link", "ভিডিও লিংক", "guide link", "guideline link",
        "গাইড লিংক", "গাইডলাইন লিংক", "tutorial link",
        "guide video", "গাইড ভিডিও", "video dao", "ভিডিও দাও",
        "video den", "ভিডিও দেন", "video din", "ভিডিও দিন",
        "video pathao", "ভিডিও পাঠাও", "video ta den",
        "ভিডিওটা দেন", "shudhu video", "শুধু ভিডিও", "only video"))


def _fix_link_layout(reply):
    """Label + link on the SAME line, always: join an orphan
    'label:' line (or label + blank line) with the link under
    it, e.g. work reply 'প্রথমে অ্যাপটা ডাউনলোড করুন: https://…'."""
    reply = re.sub(r":\s*\n\s*\n?\s*(https?://)", r": \1", reply or "")
    return reply


def _final_guard(reply, customer_text="", context="", name=""):
    """Audit 19 Dec last-mile guard, runs on EVERY reply:
    promised link really present, no false promise/excuse,
    office Mohammadpur only, no duplicate sentence/link
    block, ok/no gets a short ack, no name/SKU leak."""
    reply = (reply or "").strip()
    cust = re.sub(r"[^a-z\u0980-\u09ff ]", " ",
                  (customer_text or "").lower()).strip()
    cust = " ".join(cust.split())
    # Over-replying to ok/জি/হ্যাঁ/না: one short ack, no links.
    if cust in ("ok", "okay", "ji", "জি", "হ্যাঁ", "ha", "হুম",
                "accha", "আচ্ছা", "না", "na", "thik ache", "ঠিক আছে"):
        return "আচ্ছা।" if cust in ("না", "na") else "ঠিক আছে।"
    # Video-link ask: ONLY the guide video, label+link one
    # line — never download/register extra (20 Dec).
    if _video_link_only_asked(customer_text):
        return "গাইড ভিডিও: " + _GUIDE_VIDEO_URL
    # False promises / invented excuses / wrong office.
    reply = re.sub(r"(৩০|30)\s*(মিনিট|minute|min)[^।\n]*[।]?", "", reply)
    reply = reply.replace("মতিঝিল", "মোহাম্মদপুর").replace(
        "Motijheel", "Mohammadpur")
    reply = re.sub(r"[^।\n]*(সার্ভার ডাউন|সিস্টেমের সমস্যা|"
                   r"server down|system problem)[^।\n]*[।]?", "", reply)
    # Name leak: never address by customer name (wrong-name bug).
    for tok in re.findall(r"[A-Za-z\u0980-\u09ff]{3,}", name or ""):
        if tok.lower() not in ("tawzoon",):
            reply = re.sub(r"(?i)\b" + re.escape(tok) + r"\b\s*[,।]?\s*",
                           "", reply)
    # SKU leak outside an exact product reply.
    if "?product=SKU-" not in reply and "কোড:" not in reply:
        reply = re.sub(r"\bSKU-\d+\b", "", reply)
    # Duplicate sentences / duplicate link lines: keep first.
    seen, out = set(), []
    for ln in reply.splitlines():
        key = ln.strip().lower()
        if key and key in seen:
            continue
        seen.add(key); out.append(ln)
    reply = "\n".join(out).strip()
    seen, out = set(), []
    for ln in reply.splitlines():
        if not ln.strip():
            out.append(ln); continue
        keep = []
        for s in re.split(r"(?<=[।!?])\s+", ln):
            k = s.strip().lower()
            if k and k in seen and "http" not in k:
                continue
            seen.add(k); keep.append(s)
        if keep:
            out.append(" ".join(keep))
    reply = "\n".join(out).strip()
    # Links already sent + no new link ask: don't resend block.
    if "tawzoon.ai.studio/download" in (context or "") and \
            not any(w in cust for w in ("link", "লিংক", "download",
                                        "ডাউনলোড", "register",
                                        "রেজিস্টার", "video", "ভিডিও")):
        reply = "\n".join(
            ln for ln in reply.splitlines()
            if "tawzoon.ai.studio/download" not in ln
            and "tawzoon.ai.studio/register" not in ln
            and "youtube.com/shorts" not in ln).strip()
        reply = re.sub(r"(প্রথমে অ্যাপটা|তারপর এখানে|না বুঝলে এই)[^।\n]*:?\s*",
                       "", reply).strip()
    # Promised a link but none present / blank download line:
    # append the FULL links in the same message.
    if "http" not in reply and any(w in reply for w in (
            "লিংক দিলাম", "নিচে লিংক", "লিংকে ক্লিক", "লিংক থেকে",
            "ডাউনলোড করুন", "ডাউনলোড করে", "অ্যাকাউন্ট তৈরি করুন")):
        reply = reply.rstrip(" :") + (
            "\nঅ্যাপ ডাউনলোড: https://tawzoon.ai.studio/download"
            "\nঅ্যাকাউন্ট তৈরি: https://tawzoon.ai.studio/register")
    return _fix_link_layout(reply).strip() or "জি, বলুন।"


def add_respect(reply, name, sender=None, context="",
                customer_text=""):
    # Never address customer by name; address varies naturally
    # (see _varied_address) — no fixed "হ্যালো স্যার" prefix.
    # Keep owner name শাহ আলী when answering who the owner is.
    # Delivery charge asked but either amount missing (live:
    # "ঢাকার বাইরে, ম্যাম।"): direct fact whole, never partial.
    if _delivery_charge_ask(customer_text) and _cod_ask(customer_text) and \
            not (_delivery_charge_complete(reply)
                 and _cod_complete(reply)):
        reply = DELIVERY_COD_REPLY
    elif _delivery_charge_ask(customer_text) and \
            not _delivery_charge_complete(reply):
        reply = DELIVERY_CHARGE_REPLY
    elif _cod_ask(customer_text) and not _cod_complete(reply) \
            and "?product=SKU-" not in reply:
        reply = COD_REPLY
    elif _total_ask(customer_text) and not _total_complete(
            reply, customer_text, context):
        reply = _total_reply(customer_text, context) or reply
    reply = reply.replace("শাহ আলী", "শা আলী")  # owner: Sha Ali, no H
    owner = "শা আলী" in reply and "মালিক" in reply
    if not owner:
        reply = re.sub(r"শা আলী,?\s*", "", reply)
    reply = re.sub(r"Ша Али!?\s*", "", reply)
    reply = re.sub(r"আসসালাম[ু] আলাইকুম[!।,]?\s*", "", reply)
    reply = re.sub(r"ওয়ালাইকুম আসসালাম[!।,]?\s*", "", reply)
    if not _full_salam(customer_text):
        reply = _strip_salam_reply(reply)
    reply = re.sub(r"^(হ্যালো\s*)?(স্যার|ম্যাম)[!।,]?\s*", "", reply.strip())
    # Strip a customer name before Sir/Ma'am, but never eat a
    # sorry/correction word ("দুঃখিত স্যার, ভুল বুঝেছিলাম" must
    # keep its sorry — live correction replies lost it) and
    # never eat an amount ("১২০ টাকা, ম্যাম" lost its 120 live:
    # Bangla digits sit in the same Unicode block as letters).
    if not owner:
        reply = re.sub(r"(?<!দুঃখিত )(?<!সরি )([\u0980-\u09FF]+\s+){1,2}(স্যার|ম্যাম)(?=[,।!])",
                       lambda m: m.group(0) if any(w in m.group(0) for w in
                           ("দুঃখিত","সরি","হ্যালো","ভুল","টাকা"))
                           or re.search(r"[0-9০-৯]", m.group(0))
                           else "", reply)
    title = _locked_title(name, sender, context, customer_text)
    if WHATSAPP_NUMBER in reply or "কোন প্রোডাক্টটা" in reply or "?product=SKU-" in reply or "tawzoon.ai.studio/dashboard" in reply \
            or "tawzoon.ai.studio/orders" in reply \
            or "tawzoon.ai.studio/cart" in reply \
            or "tawzoon.ai.studio/login" in reply:
        # Exact product / one-click section reply: keep every
        # detail and the single correct link; address still varies.
        return _varied_address(reply.strip(), title, sender,
                               context, customer_text)
    parts = reply.split("\n\nপ্রথমে অ্যাপটা")
    # Never truncate/drop sentences here (live mutilated
    # replies): length is validation's job, before sending.
    body = parts[0].strip()
    reply = body + (("\n\nপ্রথমে অ্যাপটা" + parts[1]) if len(parts) > 1 else "")
    reply = re.sub(r",\s*([?!।])", r"\1", reply)
    reply = re.sub(r"\s+([?!।])", r"\1", reply)
    reply = re.sub(r"।+", "।", reply)
    reply = re.sub(r"^[\s,।!]+", "", reply)
    return _fix_link_layout(_varied_address(
        reply, title, sender, context, customer_text))



_PROTECTED_INTENTS = {
    "human_handoff", "kaj_reseller", "registration_help",
    "download_help", "moderator", "salary", "reference", "team",
    "money", "marketing", "app_help", "emergency", "who_are_you",
    "thanks", "smalltalk", "greeting", "dashboard_help",
    "orders_tracking", "cart_checkout", "balance_income",
    "courses_help", "campaign_video", "notifications_help",
    "profile_account", "create_website", "home_shop", "order_help",
    "product_page", "support_help", "withdraw", "login_help",
    "referral_help", "favorites_help", "categories_help",
    "all_products", "products_list", "products_work",
    "income_history", "delivery_charge", "cod_help", "office_help", "guide_video",
    "customer_return",
}
_PROTECTED_TEXT = (
    "অনুমোদন", "ভেরিফাই", "approve", "office", "অফিস", "moderator",
    "মডারেটর", "customer", "কাস্টমার", "তথ্য", "pai nai", "পাই নাই",
    "malik", "মালিক কে", "founder", "assalamu", "salam", "সালাম",
    "order kivabe", "অর্ডার কিভাবে", "order korte", "অর্ডার করতে",
    "manush er sathe", "manusher sathe", "মানুষের সাথে", "মানুষ এর সাথে",
)


def _strict_sku_reply(code):
    """Exact live reply for a code, only if the returned product
    really carries that same code. None = no exact claim."""
    status, product = search_live_product_result("SKU-" + str(code))
    if status == "found" and product:
        wanted = normalize(code).replace(" ", "")
        got = normalize(product.get("sku")).replace(" ", "")
        if got in (wanted, "sku" + wanted):
            return format_product_reply(product)
    return None


def _strict_name_reply(name):
    """Exact live reply only when the catalog title equals the
    visible/caption title word for word (normalised). A subset or
    near match is a similar product and must never be claimed."""
    wanted = normalize(name)
    if not wanted:
        return None
    # Duplicate titles exist live ("Stylish Hoodie for Men" is
    # several SKUs): claim by name only when exactly ONE product
    # carries that exact title, else fall through to visual/SKU.
    exact = [p for p in fetch_catalog(name)
             if wanted in (normalize(p.get("name")),
                           normalize(p.get("name_bn")))]
    skus = {p.get("sku") for p in exact if p.get("sku")}
    if len(skus) == 1:
        return format_product_reply(exact[0])
    return None


def _ambiguous_screenshot_reply(candidates):
    lines = []
    for cand in candidates[:4]:
        label = cand.get("name") or ""
        if cand.get("sku"):
            label = (label + f" (কোড: SKU-{cand['sku']})").strip()
        if cand.get("price_visible"):
            label = (label + f" — ছবিতে দাম: "
                     f"{cand['price_visible']}").strip()
        if label:
            lines.append("- " + label)
    return ("ছবিটাতে কয়েকটা প্রোডাক্ট দেখা যাচ্ছে। কোন প্রোডাক্টটা "
            "জানতে চান, সেটার নাম বা কোডটা লিখে পাঠাবেন?\n"
            + "\n".join(lines))



VOICE_FAILS = {}  # sender -> (count, expiry)
VOICE_FAIL_TTL = 300

def _voice_fail_reply(sender):
    """1st fail: ask resend. 2nd still failing: varied short
    reply + admin/WhatsApp number. 3rd+: ask to write it.
    Never pauses/silences the chat (Sha Ali 16 Dec)."""
    now = time.time()
    count, expiry = VOICE_FAILS.get(sender, (0, 0))
    if expiry <= now: count = 0
    count += 1
    VOICE_FAILS[sender] = (count, now + VOICE_FAIL_TTL)
    if count == 1:
        return "ভয়েসটা ঠিকমতো শুনতে পাই নাই, আরেকবার পাঠাবেন?"
    if count == 2:
        return "দুঃখিত, এই ভয়েসটাও স্পষ্ট শুনতে পাচ্ছি না। কথাটা লিখে পাঠাবেন? তাহলে ঠিক উত্তরটা দিতে পারব।"
    return "ভয়েসটা এখনো স্পষ্ট শুনতে পাচ্ছি না, কথাটা লিখে পাঠালে উত্তর দিচ্ছি।"

def _voice_fail_reset(sender):
    VOICE_FAILS.pop(sender, None)

def _clear_nonproduct_info(info):
    """Second-eye AI gate: ONLY a clearly read text/chat,
    logo/brand or app screen, with visible text and no
    sellable-product evidence. kind=other/empty/product is
    never clear — a sellable item must stay on the exact
    visual path (exact match or exact-not-found)."""
    info = info or {}
    return (info.get("kind") in ("text", "logo", "app_ui")
            and bool(str(info.get("visible_text") or "").strip())
            and not info.get("sku") and not info.get("name")
            and not info.get("candidates")
            and not info.get("ambiguous"))


def _find_product_reply(text, has_image=False, image_bytes=None, image_mime=None):
    """Exact live product reply, invalid-code reply, fallback, or None.

    Screenshot/photo order (Sha Ali: screenshot must be understood):
    1. caption SKU, then caption exact title;
    2. vision OCR of the screenshot — visible SKU first, then the
       visible exact title (main product; several products with no
       clear main one -> ask which, never guess);
    3. site visual search, exact match only — it runs and
       wins BEFORE any second-eye AI answer, even when OCR
       misread a product screenshot as text/logo/other.
    A similar product is never claimed at any step. Only a
    CLEAR text/chat/logo/app screenshot (visible text, no
    sellable item) returns (None, info) for the AI layer,
    and only after visual search found no exact product.
    Sellable/unclear pictures stay exact-or-exact-not-found,
    never a generic collection reply.
    Returns (reply_or_None, screenshot_info_or_None).
    Name/SKU/plain digits/link text: live public product endpoints.
    None = not a product query; normal FAQ/AI flow continues.
    """
    low = (text or "").lower()
    sku = extract_sku(text)
    if not has_image and (_cod_ask(text) or _total_ask(text)):
        return None, None  # COD/total ask, never a product search
    if has_image:
        if sku:
            status, product = search_live_product_result(text)
            if status == "found" and product:
                return format_product_reply(product), None
            if status == "not_found":
                return INVALID_SKU_REPLY, None
        elif len((text or "").split()) >= 2 and not is_image_followup(text) \
                and is_likely_product_query(text) \
                and detect_intent(text, has_image=True) not in _PROTECTED_INTENTS:
            reply = _strict_name_reply(text)
            if reply:
                return reply, None
        # Picture-speed race (20 Dec): OCR and visual search
        # start together; whichever first produces an exact
        # claim replies at once. Before, visual could finish
        # but the reply still waited for OCR waves (up to 35s).
        # Exact rules unchanged: caption SKU/name above already
        # won instantly; visual exact wins over OCR reading;
        # OCR visible SKU/name wins without waiting visual.
        from concurrent.futures import ThreadPoolExecutor as _TPE
        _ex = _TPE(max_workers=2)
        _ocr_fut = _ex.submit(extract_screenshot_product_info,
                              image_bytes=image_bytes,
                              image_mime=image_mime, caption=text)
        _visual_fut = _ex.submit(visual_search_live,
                                 image_bytes, image_mime)
        _visual_result = [None]
        def _get_visual():
            if _visual_result[0] is None:
                try:
                    _visual_result[0] = _visual_fut.result(timeout=50)
                except Exception:
                    _visual_result[0] = ("unavailable", None, [])
            return _visual_result[0]
        info = None
        _deadline = time.time() + 45
        while time.time() < _deadline:
            # OCR checked first: a visible SKU/name in the
            # screenshot wins over a visual match (precedence
            # unchanged); visual exact still returns at once
            # while OCR is still running (speed race).
            if _ocr_fut.done():
                try:
                    info = _ocr_fut.result() or {}
                except Exception:
                    # OCR down: sellable/unknown picture, never
                    # second-eye AI pitch; exact fallback below.
                    info = {"kind": "product", "ocr_failed": True}
                _sku = info.get("sku")
                _cands = {c["sku"] for c in info.get("candidates") or []
                          if c.get("sku")}
                if _sku or (info.get("ambiguous") and len(_cands) == 1) \
                        or (info.get("name")
                            and not info.get("name_truncated")):
                    break
                _st, _prod, _kw = _get_visual()
                if _st == "found" and _prod:
                    _ex.shutdown(wait=False)
                    return format_product_reply(_prod), None
                break
            if _visual_fut.done():
                _st, _prod, _kw = _get_visual()
                if _st == "found" and _prod:
                    _ex.shutdown(wait=False)
                    return format_product_reply(_prod), None
                # Visual done, no claim: keep waiting for OCR.
            time.sleep(0.05)
        if info is None:
            try:
                info = _ocr_fut.result(timeout=5) or {}
            except Exception:
                info = {"kind": "product", "ocr_failed": True}
        _ex.shutdown(wait=False)
        if info.get("kind") in ("text", "app_ui", "logo", "other") \
                and info.get("sku"):
            # A visible SKU code in screenshot text still gets
            # its exact product reply first.
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply, None
            # Misread/unknown code: exact visual search below
            # decides; no generic AI answer for a coded item.
        if info.get("ambiguous"):
            cand_skus = {c["sku"] for c in info.get("candidates") or []
                          if c.get("sku")}
            if len(cand_skus) == 1:
                # Grid of colour variants of ONE product: the
                # visible SKU is the answer, never ask/not-found.
                reply = _strict_sku_reply(cand_skus.pop())
                if reply:
                    return reply, None
            # Several products: try exact visual/category match
            # first; ask which only if that also fails.
            status, product, keywords = _get_visual()
            if status == "found" and product:
                return format_product_reply(product), None
            return _ambiguous_screenshot_reply(info.get("candidates") or []), None
        if info.get("sku"):
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply, None
            # Visible code not in TawZoon (or misread): try the
            # visible title, then visual — still exact only.
        if info.get("name") and not info.get("name_truncated"):
            reply = _strict_name_reply(info["name"])
            if reply:
                return reply, None
        status, product, keywords = _get_visual()
        if status == "found" and product:
            # Exact visual match wins over every OCR/second-eye
            # reading (live regression: product screenshot got
            # a generic hoodie reply, no SKU-34696/755).
            return format_product_reply(product), None
        if _clear_nonproduct_info(info):
            # Visual found no exact product AND OCR clearly
            # read a text/chat/logo/app screen (Skyline):
            # second-eye AI answers from that context.
            return None, info
        # STRICT: detected keywords / extracted names must never
        # claim a similar product, and a sellable/unclear item
        # (product/other/empty OCR, e.g. absent drone) never
        # gets a generic "available/collection" AI reply.
        if not info.get("kind"):
            info = dict(info); info["second_eye_needed"] = True
        seen = []
        if info.get("description"):
            seen.append("ছবিটা দেখলাম — " + info["description"])
        if info.get("price_visible"):
            seen.append("ছবিতে দাম লেখা আছে "
                        + info["price_visible"] + "।")
        if info.get("details_visible"):
            seen.append(info["details_visible"])
        prefix = (" ".join(seen).strip() + "\n") if seen else ""
        if status == "not_found":
            return prefix + EXACT_NOT_FOUND_REPLY, info
        return prefix + PRODUCT_FALLBACK, info
    if sku:
        status, product = search_live_product_result(text)
        if status == "found" and product:
            return format_product_reply(product), None
        if status == "not_found":
            return INVALID_SKU_REPLY, None
        return PRODUCT_FALLBACK, None
    if _work_links_asked(text):
        return None, None
    if any(word in low for word in _PROTECTED_TEXT):
        return None, None
    if detect_intent(text, has_image=has_image) in _PROTECTED_INTENTS:
        return None, None
    if not is_likely_product_query(text):
        return None, None
    status, product = search_live_product_result(text)
    if status == "found" and product:
        return format_product_reply(product), None
    # Category/unnamed product ask is conversational: AI asks
    # which exact one (home link appended by code), no template.
    return None, None



def find_product_reply(text, has_image=False, image_bytes=None,
                       image_mime=None):
    """Reply only (see _find_product_reply)."""
    return _find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime)[0]


# --- Reply-quality routing (15 Dec, Sha Ali: bot must attentively
# understand voice/text + context, then reply to exactly that) ---
# Only unambiguous trained replies stay deterministic. Everything
# else goes to the AI first (full context, silent intent/emotion
# reasoning in ai.py) with the deterministic reply as fallback, and
# the exact correct link(s) appended by code — never by the AI.
# Product search/price/link above is untouched.
from faq import (REGISTER_LINK as _REG, DOWNLOAD_LINK as _DL,
                 GUIDE_LINK as _GUIDE, TAWZOON_SITE as _SITE,
                 LOGIN_LINK as _LOGIN, DASHBOARD_LINK as _DASH,
                 ORDERS_LINK as _ORDERS, CART_LINK as _CART,
                 PAGE_LINK as _PAGE)
_LINK_LABELS = {
    _REG: "অ্যাকাউন্ট তৈরি:", _DL: "অ্যাপ ডাউনলোড:",
    _GUIDE: "গাইড ভিডিও:", _SITE: "ওয়েবসাইট:",
    _LOGIN: "লগইন:", _DASH: "ড্যাশবোর্ড:",
    _ORDERS: "অর্ডারস:", _CART: "কার্ট:", _PAGE: "ফেসবুক পেজ:",
}
_INTENT_LINKS = {
    "registration_help": [_REG, _GUIDE], "download_help": [_DL],
    "guide_video": [_GUIDE],
    "app_help": [_GUIDE], "marketing": [_DASH],
    "dashboard_help": [_DASH], "balance_income": [_DASH],
    "withdraw": [_DASH], "courses_help": [_DASH],
    "campaign_video": [_DASH], "notifications_help": [_DASH],
    "profile_account": [_DASH], "create_website": [_DASH],
    "referral_help": [_DASH], "reference": [_DASH],
    "income_history": [_DASH],
    "support_help": [_DASH], "orders_tracking": [_ORDERS],
    "order_help": [_DASH],
    "cart_checkout": [_CART], "login_help": [_LOGIN],
    "products_list": [_SITE], "all_products": [_SITE],
    "categories_help": [_SITE], "favorites_help": [_SITE],
    "home_shop": [_SITE],
}
_DETERMINISTIC_INTENTS = {"human_handoff", "emergency", "contact_number"}
_PURE_PHRASES = {"greeting": ("assalamu alaikum", "assalamualaikum",
                 "আসসালামু আলাইকুম")}


def _is_pure(text, phrases):
    """True when the message is ONLY those phrases (a greeting
    plus a real question is not pure and must reach the AI)."""
    rest = " " + re.sub(r"[^\w\u0980-\u09ff ]", " ",
                        (text or "").lower()) + " "
    for p in sorted(phrases, key=len, reverse=True):
        rest = rest.replace(" " + p + " ", " ")
    return not rest.strip()


def _with_links(reply, intent, text="", context=""):
    """Code appends ONLY the exact link(s) this message needs.
    AI writes no links (validation rejects them). Work links
    only on explicit join/start or link-not-received resend;
    section ask gets its own link; unnamed product/availability
    gets home search link after the AI asks which product."""
    # Video-link ask first: ONLY the guide video (label+link
    # same line), no download/register — reselling context
    # must not add the 3-link block here (20 Dec).
    if _video_link_only_asked(text):
        return "গাইড ভিডিও: " + _GUIDE
    reply = re.sub(r"https?://\S+", "", reply)
    reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S).strip()
    # Orphan labels left by stripped AI links: drop a label
    # line that only pointed at a removed link, the correct
    # label+link lines are appended below.
    reply = re.sub(r"(?m)^[^\n]*(?:লিংক|ডাউনলোড করুন|অ্যাকাউন্ট তৈরি করুন|"
                   r"ভিডিওটা দেখুন)\s*:\s*\n?", "", reply).strip()
    low = (text or "").lower()
    _dl_problem = any(m in low for m in (
            "download hocche na", "download korte parsi na",
            "install hocche na", "ডাউনলোড হচ্ছে না",
            "ডাউনলোড করতে পারছি না", "ইনস্টল হচ্ছে না",
            "download hoy na", "ডাউনলোড হয় না"))
    # Specific link ask = that link straight (16 Dec rule, same
    # as WhatsApp); reselling context adds the 3 work links.
    _ctx_low = (context or "").lower()
    _reselling_ctx = any(w in _ctx_low for w in (
        "রিসেলিং", "reselling", "reseller", "কাজ শুরু", "kaj"))
    _specific = None
    if any(w in low for w in ("home page", "হোম পেজ")):
        _specific = None
    elif any(w in low for w in ("page link", "group link", "grup",
            "পেজ লিংক", "গ্রুপ লিংক", "facebook page", "ফেসবুক পেজ")):
        _specific = ("আমাদের ফেসবুক পেজ:", _PAGE)
    elif any(w in low for w in ("website link", "ওয়েবসাইট লিংক",
            "site link", "website ta din", "ওয়েবসাইটটা দিন")):
        _specific = ("আমাদের ওয়েবসাইট:", _SITE)
    elif any(w in low for w in ("download link", "ডাউনলোড লিংক",
            "app link", "অ্যাপ লিংক", "app ta din", "অ্যাপটা দিন")):
        _specific = ("অ্যাপ ডাউনলোড:", _DL)
    elif any(w in low for w in ("register link", "registration link",
            "রেজিস্ট্রেশন লিংক", "account link", "অ্যাকাউন্ট লিংক")):
        _specific = ("অ্যাকাউন্ট তৈরি:", _REG)
    elif any(w in low for w in ("guide link", "guideline link",
            "গাইডলাইন লিংক", "গাইড লিংক", "video link",
            "ভিডিও লিংক", "tutorial link")):
        _specific = ("গাইড ভিডিও:", _GUIDE)
    if _specific and not _dl_problem:
        out = reply.rstrip() + "\n\n" + _specific[0] + " " + _specific[1]
        if _reselling_ctx:
            out += "\n\n" + LINKS_BLOCK
        return out
    if _work_links_asked(text, context) and not _dl_problem:
        if intent == "products_work":
            reply += "\n\nসব প্রোডাক্ট এখানে দেখতে পারবেন: " + _SITE
        return reply.rstrip() + "\n\n" + LINKS_BLOCK
    if _dl_problem:
        # App download problem: ONLY the download link — no
        # register/guide/work pitch (live: 3-link pitch).
        return reply.rstrip() + "\nঅ্যাপ ডাউনলোড: " + _DL
    if ("pai nai" in low or "পাই নাই" in (text or "")) and (
            any(w in low for w in ("link", "লিংক", "download", "register"))
            or any(w in (context or "").lower() for w in
                   ("download", "register", "kaj", "কাজ"))):
        return reply + "\n\n" + LINKS_BLOCK
    if _explicit_join(text):
        if intent == "products_work":
            reply += "\n\nসব প্রোডাক্ট এখানে দেখতে পারবেন: " + _SITE
        return reply + "\n\n" + LINKS_BLOCK
    if intent in ("registration_help", "download_help"):
        # Section ask: only that section's correct link(s).
        for link in _INTENT_LINKS[intent]:
            reply = (reply.rstrip() + "\n" +
                     _LINK_LABELS.get(link, "লিংক:") + " " + link)
        return reply
    links = list(_INTENT_LINKS.get(intent, []))
    if intent == "delivery_charge":
        links = []  # charge answered directly, no link dump
    elif intent in ("product_buy", "product_price") or \
            is_availability_question(text):
        links = [_SITE]
    for link in links:
        if link not in reply:
            reply = (reply.rstrip() + "\n" +
                     _LINK_LABELS.get(link, "লিংক:") + " " + link)
    return reply


def _full_salam(text):
    """True ONLY when customer greeted with the FULL salam
    at the start: আসসালামু আলাইকুম / assalamu alaikum.
    Bare "salam/সালাম", or mentioning salam, is NOT full."""
    t = re.sub(r"^[^a-z\u0980-\u09ff]+", "", (text or "").lower())
    return bool(re.match(
        r"(আসসালামু\s+আলাইকুম|assalamu\s*alaikum|"
        r"assalamualaikum|as-salamu\s+alaikum)\b", t))


def _strip_salam_reply(reply):
    reply = re.sub(r"ওয়ালাইকুমুস\s+সালাম(\s+ওয়া\s+রাহমাতুল্লাহ)?[!।,]?\s*",
                   "", reply or "")
    reply = re.sub(r"ওয়ালাইকুম\s+আসসালাম[!।,]?\s*", "", reply)
    reply = re.sub(r"আসসালামু\s+আলাইকুম[!।,]?\s*", "", reply)
    return reply.strip(" \n,।")


def _apply_overrides(text, reply, context=""):
    """Walaikum ONLY if customer gave FULL salam first.
    link koi = exact links directly, never ask which link."""
    low = (text or "").lower()
    if not any(w in low for w in ("dashboard", "login", "order",
            "cart", "register link", "download link")) and \
            any(m in low or m in (text or "") for m in (
            "link koi", "লিংক কই", "link kothay", "লিংক কোথায়",
            "link ta den", "লিংকটা দেন", "link pathan",
            "লিংক পাঠান", "link den", "লিংক দেন")):
        reply = ("অ্যাপ ডাউনলোডের লিংক: " + _DL +
                 "\n\nঅ্যাকাউন্ট তৈরির লিংক: " + _REG)
    elif "?product=SKU-" in reply or any(
            reply.strip().endswith(x.strip()) for x in (
            EXACT_NOT_FOUND_REPLY, INVALID_SKU_REPLY)):
        return reply
    if _full_salam(text):
        reply = _strip_salam_reply(reply)
        if _is_pure(text, _PURE_PHRASES["greeting"]):
            return ("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। কেমন আছেন? "
                    "TawZoon নিয়ে কি জানতে চান?")
        return "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ।\n" + reply
    return _strip_salam_reply(reply)


def _is_correction(text):
    """Memory-summary marker only (never writes a reply):
    remember that the customer corrected us, for AI context."""
    low = (text or "").lower()
    return any(m in low for m in (
        "bhul bujh", "vul bujh", "ভুল বুঝ", "na bhai", "না ভাই",
        "oita na", "ওইটা না", "ami bolchi", "আমি বলছি",
        "bujho nai", "বুঝো নাই", "vul reply", "ভুল রিপ্লাই"))

# Explicit join/start gate ONLY (link appending + no-pitch
# validation). It never writes a reply: conversation is AI.
_EXPLICIT_JOIN = ("kaj korte chai", "কাজ করতে চাই", "kaj chai",
                  "কাজ চাই", "join korte", "join korbo", "যোগ দিতে",
                  "যোগ দিব", "shuru korte", "শুরু করতে",
                  "kivabe shuru", "কিভাবে শুরু", "কীভাবে শুরু",
                  "account khul", "অ্যাকাউন্ট খুল", "register",
                  "রেজিস্ট্রেশন",
                  "office e giye kaj", "অফিসে গিয়ে কাজ",
                  "office theke kaj", "অফিস থেকে কাজ",
                  "kaj shuru", "কাজ শুরু", "reseller hote",
                  "রিসেলার হতে", "moderator hote", "মডারেটর হতে",
                  "ami kaj korte cai", "kaj korte cai",
                  "kivabe kaj", "কিভাবে কাজ", "কীভাবে কাজ",
                  "kaj kivabe", "কাজ কিভাবে", "কাজ কীভাবে",
                  "app kothay", "অ্যাপ কোথায়", "app কোথায়", "অ্যাপ kothay", "app pabo", "অ্যাপ পাবো",
                  "অ্যাপ পাব", "app ta kothay", "download kothay",
                  "ডাউনলোড কোথায়", "download kivabe", "ডাউনলোড কিভাবে",
                  "link abar", "লিংক আবার", "link pai nai",
                  "লিংক পাই নাই", "app link", "অ্যাপ লিংক")

_WORK_HOW = ("কিভাবে", "কীভাবে", "kivabe", "ki vabe", "ki bhabe")
_NOT_WORK_HOW = ("order", "অর্ডার", "payment", "পেমেন্ট", "login",
                 "লগইন", "dashboard", "ড্যাশবোর্ড", "withdraw",
                 "উইথড্র", "balance", "ব্যালেন্স", "delivery",
                 "ডেলিভারি", "office", "অফিস", "product", "প্রোডাক্ট",
                 "dam", "দাম", "price", "marketing", "মার্কেটিং",
                 "post", "পোস্ট", "sell", "বিক্রি", "customer",
                 "কাস্টমার", "return", "ফেরত", "password", "পাসওয়ার্ড")
# Reseller interest from meaning/context (Sha Ali 16 Dec
# 00:01): not only 'কিভাবে' — interest understood => same
# reply download+register+guide once, no repeated asking.
_INTEREST_WORDS = (
    "আগ্রহী", "আগ্রহ আছে", "কাজে আগ্রহ", "agrohi", "agroho",
    "interested", "interest ache", "interest ase",
    "details jante chai", "details jante", "details janbo", "aro details", "আরো বিস্তারিত", "বিস্তারিত জানতে চাই", "details den", "details din",
    "bistarito jante", "bistarito janbo", "bistarito den",
    "বিস্তারিত জানতে", "বিস্তারিত জানবো", "বিস্তারিত দেন",
    "ডিটেইলস জানতে", "ডিটেইলস দেন", "details chai",
    "income kora jabe", "income korte parbo", "income hobe",
    "ইনকাম করা যাবে", "ইনকাম করতে পারবো", "ইনকাম হবে",
    "earn korte", "earning", "taka kamano", "টাকা কামানো",
    "ay kora jabe", "আয় করা যাবে", "ay korte", "আয় করতে",
    "lab hobe", "লাভ হবে", "profit hobe", "commission koto",
    "কমিশন কত", "koto income", "কত ইনকাম", "koto ay", "কত আয়",
    "bari bose kaj", "bashay bose kaj", "বাসায় বসে কাজ",
    "বাড়িতে বসে কাজ", "online kaj ache", "online kaj ase",
    "অনলাইন কাজ আছে", "kaj ache", "kaj ase", "কাজ আছে",
    "kaj pawa jabe", "কাজ পাওয়া যাবে", "lok niben", "লোক নিবেন",
    "reseller niben", "রিসেলার নিবেন", "part time kaj",
    "student kaj", "ছাত্র কাজ", "kajer details", "কাজের বিস্তারিত",
    "kaj somporke jante", "কাজ সম্পর্কে জানতে",
    "reselling somporke", "রিসেলিং সম্পর্কে",
    "kajta ki", "কাজটা কি", "কাজটা কী", "kaj ki rokom",
    "কাজ কি রকম", "কাজ কেমন", "kaj kemon")
_NOT_INTEREST = (
    "order", "অর্ডার", "product", "প্রোডাক্ট", "dam koto", "দাম কত",
    "price", "hoodie", "হুডি", "delivery charge", "ডেলিভারি চার্জ",
    "download hocche na", "ডাউনলোড হচ্ছে না", "install hocche na",
    "office kothay", "অফিস কোথায়", "balance", "ব্যালেন্স",
    "withdraw", "উইথড্র", "dashboard", "ড্যাশবোর্ড")
def _reseller_interest(text="", context=""):
    low = (text or "").lower()
    if any(m in low for m in ("download hocche na",
            "ডাউনলোড হচ্ছে না", "install hocche na",
            "download korte parsi na", "ডাউনলোড করতে পারছি না")):
        return False
    strong = any(w in low for w in (
        "আগ্রহী", "agrohi", "interested", "income", "ইনকাম",
        "earn", "আয়", "resell", "রিসেল", "kaj", "কাজ", "join"))
    if any(w in low for w in _NOT_INTEREST) and not strong:
        return False
    if any(w in low for w in _INTEREST_WORDS):
        return True
    cust_ctx = " ".join(ln for ln in (context or "").splitlines()
                        if ln.startswith("customer:")).lower()
    if len(low.split()) <= 4 and any(w in low for w in (
            "details", "বিস্তারিত", "ডিটেইলস", "bistarito",
            "aro jan", "আরো জান", "ji", "জি", "tarpor", "তারপর")) \
            and any(w in cust_ctx for w in (
                "kaj", "কাজ", "resell", "রিসেল", "income", "ইনকাম",
                "join", "agrohi", "আগ্রহী", "interested")):
        return True
    return False

def _work_links_asked(text, context=""):
    """How/work/join/start/app-where intent -> 3 links in SAME
    reply (live defect: 'কিভাবে'/'app কোথায় পাবো' got 'download
    easily' with no link). Bare how in a work context counts;
    order/payment/login/office how does not."""
    if _video_link_only_asked(text):
        return False  # only the guide video, no work block
    low = (text or "").lower(); ctx = (context or "").lower()
    if detect_intent(text) == "order_help":
        return False  # order how = steps, never work pitch
    if _explicit_join(text) or _reseller_interest(text, context):
        return True
    if any(w in low for w in ("dashboard", "ড্যাশবোর্ড", "login",
            "লগইন", "cart", "কার্ট", "orders", "profile", "balance")):
        return False
    if any(w in low for w in ("app kothay", "অ্যাপ কোথায়", "app কোথায়",
            "অ্যাপ kothay", "app pabo",
            "অ্যাপ পাবো", "অ্যাপ পাব", "download kothay",
            "ডাউনলোড কোথায়", "app link", "অ্যাপ লিংক",
            "link abar", "লিংক আবার", "link pai nai", "লিংক পাই নাই",
            "link den", "link din", "link ta din", "link ta den",
            "link daw", "link dao", "link pathao", "link chai",
            "লিংক দেন", "লিংক দিন", "লিংকটা দিন", "লিংক চাই",
            "bujhtesi na", "বুঝতেছি না", "comment korsilen",
            "কমেন্ট করছিলেন", "knock disilen", "নক দিছিলেন",
            "kivabe korbo", "কিভাবে করবো")):
        return True
    if any(w in low for w in _WORK_HOW):
        if any(w in low for w in ("kaj", "কাজ", "resell", "রিসেল",
                "join", "shuru", "শুরু", "app", "অ্যাপ", "download",
                "ডাউনলোড", "register", "রেজিস্ট্রেশন", "account",
                "অ্যাকাউন্ট", "income", "ইনকাম")):
            return True
        # Bare 'কিভাবে?' after work/reselling/app talk = how to start.
        if len(low.split()) <= 4 and not any(
                w in low for w in _NOT_WORK_HOW) and any(
                w in ctx for w in ("kaj", "কাজ", "resell", "রিসেল",
                "app", "অ্যাপ", "download", "ডাউনলোড", "register",
                "রেজিস্ট্রেশন", "income", "ইনকাম", "join")):
            return True
        # No context yet (first message 'কিভাবে কাজ করবো' handled
        # above; bare 'কিভাবে' alone is a start hint here).
        if low.strip(" ?।!.") in _WORK_HOW:
            return True
    return False

def _explicit_join(text):
    low = (text or "").lower()
    return any(w in low for w in _EXPLICIT_JOIN)


def _office_work_text(text):
    """Office AND work asked, text or voice transcript —
    both parts must be answered (Mohammadpur + reselling/
    reference). Explicit join/start is not this."""
    low = (text or "").lower()
    if _explicit_join(text):
        return False
    return any(w in low for w in ("office", "অফিস", "ofis")) and \
        any(w in low for w in (
            "ki kaj", "কি কাজ", "কী কাজ", "kaj koren", "কাজ করেন",
            "kaj hoy", "কাজ হয়", "ki koren", "কি করেন",
            "ekhane", "এখানে", "apnara", "আপনারা", "kaj ki",
            "কাজ কি", "ki hoy", "কি হয়", "কী হয়", "resell",
            "রিসেল", "kajer", "কাজের"))


_REFERENCE_INCOME_REPLY = (
    "আপনার রেফারেল লিংক দিয়ে কেউ যোগ দিয়ে টিমে কাজ করলে, "
    "টিমের বিক্রি থেকে কমিশন আপনার অ্যাকাউন্টে যোগ হবে। "
    "ড্যাশবোর্ডের রেফারেল অংশে আপনার কোড, শেয়ার লিংক আর "
    "রেফারেল ইনকাম দেখতে পারবেন।")
_BALANCE_REPLY = (
    "ড্যাশবোর্ডে ঢুকলেই আপনার ব্যালেন্স দেখতে পারবেন। "
    "ওখানে মোট কমিশন, মোট উত্তোলন আর পেন্ডিং উত্তোলনও "
    "দেখা যাবে।")


def _reference_income_ask(text, intent=""):
    low = (text or "").lower()
    return intent in ("reference", "referral_help") or any(
        m in low for m in ("reference income", "referral income",
                           "রেফারেন্স ইনকাম", "রেফারেল ইনকাম",
                           "reference theke income",
                           "referral theke income"))


def _guard_reply(text, reply, context=""):
    """Last guard before sending: an office+work answer that
    omits the work (or is only a generic sorry, live voice
    defect) is completed with the known fact; a madam/sir
    correction reply that blames the customer becomes the
    clean acknowledgement. Everything else passes through."""
    if _delivery_charge_ask(text) and _cod_ask(text) and \
            not (_delivery_charge_complete(reply)
                 and _cod_complete(reply)):
        # 22 Dec live: delivery+COD together got only delivery.
        return DELIVERY_COD_REPLY
    if (_delivery_charge_ask(text)
            or detect_intent(text) == "delivery_charge") and \
            not _delivery_charge_complete(reply):
        # Live truncation "ঢাকার বাইরে, ম্যাম।" (120 missing):
        # incomplete delivery answer -> direct fact whole.
        return DELIVERY_CHARGE_REPLY
    if _cod_ask(text) and not _cod_complete(reply):
        return COD_REPLY
    if _total_ask(text) and not _total_complete(reply, text, context):
        # 22 Dec live: total ask got details-ask, no total.
        return _total_reply(text, context) or reply
    if _office_work_text(text):
        if "মোহাম্মদপুর" in reply and any(
                w in reply for w in ("রিসেলিং", "রেফারেন্স")):
            return reply
        if "মোহাম্মদপুর" in reply:
            return reply.rstrip() + \
                " এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।"
        return intent_reply("office_help")
    _want = _title_correction(text)
    if _want and (any(m in reply for m in (
            "আগে বলেননি", "আগে বলেন নাই", "বলেননি কেন",
            "বলেন নাই কেন", "বলা উচিত ছিল", "আপনার ভুল",
            "আপনি ভুল বলেছেন", "জানাননি কেন"))
            or re.search(r"(?:আপনাকে[^।]{0,40})?(?:আর\s+)?কখনো"
                         r"[^।]{0,40}(?:বলা|ডাকা)\s+হবে\s+না"
                         r"|আপনাকে\s+আর\s+(?:বলব|ডাকব)\s+না",
                         reply or "")):
        # Wrong semantics ("আপনাকে আর কখনো বলা হবে না") or
        # blame: clean acknowledgement only.
        return (f"ঠিক আছে, এখন থেকে {_want} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    if _reference_income_ask(text, detect_intent(text)) and (
            any(m in reply for m in (
                "চেক করে জানাচ্ছি", "দেখে বলছি", "দেখে জানাচ্ছি",
                "জেনে জানাচ্ছি", "জেনে বলছি", "অপেক্ষা করুন",
                "পরে জানাচ্ছি", "পরে জানাব"))
            or not any(w in reply for w in (
                "রেফারেল", "রেফারেন্স", "কমিশন", "টিম"))):
        # Known fact: direct answer, never a stall.
        return _REFERENCE_INCOME_REPLY
    if ("balance" in (text or "").lower()
            or "ব্যালেন্স" in (text or "")) and re.search(
            r"(?:লিংকে|ড্যাশবোর্ডে|অংশে|পেজে)\s*।\s*$",
            reply or ""):
        return _BALANCE_REPLY
    return reply

_AI_DOWN = ("একটু চেক করে জানাচ্ছি।",
            "দাঁড়ান, বিষয়টা দেখে বলছি।",
            "এক মিনিট, ঠিকটা জেনে জানাচ্ছি।")
def _ai_down_fallback(context=""):
    """Providers down: one short honest line, varied — never a
    saved pitch/FAQ/clarify template."""
    return _AI_DOWN[(context or "").count("business:") % len(_AI_DOWN)]


def _known_topic_fallback(text, intent, context=""):
    """AI truly unavailable: known facts still get a strong
    direct answer (Sha Ali 15 Dec evening: weak stall replies
    after strict validation). Only unknown topics stall.
    Returns None when no known-topic answer fits."""
    low = (text or "").lower()
    ctx = (context or "").lower()
    if intent == "order_help":
        return intent_reply("order_help")
    if _work_links_asked(text, context):
        return ("রিসেলিং কাজটা শুরু করা সহজ। নিচের লিংক থেকে "
                "প্রথমে অ্যাপটা ডাউনলোড করে অ্যাকাউন্ট তৈরি করুন, "
                "তারপর গাইড ভিডিওটা দেখলেই বুঝে যাবেন।")
    if _delivery_charge_ask(text) and _cod_ask(text):
        return DELIVERY_COD_REPLY
    if _total_ask(text):
        total_reply = _total_reply(text, context)
        if total_reply:
            return total_reply
    if intent == "cod_help" or _cod_ask(text):
        return COD_REPLY
    if intent == "delivery_charge":
        return intent_reply("delivery_charge")
    if intent == "download_help" or any(m in low for m in (
            "download hocche na", "download korte parsi na",
            "install hocche na", "ডাউনলোড হচ্ছে না",
            "ডাউনলোড করতে পারছি না")):
        return intent_reply("download_help")
    _want = _title_correction(text)
    if _want:
        return (f"ঠিক আছে, এখন থেকে {_want} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    if _reference_income_ask(text, intent):
        return _REFERENCE_INCOME_REPLY
    if intent == "balance_income" or "balance" in low \
            or "ব্যালেন্স" in (text or ""):
        return _BALANCE_REPLY
    if "hoodie" in low or "হুডি" in (text or ""):
        return ("হুডির দাম ডিজাইন অনুযায়ী আলাদা হয়, তাই কোন "
                "হুডিটা নিতে চান সেটার ছবি, নাম বা কোডটা "
                "পাঠাবেন? পেলেই ওইটার সঠিক দাম, সাইজ আর লিংক "
                "জানিয়ে দিচ্ছি।")
    if intent in ("product_buy","product_price","products_list","all_products"):
        return ("কোন প্রোডাক্টটা নিতে চান সেটার ছবি, নাম বা কোডটা "
                "পাঠাবেন? পেলেই ওইটার সঠিক দাম আর লিংক জানিয়ে "
                "দিচ্ছি। নিজে দেখতে চাইলে এখান থেকে খুঁজতে পারবেন: "
                "https://tawzoon.ai.studio/")
    if intent == "office_help" or _office_work_text(text):
        return intent_reply("office_help")
    if any(m in low for m in ("assa bujsi", "accha bujhsi",
            "আচ্ছা বুঝছি", "akhone ki", "ekhon ki hoy",
            "এখন কি হয়", "এখন কী হয়")):
        if any(w in ctx for w in ("hoodie", "হুডি", "product",
                                  "প্রোডাক্ট", "dam", "দাম")):
            return ("এখন প্রোডাক্টটার ছবি, নাম বা কোডটা পাঠাবেন, "
                    "নাকি অন্য কিছু জানতে চান?")
        return "এখন কোনটা জানতে চান, নাকি অন্য কিছু নিয়ে বলবেন?"
    if any(m in low for m in ("bujlam na", "bujhlam na",
            "বুঝলাম না", "বুঝি নাই")):
        return ("সহজ করে আবার বলছি, আগের কথাটার কোন অংশটা "
                "আবার বুঝিয়ে বলব?")
    if any(m in low for m in ("malik ke","owner ke","মালিক কে","founder ke")):
        return "TawZoon-এর মালিক শা আলী। আর কিছু জানতে চাইলে বলবেন।"
    if intent == "customer_return" or any(m in low for m in (
            "ferot dile","return dile","ফেরত দিলে","na nile ki hobe",
            "না নিলে কী হবে","refuse korle")):
        return ("কাস্টমার প্রোডাক্ট না নিলে বা ফেরত দিলে ওই অর্ডারের "
                "ডেলিভারি চার্জটা আপনাকে বহন করতে হবে, কোম্পানি "
                "বহন করবে না। অর্ডারটা ডেলিভারি হয়েছে কিনা আর "
                "অর্ডার নাম্বারটা জানালে দেখে জানাচ্ছি।")
    _frustration = (text or "").strip().lower().strip("!.। ") in (
        "kisu","kichu","na","faltu","jotosob","baje","dhur",
        "khub baje service","faltu service","কিছু","না","ফালতু")
    if _frustration:
        if any(w in ctx for w in ("hoodie","হুডি","product","প্রোডাক্ট")):
            return ("দুঃখিত, ঠিকমতো বুঝতে পারি নাই। কোন প্রোডাক্টটা "
                    "নিয়ে বলছিলেন, ছবি, নাম বা কোডটা পাঠাবেন?")
        _turn = globals().get("_FRUSTRATION_TURN", 0)
        globals()["_FRUSTRATION_TURN"] = _turn + 1
        return (
            "দুঃখিত, কোন বিষয়টা নিয়ে বলছেন একটু নির্দিষ্ট করে বলবেন?",
            "ঠিক আছে, রাগ করবেন না। কোন জায়গাটায় সমস্যা হচ্ছে বলুন, দেখছি।",
            "বুঝতে পারছি, ভালো লাগে নাই। ঠিক কোনটা জানতে চান বলুন তো?",
            "আচ্ছা, আমি শুনছি। প্রোডাক্ট, অর্ডার নাকি কাজ — কোনটা নিয়ে বলবেন?",
            "দুঃখিত, আবার বলুন তো কোন বিষয়ে সাহায্য লাগবে?",
        )[_turn % 5]
    if any(m in low for m in ("k apny", "ke apni", "কে আপনি",
            "tumi ki ai", "মানুষ নাকি", "manush naki")):
        return ("আমি TawZoon-এর এজেন্ট, আপনার কথা শুনে "
                "সাহায্য করছি। বলুন, কী জানতে চান?")
    return None


def build_reply(text, has_image=False, image_bytes=None, image_mime=None, context=""):
    """AI-first conversation (Sha Ali 15 Dec: no rules here/
    there — AI understands the customer's words + context and
    replies short, human, in its own wording).

    Deterministic ONLY: exact product/SKU/picture search +
    selling price + exact link (find_product_reply), exact
    salam (override), order steps / emergency facts, human
    handoff reply + manual pause gate (handler), duplicate/claim,
    and exact link appending (_with_links). Greeting, identity,
    bujlam/mane, office, scolding, frustration, outside topic,
    correction, category price and every FAQ topic go to the
    AI with full context + facts; ai.validate_reply enforces
    short/varied-address/agent/sorry/office/no-pitch/link rules.
    AI down: one short honest check-kore-janacchi, varied.
    """
    product_reply, shot_info = _find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime)
    if product_reply and has_image and (shot_info or {}).get(
            "second_eye_needed") and any(
            product_reply.strip().endswith(x.strip()) for x in (
            EXACT_NOT_FOUND_REPLY, PRODUCT_FALLBACK)):
        # OCR read nothing and exact visual search already ran
        # without an exact win. Second eye is a STRUCTURED
        # classification only: it may open the AI answer path
        # solely for a clear text/chat/logo/app picture. A
        # sellable/unclear item (or any free-form generic
        # reply) keeps exact-not-found — never "collection
        # available" for an absent product.
        clear = classify_clear_nonproduct_picture(
            image_bytes=image_bytes, image_mime=image_mime,
            caption=text)
        if _clear_nonproduct_info(clear):
            print("Second eye: clear text/logo/chat picture.",
                  flush=True)
            shot_info = clear
            product_reply = None
    if product_reply:
        return product_reply
    intent = detect_intent(text, has_image=has_image)
    if intent in _DETERMINISTIC_INTENTS:
        return intent_reply(intent)  # order steps/emergency facts
    if has_image:
        # Non-product screenshot (comment/chat/text/app/other):
        # AI reads the screenshot text + caption and answers in
        # that context — never exact-product-not-found. Product
        # photos never reach here (exact search above unchanged).
        visible = (shot_info or {}).get("visible_text") or ""
        seen_desc = (shot_info or {}).get("description") or ""
        if visible or seen_desc or (shot_info or {}).get("kind"):
            message = (
                "Customer sent a picture that is NOT a product "
                "photo (logo/brand mark, comment/chat/text/app "
                "screen or other picture). Look at it, read ALL "
                "visible text/logo/context in it, and "
                "answer the customer caption in that context, in "
                "Bangla, short and natural. Never say an exact "
                "product was not found, never invent a product, "
                "price or SKU. If they ask what products there "
                "are, say many kinds of products/categories are "
                "on TawZoon and the home link below shows them "
                "all; if the screenshot is about reselling/work "
                "interest, mention wholesale-rate reselling "
                "briefly. Write no links yourself.\n"
                f"Picture description: {seen_desc}\n"
                f"Screenshot text: {visible}\n"
                f"Customer caption: {text or '(no caption)'}")
        else:
            message = (text or "Customer sent this screenshot. "
                       "Explain in Bangla what this screen shows "
                       "and help with it.")
        reply, provider = get_ai_reply(
            message, image_bytes=image_bytes,
            image_mime=image_mime, context=context)
        if reply:
            print(f"Answered by {provider} (screenshot).", flush=True)
            out = _with_links(reply, intent, text, context)
            # Reselling-interest screenshot + products/work ask:
            # home link (above) plus the work links, as fits.
            ctx_all = (visible + " " + (text or "")).lower()
            if intent in ("products_list", "all_products",
                          "products_work") and any(
                    w in ctx_all for w in (
                        "রিসেল", "resell", "পাইকারি",
                        "কাজ করতে আগ্রহী", "kaj korte")) \
                    and _DL not in out:
                if _SITE not in out:
                    out = out.rstrip() + "\nসব প্রোডাক্ট এখানে দেখতে পারবেন: " + _SITE
                out = out.rstrip() + "\n\n" + LINKS_BLOCK
            return out
        return _with_links(_ai_down_fallback(context), intent, text, context)
    reply, provider = get_ai_reply(text, context=context)
    if reply:
        print(f"Answered by {provider} (intent={intent}).", flush=True)
        return _with_links(_guard_reply(text, reply, context),
                           intent, text, context)
    known = _known_topic_fallback(text, intent, context)
    if known:
        print(f"AI unavailable, known-topic answer (intent={intent}).")
        return _with_links(known, intent, text, context)
    print(f"AI unavailable, short honest fallback (intent={intent}).")
    return _with_links(_ai_down_fallback(context), intent, text, context)



def send_typing(recipient_id):
    if not PAGE_ACCESS_TOKEN: return
    try: requests.post(SEND_API_URL,params={"access_token":PAGE_ACCESS_TOKEN},json={"recipient":{"id":recipient_id},"sender_action":"typing_on"},timeout=10)
    except requests.RequestException: pass

def send_message(recipient_id,text):
    if not PAGE_ACCESS_TOKEN:
        print("PAGE_ACCESS_TOKEN not set — cannot send reply."); return False
    for _attempt in (1,2):
        try:
            response=requests.post(SEND_API_URL,params={"access_token":PAGE_ACCESS_TOKEN},json={"recipient":{"id":recipient_id},"message":{"text":text[:2000]}},timeout=15)
        except requests.RequestException as e:
            print(f"Could not reach Meta: {e}")
            if _attempt==1: time.sleep(1); continue
            return False
        if response.status_code==200: return True
        print(f"Meta refused ({response.status_code}): {response.text[:300]}")
        if response.status_code>=500 and _attempt==1:
            time.sleep(1); continue
        return False
    return False

if __name__=="__main__":
    if not VERIFY_TOKEN or not PAGE_ACCESS_TOKEN:
        print("ERROR: VERIFY_TOKEN and PAGE_ACCESS_TOKEN must be set."); sys.exit(1)
    print(f"TawZoon Messenger Bot starting... Page ID: {PAGE_ID}")
    warm_catalog_async()
    app.run(host="0.0.0.0",port=PORT)
