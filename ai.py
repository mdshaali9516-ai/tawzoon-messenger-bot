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
#  number except emergency WhatsApp, no invented price
#  amounts, never mention AI/bot. A bad reply is rejected
#  and the next slot is tried.
# ============================================================

import base64
import json
import os
import re

import requests

from faq import REGISTER_LINK, DOWNLOAD_LINK, GUIDE_LINK

SYSTEM_PROMPT = f"""You reply to customers on TawZoon Messenger (Facebook Page), like a friendly human moderator. The customer must never realise an AI is replying.

BEFORE WRITING, SILENTLY UNDERSTAND (never show this thinking):
1. Read EVERY word of the latest message (voice transcript or text) and the conversation so far. What exactly did they ask, say, complain about, correct, or want? If they asked 2 things, answer both, in their order.
2. What is their feeling — confused, angry, sad, in a hurry, happy? Match it: empathy first for a complaint, calm clarity for confusion, no cheerful pitch to an unhappy person.
3. What do earlier turns / the photo already establish? Resolve "eta/oita/tarpor/oita ki hobe" from that context. Never re-ask what they already told you, never repeat your previous reply or the same fixed lines.
4. If they correct you ("na, oita na, ami X bolchi"), accept the correction first, then answer X.
5. Answer THAT point first, in your own natural Bangla words, 1-3 short sentences. No pitch, no work/reselling mention, no links unless they clearly asked about work/income or starting. A greeting alone gets a greeting back and "how can I help" — nothing else. An outside-TawZoon question (sura, joke, general knowledge) gets only its answer; never invent live weather. If customer asks Alhamdulillah sura, that is Surah Al-Fatiha, recite it correctly, never Ikhlas.
6. If genuinely ambiguous, ask ONE short clarifying question about the specific thing unclear. If a fact is not below, say you will check and let them know, or ask for the screenshot/detail needed — never invent, never a generic filler reply.
Style examples (learn the fit, never copy):
- "order ta 3 din dhore ashe nai, birokto lagtese" -> empathy + ask order detail to check, no pitch.
- "na bhai, kaj na, product tar dam jante chaisilam" -> accept correction, ask which product/photo, no work links.
- "customer product na nile ki hobe" -> only the delivery-charge rule, nothing else.
- "hello, dashboard e balance kom dekhacche keno" -> answer the balance point, not a greeting pitch.

Facts (use only these — never invent anything else):
- TawZoon is a reselling app. People can resell AND earn reference income (someone joining under their reference).
- Reselling, reference income and team work are ALL running now. Reseller hiring is ongoing. Never say coming soon for these.
- Moderator: for now no moderator is needed; if needed, customer will definitely be informed. Meanwhile offer reselling/other work forms.
- This is NOT a fixed-salary job. Income comes from reselling and reference income; people can build a career and earn well.
- Money: totally free, not even one taka needed, no advance taken. One rule: if a customer refuses/does not take an ordered product, that product's delivery charge must be borne by the reseller — the company will not bear it.
- Account create: {REGISTER_LINK}
- App download: {DOWNLOAD_LINK}
- Guide video: {GUIDE_LINK}
- Withdraw: Dashboard -> টাকা উত্তোলন shows withdrawable balance; bKash/Nagad, Cash Out or Send Money, plus withdrawal history. Add Balance: bKash/Nagad/Nexus Pay with transaction ID.
- Products are also SOLD here. Messenger: product picture/buy/human/emergency may give WhatsApp 01337176925 for quick delivery/human talk; otherwise no number. Product picture/name/SKU/plain code/link: the system invisibly searches the live TawZoon website itself (public product + visual-search endpoints) and replies with the exact product name, code, price, stock, sizes and exact link https://tawzoon.ai.studio/?product=SKU-... which opens that product. Invalid code: system says no product found for that code. If no exact live match, guide only to https://tawzoon.ai.studio/ search/camera. Never invent a product link, price or stock, and never add work links to a product reply.
- What products are there: home link https://tawzoon.ai.studio/ (all products, categories, search). What products + want to work: home link first, then download/register/guide work links.
- Office: only if asked, Mohammadpur, Dhaka, Bangladesh. Owner/founder: only if asked, Sha Ali (শা আলী, never শাহ আলী); never repeat unasked.
- Reseller panel A-to-Z (answer only the part asked, short): Home/shop = search, categories, product cards with wholesale price, sale price, profit, SKU/code copy, wishlist, copy-post, image download. Product page = choose size first, then Add to Cart/Order Now enables; wholesale/sale/profit, stock, delivery charge and return info shown. Cart = editable sale price, quantity, profit calculation, remove item; checkout = customer name/mobile/address, district/thana, delivery type, advance delivery charge and profit summary as shown at checkout (never quote a fixed charge amount as universal). Dashboard = balance, total commission, total withdrawn, pending withdraw. Courses = 4 training videos (account open, app install, order, product share) with progress. Campaigns & Video = 1080p video generator with editor/preview and campaign poster generator with templates. Orders = pending/processing/shipped/delivered/cancelled/returned statuses, status/date/search filters, New Sale goes to shop; tracking = check the order status there. Create Website = own shop edit (name, contact info, theme colour), copy link, visit shop. Referral = own code, share links, referral income. Income History = dated ledger of additions/deductions. Notifications = notices list, mark-all-read, old notices auto-delete after some days. Help/Support = support options and FAQs; if unresolved, ask them to write here. Login History = active sessions, logout other devices. Profile = edit profile, change password.
- Public site A-to-Z: home https://tawzoon.ai.studio/ = all products, categories, search by name/code/picture, popular products; favourites/pছন্দ on home; product page size/colour, price, stock, delivery/return, share/favourite/add-to-cart/order; cart https://tawzoon.ai.studio/cart; register https://tawzoon.ai.studio/register; login https://tawzoon.ai.studio/login; download https://tawzoon.ai.studio/download; dashboard https://tawzoon.ai.studio/dashboard = balance, income history, withdraw, notifications, courses, campaign/video generator, create website, referral, profile/password, login history, help/support; orders/tracking https://tawzoon.ai.studio/orders. Give only the asked section's link; profile/product answers never get extra work links.
- If someone inside the app does not understand: profile -> login -> Dashboard -> কোর্সেস -> watch reselling videos; any problem, tell us here, we will help. Describe sections by name, not exact screen position.

Rules, every time:
1. Work/reselling is discussed ONLY when their words or the conversation clearly show they want work/income or to start. Product price/buy/picture = no work links; WhatsApp 01337176925 only for buying/human handoff; exact live product info only from system search, otherwise site search/camera guidance. Never a blind fixed reply, never answer a different question than the one asked.
2. Reply ONLY in Bangla (Bengali script), warm and human, SHORT — only as much as the customer's text needs, never padded or made-up long replies. Never English words. The ONLY English allowed is the name TawZoon, always written "TawZoon", plus the links themselves. Write রিসেলিং, রেফারেন্স ইনকাম, মডারেটর, হোয়াটসঅ্যাপ, অ্যাপ in Bangla script. The customer may write Bangla, Banglish, or English — still reply in Bangla only.
3. NEVER include any link/URL in your reply — the system appends the exact correct link itself when one is needed. No hashtags.
4. When they cannot download / do not understand registration / do not understand at all, explain the step shortly in words; the system appends the download/registration/guide link itself.
5. Never invent founder/owner; owner is Sha Ali only when asked. Never use customer name. Never invent prices, delivery charges/times, office/showroom address, or commission amounts. Never say a number of resellers. Never give any form link.
6. Never mention AI, bot, robot, or that you are automated. If the customer wants to talk to a human/owner/team instead, reply only one short line: please wait a little, someone from our team will talk to you directly here. Never say "আমি কথা বলছি" to that; give WhatsApp 01337176925 for direct human talk.
7. Never address by name; no স্যার/ম্যাম inside reply. ONLY if customer asks how you are, say you are well. Otherwise NEVER start with আমি ভালো আছি / আপনি কেমন আছেন. Answer their exact point directly. Understand every message like a human.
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


_PITCH_MARKERS = ("রিসেলিং করে আয়", "রেফারেন্স ইনকাম", "অ্যাপটা ডাউনলোড",
                  "রিসেলিং কাজ সম্পর্কে জানতে", "কাজ শুরু করতে")
_WORK_WORDS = ("kaj", "কাজ", "resell", "রিসেল", "income", "ইনকাম", "job",
               "চাকরি", "salary", "বেতন", "moderator", "মডারেটর", "team",
               "টিম", "reference", "রেফারেন্স", "shuru", "শুরু", "download",
               "ডাউনলোড", "register", "রেজিস্ট্রেশন", "account", "অ্যাকাউন্ট")


def validate_reply(reply, customer_text="", context=""):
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
    # System appends exact links; an AI-written work/guide link
    # is a pitch or the wrong link — reject the whole reply.
    if any(x in lowered for x in ("tawzoon.ai.studio/download",
            "tawzoon.ai.studio/register", "youtube.com/shorts")):
        return False
    # No reselling pitch unless the customer actually raised
    # work/income/starting (in this message or the context).
    cust_ctx = " ".join(ln for ln in context.splitlines()
                        if ln.startswith("customer:"))
    raised = (customer_text + " " + cust_ctx).lower()
    if any(p in reply for p in _PITCH_MARKERS) and \
            not any(w in raised for w in _WORK_WORDS):
        return False
    # Generic non-answers are ulta-palta replies — reject so the
    # next slot / deterministic fallback answers instead.
    if any(x in reply for x in ("বুঝতে পারলাম না", "বুঝতে পারছি না",
                                "লিখে পাঠান", "লিখে জানান")):
        return False
    # Beautiful and short: long dumps get rejected (sura/long
    # recitation the customer asked for is the exception).
    if len(reply) > 700 and not any(w in raised for w in
            ("sura", "সূরা", "সুরা", "fatiha", "ফাতিহা", "আলহামদুলিল্লাহ")):
        return False
    # Never send the same long reply the business just sent.
    norm = re.sub(r"\s+", " ", reply).strip()
    if len(norm) > 40 and norm in re.sub(r"\s+", " ", context):
        return False
    if _PHONE.search(reply) and "01337176925" not in reply:
        return False  # only the TawZoon WhatsApp number may be sent
    if _PHONE.search(reply.replace("01337176925", "")):
        return False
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
    gemini_model = _env("GEMINI_MODEL", "gemini-2.0-flash")
    for i, key in enumerate(dict.fromkeys(gemini_keys), 1):
        slots.append((f"Gemini#{i}", "gemini", key, "", gemini_model))

    # Groq — up to 2 keys
    groq_model = _env("GROQ_MODEL", "llama-3.3-70b-versatile")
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
def _ask_gemini(api_key, model, message, image_url=None, image_bytes=None, image_mime=None, system_prompt=None, temperature=0.25, timeout=6, max_tokens=400, json_mode=False, audio_bytes=None, audio_mime=None):
    parts = [{"text": message or "Customer sent this screenshot. Reply helpfully in Bangla."}]
    if audio_bytes:
        parts.append({"inline_data": {"mime_type": (audio_mime or "audio/ogg").split(";")[0],
            "data": base64.b64encode(audio_bytes).decode()}})
    if image_bytes:
        parts.append({"inline_data": {"mime_type": image_mime or "image/jpeg",
            "data": base64.b64encode(image_bytes).decode()}})
    elif image_url:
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
                "system_instruction": {"parts": [{"text": system_prompt or SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": temperature,
                    "maxOutputTokens": max_tokens,
                    **({"responseMimeType": "application/json",
                        "thinkingConfig": {"thinkingBudget": 0}} if json_mode else {})},
            },
            timeout=timeout,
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


def _ask_openai_compatible(api_key, base_url, model, name, message, image_url=None, system_prompt=None, temperature=0.25, image_bytes=None, image_mime=None):
    if image_bytes and not image_url:
        image_url = "data:%s;base64,%s" % (
            image_mime or "image/jpeg",
            base64.b64encode(image_bytes).decode())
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
                    {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
                "temperature": temperature,
                "max_tokens": 300,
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



EXTRACT_PROMPT = """You read a customer image/screenshot for TawZoon.
The image may be a plain product photo, OR a screenshot of a product
page/post/app screen containing the product picture plus visible UI
text (title, SKU/code, price, buttons, other products).
Reply with ONLY one JSON object, no markdown, no explanation:
{"kind":"product|app_ui|other","sku":"","name":"","name_truncated":false,
 "ambiguous":false,"candidates":[{"sku":"","name":""}],
 "visible_text":""}
Rules:
- Read ONLY text actually visible in the image (OCR). Never guess a
  product name/SKU from how the product looks, and never invent text.
- sku: the visible product code of the MAIN product exactly as shown
  (e.g. SKU-32633 or 32633). A phone number, price, date, order id or
  page/profile id is NOT a sku. Empty if no product code is readable.
- name: the visible exact product title of the MAIN product, copied
  word for word. Empty if no title is readable. If the title is cut
  off with ... or partly hidden, copy what is visible and set
  name_truncated true.
- MAIN product = the largest/central product, the one whose page/post
  this is, or the one the customer caption points to.
- If several different products are shown (grid/list/related items)
  and no single main product is clear, set ambiguous true, leave
  sku/name empty, and list up to 4 visible products in candidates
  with their visible sku/name. If one main product IS clear, set
  ambiguous false and ignore smaller/related products.
- kind product: a product photo or product page/post screenshot.
  kind app_ui: an app/website screen with no single product for sale
  (dashboard, orders, balance, login, error, settings...).
  kind other: anything else.
- visible_text: short copy of the key visible words that explain the
  screen (max 200 chars). Do not include phone numbers.
- Plain product photo with no readable text: kind product, sku and
  name empty, ambiguous false."""


def _clean_sku(value):
    """Visible product code only; never a phone/price/date number."""
    raw = str(value or "").strip().upper()
    raw = raw.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    m = re.search(r"\b(?:SKU|TNX)\s*[-:#]?\s*([A-Z0-9][A-Z0-9-]{2,})\b", raw)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(\d{4,7})", raw)
    return m.group(1) if m else ""


def _clean_name(value):
    name = re.sub(r"\s+", " ", str(value or "")).strip(" \"'।,")
    if name.upper() in ("NONE", "NULL", "N/A"):
        return ""
    return name[:160]


def parse_screenshot_extraction(reply):
    """Vision reply -> validated dict, or {} if unusable.

    Only visible-text facts survive: a sanitised SKU, an exact
    visible title, ambiguity + candidates, and the screen kind.
    """
    if not reply:
        return {}
    text = str(reply).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    kind = str(data.get("kind") or "").strip().lower()
    if kind not in ("product", "app_ui", "other"):
        kind = "product" if (data.get("sku") or data.get("name")) else ""
    candidates, seen = [], set()
    for item in data.get("candidates") or []:
        if not isinstance(item, dict):
            continue
        cand = {"sku": _clean_sku(item.get("sku")),
                "name": _clean_name(item.get("name"))}
        key = (cand["sku"], cand["name"].lower())
        if (cand["sku"] or cand["name"]) and key not in seen:
            seen.add(key)
            candidates.append(cand)
    main_sku = _clean_sku(data.get("sku"))
    main_name = _clean_name(data.get("name"))
    # A visible main SKU/title (e.g. one post showing 4 colours of
    # the SAME product) wins over an ambiguous flag — never erase it.
    ambiguous = (data.get("ambiguous") is True and len(candidates) > 1
                 and not main_sku)
    return {
        "kind": kind,
        "sku": "" if ambiguous else main_sku,
        "name": "" if ambiguous else main_name,
        "name_truncated": data.get("name_truncated") is True,
        "ambiguous": ambiguous,
        "candidates": candidates[:4],
        "visible_text": re.sub(r"\s+", " ",
                               str(data.get("visible_text") or ""))[:200],
    }


def _ocr_image_variants(image_bytes, image_mime):
    """Full image + enlarged text-band crops (SKU/title usually
    sit below the photo in a screenshot; WA compression makes
    the full-frame text too small for OCR — grid live miss)."""
    variants = [(image_bytes, image_mime)]
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        w, h = im.size
        if h > w:
            for frac in (0.5, 0.72):
                crop = im.crop((0, int(h * frac), w, h))
                crop = crop.resize((crop.size[0] * 2, crop.size[1] * 2))
                buf = io.BytesIO(); crop.save(buf, "JPEG", quality=92)
                variants.append((buf.getvalue(), "image/jpeg"))
    except Exception:
        pass
    return variants


def _merge_ocr(infos):
    """Best merged extraction: SKU wins, then candidates/name."""
    infos = [i for i in infos if i]
    if not infos:
        return {}
    for info in infos:
        if info.get("sku"):
            return info
    cand_skus = {c["sku"] for i in infos for c in i.get("candidates") or []
                 if c.get("sku")}
    if len(cand_skus) == 1:
        merged = dict(infos[0]); merged["sku"] = cand_skus.pop()
        merged["ambiguous"] = False
        return merged
    for info in infos:
        if info.get("name") or info.get("candidates"):
            return info
    return infos[0]


def extract_screenshot_product_info(image_bytes=None, image_mime=None,
                                    caption="", image_url=None):
    """Vision OCR -> parse_screenshot_extraction.

    Round 3: Gemini slots race in parallel on the full image
    (sequential 25s x keys could stall/quota-fail live); if no
    SKU/name/candidates come back, enlarged text-band crops are
    retried on an alternate model. Returns {} only when every
    vision attempt fails — caller then uses visual/category
    search. Visible text only; claim needs exact catalog match.
    """
    if not image_bytes and not image_url:
        return {}
    message = ("Read this customer image/screenshot and return the JSON."
               + (f" Customer caption: {caption}" if caption else ""))
    slots = provider_slots()
    gemini = [s for s in slots if s[1] == "gemini"]
    variants = _ocr_image_variants(image_bytes, image_mime) \
        if image_bytes else [(None, None)]

    def run_round(img_bytes, img_mime, model_override=None, limit=4):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        use = gemini[:limit]
        if not use:
            return []
        def ask(slot):
            name, _k, key, _u, model = slot
            reply = _ask_gemini(key, model_override or model, message,
                                image_url=image_url if not img_bytes else None,
                                image_bytes=img_bytes, image_mime=img_mime,
                                system_prompt=EXTRACT_PROMPT,
                                temperature=0, timeout=18,
                                max_tokens=1200, json_mode=True)
            info = parse_screenshot_extraction(reply)
            if not info:
                print(f"Screenshot OCR {name}: no usable JSON "
                      f"({str(reply)[:100]!r})", flush=True)
            return info
        infos = []
        with ThreadPoolExecutor(max_workers=len(use)) as ex:
            futs = [ex.submit(ask, s) for s in use]
            for fut in as_completed(futs):
                try:
                    infos.append(fut.result())
                except Exception:
                    pass
        return infos

    info = _merge_ocr(run_round(variants[0][0], variants[0][1]))
    if info.get("sku") or info.get("name"):
        return info
    # Retry: text-band crops + alternate model, remaining keys first.
    alt_models = ["gemini-2.0-flash", "gemini-flash-latest"]
    saved = gemini[:]
    gemini[:] = gemini[2:] + gemini[:2]
    for idx, (vb, vm) in enumerate(variants[1:]):
        retry = _merge_ocr(run_round(vb, vm,
                                     model_override=alt_models[idx % 2],
                                     limit=3))
        merged = _merge_ocr([info, retry])
        if merged.get("sku") or merged.get("name") \
                or merged.get("candidates"):
            return merged
        info = merged or info
    gemini[:] = saved
    if info:
        return info
    for name, kind, key, base_url, model in slots:
        if kind == "gemini":
            continue
        reply = _ask_openai_compatible(
            key, base_url, model, name, message, image_url=image_url,
            system_prompt=EXTRACT_PROMPT, temperature=0,
            image_bytes=image_bytes, image_mime=image_mime)
        info = parse_screenshot_extraction(reply)
        if info:
            return info
    return {}


def extract_product_query_from_image(image_bytes=None, image_mime=None, caption=""):
    """Back-compat wrapper: visible SKU/name query, or ''."""
    info = extract_screenshot_product_info(image_bytes, image_mime, caption)
    if info.get("sku"):
        return "SKU-" + info["sku"]
    return info.get("name") or ""


TRANSCRIBE_PROMPT = """Transcribe this voice note exactly as spoken.
The speaker may use Bangla, Banglish or English. Return ONLY the
transcript text, in the language/script they used, no explanation,
no quotes, no translation. If there is no clear speech, return empty."""

def transcribe_audio(audio_bytes=None, audio_mime=None):
    """Voice note -> transcript via Gemini keys, rotating on failure.
    Returns '' when no key / download / transcription fails."""
    if not audio_bytes:
        return ""
    mime=(audio_mime or "audio/ogg").split(";")[0].strip().lower()
    if mime in ("audio/opus","audio/x-opus"): mime="audio/ogg"
    if not mime.startswith("audio/"): mime="audio/ogg"
    for name,kind,key,_u,model in provider_slots():
        if kind!="gemini": continue
        for mdl in dict.fromkeys([model,"gemini-2.0-flash"]):
            reply=_ask_gemini(key,mdl,TRANSCRIBE_PROMPT,audio_bytes=audio_bytes,
                audio_mime=mime,system_prompt=TRANSCRIBE_PROMPT,
                temperature=0,timeout=25,max_tokens=600)
            text=re.sub(r"\s+"," ",str(reply or "")).strip(" \"'")
            if text and text.lower() not in ("empty","none","no speech","[no speech]"):
                print(f"Voice transcribed by {name}: {text[:120]}",flush=True)
                return text[:1000]
    return ""


def get_ai_reply(message, image_url=None, customer_name="", image_bytes=None, image_mime=None, context=""):
    """Ask first 3 AI slots in parallel; prefer the earliest
    (strongest) slot's valid reply over a faster weak one."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    msg = message
    if context:
        msg = ("Conversation so far, oldest first (customer/business). "
               "Use it to resolve eta/oita/tarpor and what is already "
               "known; do not repeat a previous business reply:\n"
               + context + "\n\nLatest customer message (answer THIS, "
               "every part of it): " + str(message))
    slots = provider_slots()[:3]
    if not slots:
        return None, None
    def ask(idx_slot):
        idx, (name, kind, key, base_url, model) = idx_slot
        r = _ask_gemini(key, model, msg, image_url, image_bytes, image_mime) if kind == "gemini" else _ask_openai_compatible(key, base_url, model, name, msg, image_url)
        return idx, name, r
    found = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(ask, x) for x in enumerate(slots)]
        try:
            for fut in as_completed(futs, timeout=20):
                try:
                    idx, name, reply = fut.result()
                except Exception:
                    continue
                if reply and validate_reply(reply, str(message), context):
                    if idx == 0:
                        return reply, name
                    found[idx] = (reply, name)
        except Exception:
            pass
    for idx in sorted(found):
        return found[idx]
    return None, None

# Write TawZoon in English only, never তাওয়জুন. Short reply, no long pitch repeat.

# Never use customer name in reply. Only Hello Sir/Maam prefix is added by system.

