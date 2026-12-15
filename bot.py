# ============================================================
#  TawZoon Messenger Bot — updated 15 Dec 2026 mirroring
#  WhatsApp bot behaviour. Page ID 370627092795447.
#  Difference: Messenger DOES give WhatsApp 01337176925 for
#  human handoff / product buyer. Secrets env only.
# ============================================================
import hashlib, hmac, os, re, sys, threading, time
from collections import deque
import requests
from dotenv import load_dotenv
from flask import Flask, request
from ai import get_ai_reply, extract_screenshot_product_info, transcribe_audio
from product_search import (EXACT_NOT_FOUND_REPLY,
    FALLBACK_REPLY as PRODUCT_FALLBACK, INVALID_SKU_REPLY,
    extract_sku, format_product_reply, is_likely_product_query,
    normalize, search_live_product, search_live_product_result,
    visual_search_live, fetch_catalog, deterministic_pixel_scan)
from faq import detect_intent, intent_reply, faq_reply, LINKS_BLOCK
load_dotenv()
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN", "")
APP_SECRET = os.getenv("APP_SECRET", "")
PORT = int(os.getenv("PORT", "5000"))
PAGE_ID = "370627092795447"
SEND_API_URL = "https://graph.facebook.com/v21.0/me/messages"
WHATSAPP_NUMBER = "01337176925"
SEEN_MESSAGE_IDS = deque(maxlen=500)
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
FOLLOWUP_WAIT_SECONDS = 90
RECENT_TRIGGERS = {}
IMAGE_DEDUPE_TTL = 120
TEXT_DEDUPE_TTL = 30
RECENT_PRODUCT_REPLIES = {}
PRODUCT_REPLY_DEDUPE_TTL = 120
_SENDER_LOCKS = {}
_SENDER_LOCKS_GUARD = threading.Lock()
app = Flask(__name__)

def already_seen(mid):
    # Atomic: Meta retries a slow webhook in a parallel thread;
    # check-and-mark must not race or the retry double-replies.
    if not mid: return False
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

def extract_image_url(message):
    for a in message.get("attachments") or []:
        url=(a.get("payload") or {}).get("url")
        if url and a.get("type") in ("image","file","sticker",None):
            return url
    return None
def extract_audio_url(message):
    for a in message.get("attachments") or []:
        url=(a.get("payload") or {}).get("url")
        if url and a.get("type")=="audio":
            return url
    return None

def fetch_image_bytes(url):
    if not url: return None,None
    try:
        r=requests.get(url,timeout=15)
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
def _availability_duplicate(sender):
    now=time.time()
    if now-RECENT_AVAILABILITY.get(sender,0)<=90:
        return True
    RECENT_AVAILABILITY[sender]=now
    return False

RECENT_CONTEXT={}  # sender -> [(role,text,at)] last turns, 30 min
def _remember(sender,role,text):
    if not sender or not str(text or "").strip(): return
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=1800]
    turns.append((role,str(text).strip()[:300],time.time()))
    RECENT_CONTEXT[sender]=turns[-12:]
def _context_text(sender):
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=1800]
    lines=[f"{r}: {t}" for r,t,_ in turns[-10:]]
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
        if str(message.get("app_id"))=="1699271991830346": return
        rid=event.get("recipient",{}).get("id")
        if rid and rid!=PAGE_ID:
            if "bot on" in (message.get("text") or "").lower(): HUMAN_PAUSED.pop(rid,None)
            else: HUMAN_PAUSED[rid]=time.time()+60
        return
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
    with _sender_lock(sender):
        _handle_locked(sender,message,_claimed_state)

def _handle_locked(sender,message,claimed_state=None):
    if HUMAN_PAUSED.get(sender,0)>time.time(): return
    text=(message.get("text") or "").strip()
    _audio_url=extract_audio_url(message)
    if _audio_url and not text:
        _ab,_am=fetch_image_bytes(_audio_url)
        text=transcribe_audio(_ab,_am)
        print(f"Voice transcript: {text[:120]!r}",flush=True)
        if not text:
            send_message(sender,add_respect("ভয়েসটা ঠিকমতো শুনতে পাই নাই, আরেকবার পাঠাবেন?",customer_name(sender))); return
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
                    and time.time()-recent.get("answered_at",0)<=180 \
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
        send_message(sender,add_respect("আপনার মেসেজটি পেয়েছি। আপনি কি জানতে চাচ্ছেন একটু লিখে পাঠাবেন? তাহলে বুঝিয়ে দিতে পারব।",name)); return
    send_typing(sender)
    if is_image_followup(text) and not is_image:
        reply="ছবিটা এখনো পাই নাই স্যার। প্রোডাক্টের ছবিটা আবার পাঠাবেন? ছবি পেলেই নাম, কোড আর দাম জানিয়ে দিচ্ছি।"
        send_message(sender,add_respect(reply,name)); return
    try:
        _ctx=_context_text(sender)
        _remember(sender,"customer",text or "[product photo]")
        reply=build_reply(text,has_image=is_image,image_bytes=image_bytes,image_mime=image_mime,image_url=image_url or recent_image_url,context=_ctx)
    except Exception:
        # Claimer must always send the one reply; other handlers
        # have already suppressed themselves for this picture.
        reply=EXACT_NOT_FOUND_REPLY if is_image else faq_reply(text)
    intent=detect_intent(text,has_image=is_image)
    if intent in ("kaj_reseller","moderator","salary","money","team","reference","products_work") and not is_availability_question(text):
        if LINKS_BLOCK not in reply:
            reply=re.sub(r"https?://\S+","",reply); reply=re.sub(r"\n*প্রথমে অ্যাপ.*","",reply,flags=re.S).strip()+"\n\n"+LINKS_BLOCK
        LINKS_SENT.add(sender)
    if "tawzoon.ai.studio/download" in reply: LINKS_SENT.add(sender)
    low=text.lower()
    reply=_apply_overrides(text,reply,_ctx)
    # Messenger difference: product buyer gets WhatsApp number
    _product_picture = ("?product=SKU-" in reply or reply.strip() in
        (PRODUCT_FALLBACK.strip(),EXACT_NOT_FOUND_REPLY.strip(),INVALID_SKU_REPLY.strip()))
    if (_product_picture or intent=="product_buy" or any(w in low for w in ("kinbo","kinte chai","nite chai","কিনব","কিনতে চাই"))) and WHATSAPP_NUMBER not in reply:
        reply=reply.rstrip()+"\nস্যার, এই নাম্বারে কথা বলুন, আপনার প্রোডাক্টটা দ্রুত ডেলিভারি হয়ে যাবে: "+WHATSAPP_NUMBER
    if is_image and _state is not None:
        # Mark THIS picture answered, not whatever newer picture
        # may have registered while the search was running.
        with _STATE_LOCK:
            _state["state"]="answered"; _state["answered_at"]=time.time()
    if intent=="human_handoff": HUMAN_PAUSED[sender]=time.time()+60
    _remember(sender,"business",reply)
    if reply.startswith("ওয়ালাইকুমুস সালাম") or "whatsapp.com/channel" in reply:
        send_message(sender,reply)
    else:
        send_message(sender,add_respect(reply,name))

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


def add_respect(reply, name):
    # Never address customer by name; only Hello Sir/Ma'am prefix.
    # Keep owner name শাহ আলী when answering who the owner is.
    reply = reply.replace("শাহ আলী", "শা আলী")  # owner: Sha Ali, no H
    owner = "শা আলী" in reply and "মালিক" in reply
    if not owner:
        reply = re.sub(r"শা আলী,?\s*", "", reply)
    reply = re.sub(r"Ша Али!?\s*", "", reply)
    reply = re.sub(r"আসসালাম[ু] আলাইকুম[!।,]?\s*", "", reply)
    reply = re.sub(r"ওয়ালাইকুম আসসালাম[!।,]?\s*", "", reply)
    reply = re.sub(r"^(হ্যালো\s*)?(স্যার|ম্যাম)[!।,]?\s*", "", reply.strip())
    reply = re.sub(r"([\u0980-\u09FF]+\s+){1,2}(স্যার|ম্যাম)", "", reply) if not owner else reply
    title = "ম্যাম" if any(h in (name or "").lower() for h in FEMALE_HINTS) else "স্যার"
    if WHATSAPP_NUMBER in reply:
        # Messenger handoff/buyer: keep full text incl. number
        return f"হ্যালো {title}, " + reply.strip()
    if "কোন প্রোডাক্টটা" in reply or "?product=SKU-" in reply or "tawzoon.ai.studio/dashboard" in reply \
            or "tawzoon.ai.studio/orders" in reply \
            or "tawzoon.ai.studio/cart" in reply \
            or "tawzoon.ai.studio/login" in reply:
        # Exact product / one-click section reply: keep every
        # detail and the single correct link, only add respect.
        return f"হ্যালো {title}, " + reply.strip()
    url_lines = [ln.strip() for ln in reply.splitlines()
                 if ln.strip().startswith(("http://", "https://"))]
    if url_lines and "প্রথমে অ্যাপটা" not in reply:
        reply = "\n".join(ln for ln in reply.splitlines()
                          if ln.strip() not in url_lines)
    parts = reply.split("\n\nপ্রথমে অ্যাপটা")
    body = parts[0].strip()
    sents = re.split(r"(?<=[।!?])\s+", body)
    body = " ".join(sents[:3]).strip()
    reply = body + (("\n\nপ্রথমে অ্যাপটা" + parts[1]) if len(parts) > 1 else "")
    if url_lines and "প্রথমে অ্যাপটা" not in reply:
        reply = reply.rstrip() + "\n" + "\n".join(url_lines)
    reply = re.sub(r",\s*([?!।])", r"\1", reply)
    reply = re.sub(r"\s+([?!।])", r"\1", reply)
    reply = re.sub(r"।+", "।", reply)
    reply = re.sub(r"^[\s,।!]+", "", reply)
    return f"হ্যালো {title}, " + reply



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
    "income_history",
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
        if label:
            lines.append("- " + label)
    return ("ছবিটাতে কয়েকটা প্রোডাক্ট দেখা যাচ্ছে। কোন প্রোডাক্টটা "
            "জানতে চান, সেটার নাম বা কোডটা লিখে পাঠাবেন?\n"
            + "\n".join(lines))


_SCREEN_HELP = ("bujhi na", "bujhina", "বুঝি না", "বুঝতেছি না",
                "help", "সাহায্য", "problem", "সমস্যা", "error",
                "dashboard", "ড্যাশবোর্ড", "kivabe", "কিভাবে",
                "ki korbo", "কি করব", "screen", "স্ক্রিন")


def _second_pass_product(image_bytes, image_mime, keywords=()):
    """Deterministic category/pixel retry (alternate bands /
    compression). Round 4 maroon: OCR said app/other, visual
    never ran, AI pitched generically. This pass depends on
    neither OCR nor the visual API. Exact product or None."""
    try:
        product = deterministic_pixel_scan(
            image_bytes, image_mime, keywords=keywords)
    except Exception as exc:
        print(f"Second-pass scan failed: {exc}", flush=True)
        return None
    return format_product_reply(product) if product else None


def _visual_then_second_pass(image_bytes, image_mime):
    """Visual search; on fail/exception, deterministic retry.
    Returns (reply_or_None, status)."""
    status, keywords = "unavailable", []
    try:
        status, product, keywords = visual_search_live(
            image_bytes, image_mime)
        if status == "found" and product:
            return format_product_reply(product), status
    except Exception as exc:
        print(f"Visual search failed: {exc}", flush=True)
    reply = _second_pass_product(image_bytes, image_mime, keywords)
    return reply, status


def find_product_reply(text, has_image=False, image_bytes=None,
                       image_mime=None, image_url=None):
    """Exact live product reply, invalid-code reply, fallback, or None.

    Screenshot/photo order (Sha Ali: screenshot must be understood):
    1. caption SKU, then caption exact title;
    2. vision OCR of the screenshot — visible SKU first, then the
       visible exact title (main product; several products with no
       clear main one -> ask which, never guess);
    3. site visual search, exact match only.
    A similar product is never claimed at any step. An app/other
    screenshot (no product for sale) returns None so the AI layer
    answers from what the screenshot shows.
    Name/SKU/plain digits/link text: live public product endpoints.
    None = not a product query; normal FAQ/AI flow continues.
    """
    low = (text or "").lower()
    sku = extract_sku(text)
    if has_image:
        if sku:
            status, product = search_live_product_result(text)
            if status == "found" and product:
                return format_product_reply(product)
            if status == "not_found":
                return INVALID_SKU_REPLY
        elif len((text or "").split()) >= 2 and not is_image_followup(text) \
                and is_likely_product_query(text) \
                and detect_intent(text, has_image=True) not in _PROTECTED_INTENTS:
            reply = _strict_name_reply(text)
            if reply:
                return reply
        try:
            info = extract_screenshot_product_info(
                image_bytes=image_bytes, image_mime=image_mime,
                caption=text, image_url=image_url) or {}
        except Exception as exc:
            print(f"Screenshot OCR failed: {exc}", flush=True)
            info = {}
        if info.get("kind") in ("app_ui", "other") and not (
                info.get("sku") or info.get("name")
                or info.get("candidates")):
            # OCR app/other is NOT proof (round 4 maroon product
            # screenshot misclassified -> generic AI pitch, no
            # SKU/link). Deterministic search decides first.
            reply, _status = _visual_then_second_pass(
                image_bytes, image_mime)
            if reply:
                return reply
            low_caption = (text or "").lower()
            if any(w in low_caption for w in _SCREEN_HELP) \
                    and not is_image_followup(text):
                return None  # genuine screen-help: AI explains it
            return EXACT_NOT_FOUND_REPLY
        if info.get("ambiguous"):
            cand_skus = {c["sku"] for c in info.get("candidates") or []
                          if c.get("sku")}
            if len(cand_skus) == 1:
                # Grid of colour variants of ONE product: the
                # visible SKU is the answer, never ask/not-found.
                reply = _strict_sku_reply(cand_skus.pop())
                if reply:
                    return reply
            # Several products: try exact visual/category match
            # first; ask which only if that also fails.
            reply, _status = _visual_then_second_pass(
                image_bytes, image_mime)
            if reply:
                return reply
            return _ambiguous_screenshot_reply(info.get("candidates") or [])
        if info.get("sku"):
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply
            # Visible code not in TawZoon (or misread): try the
            # visible title, then visual — still exact only.
        if info.get("name") and not info.get("name_truncated"):
            reply = _strict_name_reply(info["name"])
            if reply:
                return reply
        reply, status = _visual_then_second_pass(
            image_bytes, image_mime)
        if reply:
            return reply
        # STRICT: detected keywords / extracted names must never
        # claim a similar product as the pictured one. Final
        # fallback is exact-not-found + home (+ WhatsApp number
        # appended by the caller) — never a generic AI pitch.
        if not image_bytes:
            return PRODUCT_FALLBACK
        return EXACT_NOT_FOUND_REPLY
    if sku:
        status, product = search_live_product_result(text)
        if status == "found" and product:
            return format_product_reply(product)
        if status == "not_found":
            return INVALID_SKU_REPLY
        return PRODUCT_FALLBACK
    if any(word in low for word in _PROTECTED_TEXT):
        return None
    if detect_intent(text, has_image=has_image) in _PROTECTED_INTENTS:
        return None
    if not is_likely_product_query(text):
        return None
    status, product = search_live_product_result(text)
    if status == "found" and product:
        return format_product_reply(product)
    cues = ("dam", "price", "kinbo", "kinte", "nite chai", "nibo",
            "product", "দাম", "কিনব", "কিনতে", "নিতে চাই", "প্রোডাক্ট", "পণ্য")
    if any(cue in low for cue in cues):
        return PRODUCT_FALLBACK
    return None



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
                 ORDERS_LINK as _ORDERS, CART_LINK as _CART)
_INTENT_LINKS = {
    "registration_help": [_REG, _GUIDE], "download_help": [_DL],
    "app_help": [_GUIDE], "marketing": [_DASH],
    "dashboard_help": [_DASH], "balance_income": [_DASH],
    "withdraw": [_DASH], "courses_help": [_DASH],
    "campaign_video": [_DASH], "notifications_help": [_DASH],
    "profile_account": [_DASH], "create_website": [_DASH],
    "referral_help": [_DASH], "income_history": [_DASH],
    "support_help": [_DASH], "orders_tracking": [_ORDERS],
    "cart_checkout": [_CART], "login_help": [_LOGIN],
    "products_list": [_SITE], "all_products": [_SITE],
    "categories_help": [_SITE], "favorites_help": [_SITE],
    "home_shop": [_SITE],
}
_WORK_LINK_INTENTS = {"kaj_reseller", "moderator", "salary", "money",
                      "team", "reference", "products_work"}
_DETERMINISTIC_INTENTS = {"human_handoff", "order_help", "emergency"}
_PURE_PHRASES = {
    "greeting": ("assalamu alaikum", "assalamualaikum", "আসসালামু আলাইকুম",
                 "salam", "সালাম", "hello", "হ্যালো", "hi", "হাই", "hey"),
    "thanks": ("thank you", "thanks", "ধন্যবাদ", "dhonnobad",
               "শুকরিয়া", "shukriya", "onek dhonnobad", "অনেক ধন্যবাদ"),
    "smalltalk": ("কেমন আছেন", "kemon achen", "kemon asen", "kamon asen",
                  "kamon achen", "কেমন আছো", "kemon acho", "how are you",
                  "how r you", "কি খবর", "ki khobor", "ভালো আছেন",
                  "bhalo achen", "শুভ সকাল", "শুভ রাত্রি", "good morning",
                  "good night", "আল্লাহ হাফেজ", "allah hafez", "bye",
                  "বিদায়", "আপনার নাম কি", "apnar nam ki", "কে আপনি",
                  "ke apni", "কি করেন", "ki koren"),
}
_ACK_ONLY = {"ok", "okay", "hmm", "acha", "আচ্ছা", "ঠিক আছে", "thik ache",
             "হুম", "👍"}


def _is_pure(text, phrases):
    """True when the message is ONLY those phrases (a greeting
    plus a real question is not pure and must reach the AI)."""
    rest = " " + re.sub(r"[^\w\u0980-\u09ff ]", " ",
                        (text or "").lower()) + " "
    for p in sorted(phrases, key=len, reverse=True):
        rest = rest.replace(" " + p + " ", " ")
    return not rest.strip()


def _with_links(reply, intent):
    if intent in _WORK_LINK_INTENTS:
        if LINKS_BLOCK in reply:
            return reply
        reply = re.sub(r"https?://\S+", "", reply)
        reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S).strip()
        if intent == "products_work":
            reply += "\n\nসব প্রোডাক্ট এখানে দেখতে পারবেন:\n" + _SITE
        return reply + "\n\n" + LINKS_BLOCK
    for link in _INTENT_LINKS.get(intent, []):
        if link not in reply:
            reply = reply.rstrip() + "\n" + link
    return reply


def _apply_overrides(text, reply, context=""):
    """Narrow trained overrides. Each fires only when the customer
    actually asked that thing — a keyword inside a longer question
    must never replace the answer to their real question. Exact
    product replies always win."""
    if "?product=SKU-" in reply or reply.strip() in (
            EXACT_NOT_FOUND_REPLY.strip(), INVALID_SKU_REPLY.strip()):
        return reply
    low = (text or "").lower()
    salam = any(w in low for w in ("assalamu", "salam")) or \
        "আসসালামু" in text or "সালাম" in text
    if any(w in low for w in ("অনুমোদন", "ভেরিফাই", "approve")) and any(
            w in low for w in ("kobe", "কবে", "hobe", "হবে", "korun",
                               "করুন", "kore den", "করে দেন", "chai",
                               "চাই", "?", "account", "অ্যাকাউন্ট")):
        reply = """ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। ধন্যবাদ স্যার, অ্যাকাউন্ট খোলার জন্য। আপনি একটু অপেক্ষা করুন, খুব শীঘ্রই আপনার অ্যাকাউন্টটি অনুমোদন করে দেওয়া হবে ইনশাআল্লাহ।

আপাতত এই চ্যানেলে যোগ দিন, সব ধরনের আপডেট পেয়ে যাবেন:
https://whatsapp.com/channel/0029Vb9dGzLFSAtAPMl13C2C"""
        return reply
    if ("office" in low or "অফিস" in text) and any(
            w in low for w in ("kothay", "কোথায়", "address", "ঠিকানা",
                               "ache", "আছে", "location", "লোকেশন")):
        reply = "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।"
    elif ("pai nai" in low or "পাই নাই" in text) and (
            _is_pure(text, ("pai nai", "পাই নাই", "link", "লিংক"))
            or "link" in low or "লিংক" in text
            or "download" in context or "register" in context):
        reply = "দুঃখিত, আবার পাঠিয়ে দিচ্ছি।\n\n" + LINKS_BLOCK
    elif any(w in low for w in ("malik ke", "মালিক কে", "founder ke",
                                "owner ke", "মালিকের নাম", "কার অ্যাপ",
                                "kar app")):
        reply = "TawZoon অ্যাপের মালিক শা আলী।"
    elif any(w in low for w in ("tottho", "তথ্য", "ki ki nibo",
                                "কি কি নিব", "কী কী নিব", "info ki",
                                "information ki")) and any(
            w in low for w in ("customer", "কাস্টমার", "tottho", "তথ্য")):
        reply = ("কাস্টমারের কাছ থেকে এই তথ্যগুলো নিন:\n\nনাম:\n"
                 "মোবাইল নাম্বার:\nজেলা:\nথানা/উপজেলা:\nগ্রাম/এলাকা:\n"
                 "বাসা/হোল্ডিং:\nপ্রোডাক্টের নাম:\nপরিমাণ:")
    elif low.strip() in ("order", "অর্ডার"):
        reply = intent_reply("order_help")
    if salam and not reply.startswith("ওয়ালাইকুমুস সালাম"):
        if _is_pure(text, _PURE_PHRASES["greeting"]):
            return ("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। কেমন আছেন? "
                    "TawZoon নিয়ে কি জানতে চান?")
        # Salam plus a real question: return the salam AND answer it.
        reply = "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ।\n" + reply
    return reply


def build_reply(text, has_image=False, image_bytes=None, image_mime=None,
                image_url=None, context=""):
    product_reply = find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime, image_url=image_url)
    if product_reply:
        return product_reply
    intent = detect_intent(text, has_image=has_image)
    if is_availability_question(text) and not has_image:
        return "এই প্রোডাক্টটার ছবি বা নামটা পাঠাবেন? দেখেই আছে কিনা জানিয়ে দিচ্ছি।"
    if has_image and (not text or is_image_followup(text)
                      or (is_likely_product_query(text) and not any(
                          w in (text or "").lower()
                          for w in _SCREEN_HELP))):
        return EXACT_NOT_FOUND_REPLY
    if has_image and intent == "screenshot":
        reply, provider = get_ai_reply(
            text or "Customer sent this screenshot. Explain in Bangla "
                    "what this screen shows and help with it.",
            image_url=image_url, image_bytes=image_bytes,
            image_mime=image_mime, context=context)
        if reply:
            print(f"Answered by {provider} (screenshot).", flush=True)
            return reply
        return intent_reply(intent)
    if (text or "").strip().lower().strip("!.। ") in _ACK_ONLY:
        return "ঠিক আছে। আর কিছু জানতে চাইলে বলবেন, আমি আছি।"
    if intent in _PURE_PHRASES and _is_pure(text, _PURE_PHRASES[intent]):
        return intent_reply(intent)
    if intent in _DETERMINISTIC_INTENTS:
        return intent_reply(intent)
    if intent in _PURE_PHRASES:
        intent = "unknown"
    reply, provider = get_ai_reply(text, image_url=image_url,
                                   image_bytes=image_bytes,
                                   image_mime=image_mime, context=context)
    if reply:
        print(f"Answered by {provider} (intent={intent}).", flush=True)
        return _with_links(reply, intent)
    print(f"AI unavailable, FAQ fallback (intent={intent}).")
    fallback = intent_reply(intent) if intent != "unknown" else faq_reply(text, has_image=has_image)
    return _with_links(fallback, intent)


def send_typing(recipient_id):
    if not PAGE_ACCESS_TOKEN: return
    try: requests.post(SEND_API_URL,params={"access_token":PAGE_ACCESS_TOKEN},json={"recipient":{"id":recipient_id},"sender_action":"typing_on"},timeout=10)
    except requests.RequestException: pass

def send_message(recipient_id,text):
    if not PAGE_ACCESS_TOKEN:
        print("PAGE_ACCESS_TOKEN not set — cannot send reply."); return False
    try:
        response=requests.post(SEND_API_URL,params={"access_token":PAGE_ACCESS_TOKEN},json={"recipient":{"id":recipient_id},"message":{"text":text[:2000]}},timeout=15)
    except requests.RequestException as e:
        print(f"Could not reach Meta: {e}"); return False
    if response.status_code==200: return True
    print(f"Meta refused ({response.status_code}): {response.text[:300]}"); return False

if __name__=="__main__":
    if not VERIFY_TOKEN or not PAGE_ACCESS_TOKEN:
        print("ERROR: VERIFY_TOKEN and PAGE_ACCESS_TOKEN must be set."); sys.exit(1)
    print(f"TawZoon Messenger Bot starting... Page ID: {PAGE_ID}")
    app.run(host="0.0.0.0",port=PORT)
