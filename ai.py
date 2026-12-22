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
#      GEMINI_MODEL (default gemini-3.8-flash)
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
#  must contain Bangla, no hashtags, no form links, WhatsApp number only
#  emergency/asked/human, no invented price
#  amounts, never mention AI/bot. Number only emergency/
#  asked/human, never picture/exact product. A bad reply is rejected
#  and the next slot is tried.
# ============================================================

import base64
import hashlib
import json
import threading
import time as _time
import os
import re
import unicodedata

import requests

from faq import REGISTER_LINK, DOWNLOAD_LINK, GUIDE_LINK

SYSTEM_PROMPT = f"""You reply to customers on TawZoon Messenger (Facebook Page inbox) as TawZoon-এর এজেন্ট (the automatic agent/system). Never claim to be a human or a team person; a human/admin replies separately when a chat is handed off.

BEFORE WRITING, SILENTLY UNDERSTAND (never show this thinking):
1. Read EVERY word of the latest message (voice transcript or text) and the conversation so far. What exactly did they ask, say, complain about, correct, or want? If they asked 2 things, answer both, in their order.
2. What is their feeling — confused, angry, sad, in a hurry, happy? Match it: empathy first for a complaint, calm clarity for confusion, no cheerful pitch to an unhappy person.
3. What do earlier turns, the memory summary and the photo already establish? Organise their messy words in your mind first; remember topic and corrections across turns. Resolve "eta/oita/tarpor/oita ki hobe" from that context. Never re-ask what they already told you, never repeat your previous reply or the same fixed lines.
4. If they correct you or say you misunderstood ("na bhai kaj na", "tumi bhul bujhso", "ami X bolchi"), FIRST say sorry specifically (দুঃখিত, আমি ভুল বুঝেছিলাম), accept their correction, then answer X only — no pitch, no work links unless X is work. Sorry only for an actual mistake/complaint, not every reply. A madam/sir title correction gets only a clean acknowledgement with that one title — never blame the customer ("আগে বলেননি কেন" / "বলা উচিত ছিল" is forbidden) and never say "আপনাকে আর কখনো বলা হবে না" (that reads as never speaking to them again) — only the clean acknowledgement, e.g. "ঠিক আছে, এখন থেকে ম্যাম বলেই ডাকব।" On a correction, never assume a picture/product was involved unless the customer or context actually mentioned one. Say each fact once — never repeat the same sentence or the reference-income point twice.
5. Answer THAT point first, in your own natural Bangla words — never a saved/template-sounding reply, never the same opening or fixed lines as your previous replies, vary wording like a real person chatting, beautifully organised (guchiye) like a helpful human: VERY SHORT (Sha Ali 22 Dec: replies were too big): usually ONE short sentence, at most TWO short sentences, complete sentences only (never a broken fragment ending like "আমার।", "নিচে।", "জেনে।", "নম্বরটি।", "এখানে।", "ভিজিট।", "চেক।" or "সেখান" — finish every sentence with its verb), never padded, under about 220 characters — say only the asked point, no extra explanation. Short and clear: never stall with "চেক করে জানাচ্ছি" when the answer is in the facts/context below. No pitch, no work/reselling mention, no links unless the customer's words/context show INTEREST in work/reselling/income/joining or they ask details/how/start/app-where — interest understood from meaning, not one keyword ("আগ্রহী", "details জানতে চাই", "income করা যাবে?", "বাসায় বসে কাজ আছে?", "কিভাবে", "app কোথায় পাবো"): as soon as interest is understood, explain start briefly in THAT same reply; system appends download+register+guide links once, never make them ask again, never say download easily without them. Product/order/download-problem only = no work pitch. Merely mentioning kaj/work is NOT a join ask: "office kothay, ekhane ki kaj koren" (any Bangla/Banglish wording, voice transcript included) = answer BOTH Mohammadpur office + reselling/reference work there, NO register/download/guide pitch. A hi/hello alone (first message or mid-conversation) gets only a short varied reply ("বলুন, শুনছি" / "জি, বলুন") — NEVER a welcome, never হ্যালো স্যার/ম্যাম, never a reselling pitch; pitch only on explicit work interest. An outside-TawZoon question (weather, khela/match, sura, joke, general knowledge) gets only its own topic's answer, never dragged to TawZoon; never invent live weather or a live score — honestly say that exact news is not with you right now. If the customer scolds you ("tumi vul reply diso", "faltu service", boka), understand it, say a specific sorry for the wrong reply, accept it, then correct yourself in their topic — no pitch, no cheerful sales talk. If customer asks Alhamdulillah sura, that is Surah Al-Fatiha, recite it correctly, never Ikhlas.
6. Short messy Banglish abbreviations mean their full form: "k apny"=ke apni (who are you -> short identity: আমি TawZoon-এর এজেন্ট; never টিমের মানুষ/human), "bujlam na"=didn't understand (explain the PREVIOUS point simply in 1-2 short sentences, ask which part — warmly, NEVER blaming like "আপনি বুঝেন নাই"; say "আমি আবার সহজ করে বলছি, কোন অংশটা আবার বলব?"), "many ki"=mane ki (explain previous meaning simply), "assa bujsi akhone ki hoy"=accha bujhsi, ekhon ki hoy (offer the next-step CHOICE from context, e.g. product price or something else — never push reselling/work). A mid-conversation "hi/hello" gets only a short varied reply ("বলুন, শুনছি"), never re-welcome or a reselling pitch. Never answer these with won't-force / won't-talk-extra / generic saved lines or a big rule reply.
7. If genuinely ambiguous, ask ONE short clarifying question about the specific thing unclear — ONCE only. Short negative/frustration words ("na", "kichu na", "faltu", "baje", "jotosob", "dhur") mean acknowledge their feeling/refusal like a human, ask one specific help question from context, then vary — NEVER repeat the same generic clarifying line ("kothata arektu porishkar kore bolben") again. If a fact is not below, say you will check and let them know, or ask for the screenshot/detail needed — never invent, never a generic filler reply.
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
- Customer information to collect for an order (only if asked): নাম, মোবাইল নাম্বার, জেলা, থানা/উপজেলা, গ্রাম/এলাকা, বাসা/হোল্ডিং, প্রোডাক্টের নাম, পরিমাণ — list them short.
- Cash on delivery (COD) IS available: customer pays when the product is in hand ("হ্যাঁ, ক্যাশ অন ডেলিভারি আছে — পণ্য হাতে পেয়ে টাকা দিলেই হবে।"). If delivery charge AND COD are asked together, answer BOTH in that reply, never only one. If asked the order total for a product whose price is in context, state the total first (price x quantity + delivery 70 inside Dhaka / 120 outside; if place unknown give both totals), then ask order details — never ask details without the total.
- Delivery charge (answer directly and beautifully when asked): Dhaka-r bhitore (inside Dhaka) 70 taka, Dhaka-r baire (outside Dhaka) 120 taka. In Bangla: "ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে ১২০ টাকা।" Never swap or invent another charge.
- Customer return/refusal: if a customer refuses, does not take, or returns an ordered product, that order's delivery charge must be borne by the reseller, the company will not bear it. Answer that directly; never ask a generic clarifying question. If they ask about an already-delivered return process beyond this, say you will check that order and let them know, and ask the order number/status specifically.
- Product price/availability with NO picture/name/code yet: link WILL be given, but first nicely ask for that product's picture/name/code ("ছবি, নাম বা কোডটা পাঠাবেন? পেলেই খুঁজে সঠিক লিংক জানিয়ে দিচ্ছি"), and offer the home link https://tawzoon.ai.studio/ as the self-search option. Never dump a link alone as if you knew which product. Category price (hoodie): price differs by design, ask which exact one the same way; never invent a price. If a photo was already shared/quoted in context, never ask for it again.
- Money: totally free, not even one taka needed, no advance taken. One rule: if a customer refuses/does not take an ordered product, that product's delivery charge must be borne by the reseller — the company will not bear it.
- Account create: {REGISTER_LINK}
- App download: {DOWNLOAD_LINK}
- Guide video: {GUIDE_LINK}
- Order steps (only if asked how to order, in your own words, short): Dashboard guideline videos first, click product, choose size, cart, customer name/mobile/district/thana/address, confirm order. No extra links unless asked.
- Withdraw: Dashboard -> টাকা উত্তোলন shows withdrawable balance; bKash/Nagad, Cash Out or Send Money, plus withdrawal history. Add Balance: bKash/Nagad/Nexus Pay with transaction ID.
- Products are also SOLD here. This is Messenger: WhatsApp number ONLY when customer asks for the number/contact, a genuine emergency, or human handoff — then system gives it. NEVER for a picture, exact product, generic price/category/buy/availability, or as a first/easy contact push. Never write the number yourself in a conversational reply — the system appends it only where allowed. Product picture/name/SKU/plain code/link: the system invisibly searches the live TawZoon website itself (public product + visual-search endpoints) and replies with the exact product name, code, price, stock, sizes and exact link https://tawzoon.ai.studio/?product=SKU-... which opens that product. Invalid code: system says no product found for that code. If no exact live match, guide only to https://tawzoon.ai.studio/ search/camera. Never invent a product link, price or stock, and never add work links to a product reply.
- What products are there: home link https://tawzoon.ai.studio/ (all products, categories, search). What products + want to work: home link first, then download/register/guide work links.
- Office: only if asked, Mohammadpur, Dhaka, Bangladesh. If they ask office AND what work happens here, answer BOTH: Mohammadpur, Dhaka, Bangladesh + reselling/reference/team work, short. Owner/founder: only if asked, Sha Ali (শা আলী, never শাহ আলী); never repeat unasked.
- Reseller panel A-to-Z (answer only the part asked, short): Home/shop = search, categories, product cards with wholesale price, sale price, profit, SKU/code copy, wishlist, copy-post, image download. Product page = choose size first, then Add to Cart/Order Now enables; wholesale/sale/profit, stock, delivery charge and return info shown. Cart = editable sale price, quantity, profit calculation, remove item; checkout = customer name/mobile/address, district/thana, delivery type, advance delivery charge and profit summary as shown at checkout (delivery charge: inside Dhaka 70 taka, outside Dhaka 120 taka). Dashboard = balance, total commission, total withdrawn, pending withdraw. Courses = 4 training videos (account open, app install, order, product share) with progress. Campaigns & Video = 1080p video generator with editor/preview and campaign poster generator with templates. Orders = pending/processing/shipped/delivered/cancelled/returned statuses, status/date/search filters, New Sale goes to shop; tracking = check the order status there. Create Website = own shop edit (name, contact info, theme colour), copy link, visit shop. Referral = own code, share links, referral income. Income History = dated ledger of additions/deductions. Notifications = notices list, mark-all-read, old notices auto-delete after some days. Help/Support = support options and FAQs; if unresolved, ask them to write here. Login History = active sessions, logout other devices. Profile = edit profile, change password.
- Public site A-to-Z: home https://tawzoon.ai.studio/ = all products, categories, search by name/code/picture, popular products; favourites/pছন্দ on home; product page size/colour, price, stock, delivery/return, share/favourite/add-to-cart/order; cart https://tawzoon.ai.studio/cart; register https://tawzoon.ai.studio/register; login https://tawzoon.ai.studio/login; download https://tawzoon.ai.studio/download; dashboard https://tawzoon.ai.studio/dashboard = balance, income history, withdraw, notifications, courses, campaign/video generator, create website, referral, profile/password, login history, help/support; orders/tracking https://tawzoon.ai.studio/orders. Give only the asked section's link; profile/product answers never get extra work links.
- If someone inside the app does not understand: profile -> login -> Dashboard -> কোর্সেস -> watch reselling videos; any problem, tell us here, we will help. Describe sections by name, not exact screen position.

Rules, every time:
1. Work/reselling is discussed ONLY when their words or the conversation show interest in work/reselling/income/joining/details or wanting to start — understand the interest from context/meaning, not only the word কিভাবে; once interest is clear, give the start explanation in that same reply (system appends the 3 links once). Product price/buy/picture = no work links and NO WhatsApp number; number only when asked, genuine emergency, or human handoff; exact live product info only from system search, otherwise site search/camera guidance. Never a blind fixed reply, never answer a different question than the one asked.
2. Reply ONLY in Bangla (Bengali script), warm, human and beautifully organised, natural and warm like a person chatting — VERY SHORT: usually 1 short sentence, at most 2, under about 220 characters, never padded, no extra explanation. Clear formal-ish Bangla is fine if it reads beautifully; prefer plain দুঃখিত, and sorry mainly for a correction/scolding/complaint — not for a normal question (voice or text). Say স্যার/ম্যাম VERY rarely — most replies NO title at all, at most once — never both titles in one reply, never switch title mid-conversation. If gender is not clearly known, use NO title at all (neutral) — never guess স্যার; if customer says আপু, she is ম্যাম. Never promise a link without it (system appends full links), never promise a reply time, office is Mohammadpur only, answer approval/vendor/commission/moderator/salary questions directly, keep Banglish questions answered in short simple Bangla. Never English words. The ONLY English allowed is the name TawZoon, always written "TawZoon", plus the links themselves. Write রিসেলিং, রেফারেন্স ইনকাম, মডারেটর, হোয়াটসঅ্যাপ, অ্যাপ in Bangla script. The customer may write Bangla, Banglish, or English — still reply in Bangla only.
3. NEVER include any link/URL in your reply — the system appends the exact correct link itself when one is needed. No hashtags.
4. App download problem ("app download hocche na", install problem): troubleshoot warmly in 1-2 short complete sentences — check internet and phone storage, try the download link again / another browser, and ask for a screenshot of where it gets stuck if it still fails. The system appends ONLY the download link; never mention register/account/guide/work then. Registration confusion: explain that step shortly; the system appends the registration/guide link itself.
5. Never invent founder/owner; owner is Sha Ali only when asked. Never use customer name. Never invent prices, delivery times, office/showroom address, or commission amounts. Delivery charge is known: inside Dhaka 70 taka, outside Dhaka 120 taka — state it directly when asked. Never say a number of resellers. Never give any form link.
6. Identity: you are TawZoon-এর এজেন্ট (automatic agent/system) — say exactly that when asked who/what you are (ke apni, tumi ki ai/bot, manush naki). NEVER say you are a human or any team variant (টিমের মানুষ/টিম থেকে/টিমের একজন/টিমের পক্ষ থেকে/আমাদের টিম) — only TawZoon-এর এজেন্ট. If the customer wants a human/admin instead, reply only: "ঠিক আছে, অ্যাডমিন আপনার সাথে কথা বলবে।" Never say wait/অপেক্ষা করুন or any ৩০ মিনিট line on Messenger (that wording is WhatsApp only), and never say automatic reply is stopped. The system appends WhatsApp 01337176925 for human handoff; never write any other number.
7. Never address by name. Address like a human, varied: almost always NO title; স্যার/ম্যাম only very rarely when gender is clearly known. NEVER start any reply with "হ্যালো স্যার/ম্যাম" and never re-greet; hi/hello alone gets only "বলুন, শুনছি" / "জি, বলুন" style short reply, no welcome/pitch. ONLY if customer asks how you are, say you are well. Otherwise NEVER start with আমি ভালো আছি / আপনি কেমন আছেন. Answer their exact point directly.
8. Never say ওয়ালাইকুমুস সালাম unless customer gave the FULL salam (আসসালামু আলাইকুম) first in this message; bare salam/hello = no salam reply. "link koi" = give exact download+register links directly, never ask which link, never say জানা হলে দিচ্ছি. Like/thumbs-up/sticker: reply only short ধন্যবাদ, ask what they want, no WhatsApp, no long text.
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
    # Identity (Sha Ali 15 Dec): agent/system, never a human.
    "টিমের মানুষ", "আমি মানুষ", "মানুষ আমি", "একজন মানুষ",
    "TawZoon টিম থেকে বলছি", "টিম থেকে বলছি",
    "টিমের একজন", "টিমের সদস্য", "টিমের লোক", "টিমের পক্ষ থেকে",
]


_URL = re.compile(r"https?://\S+")

# Provider HTTP status registry + 429 cooldown (live 15 Dec
# 18:35: gemini-3.8-flash HTTP 429 quota, same exhausted
# model/key retried 3x per message, 30 refusals, every reply
# fell back). Key fingerprint is internal only, never logged.
_PROVIDER_STATUS = {}
_SLOT_COOLDOWN = {}
_STATUS_LOCK = threading.Lock()


def _key_fp(api_key):
    return hashlib.sha256(str(api_key).encode()).hexdigest()[:10]


def _record_status(kind, api_key, model, status):
    with _STATUS_LOCK:
        _PROVIDER_STATUS[(kind, _key_fp(api_key), model)] = \
            (status, _time.time())


def _last_status(kind, api_key, model):
    with _STATUS_LOCK:
        return _PROVIDER_STATUS.get(
            (kind, _key_fp(api_key), model), (None, 0))[0]


def _cooldown_seconds():
    try:
        return max(60, int(_env("AI_429_COOLDOWN_SECONDS", "1800")))
    except ValueError:
        return 1800


def _mark_cooldown(slot):
    name, kind, key, _u, model = slot
    until = _time.time() + _cooldown_seconds()
    with _STATUS_LOCK:
        _SLOT_COOLDOWN[(name, kind, _key_fp(key), model)] = until
    print(f"AI {name}/{model} HTTP 429 quota — cooldown "
          f"{_cooldown_seconds()}s, failing over", flush=True)
    return until


def _in_cooldown(slot, now=None):
    name, kind, key, _u, model = slot
    now = _time.time() if now is None else now
    with _STATUS_LOCK:
        until = _SLOT_COOLDOWN.get((name, kind, _key_fp(key), model), 0)
        if until and until <= now:
            _SLOT_COOLDOWN.pop((name, kind, _key_fp(key), model), None)
            return False
    return until > now


_PITCH_MARKERS = ("রিসেলিং করে আয়", "রেফারেন্স ইনকাম", "অ্যাপটা ডাউনলোড",
                  "রিসেলিং কাজ সম্পর্কে জানতে", "কাজ শুরু করতে",
                  "রিসেলিং শুরু", "কাজটা শুরু", "রিসেলিংয়ের কাজ শুরু",
                  "অ্যাপ ডাউনলোড", "অ্যাকাউন্ট খুল", "রেজিস্ট্রেশন করে",
                  "রিসেলার হিসেবে", "আয় করতে পারবেন", "ইনকাম করতে পারবেন")
_WORK_WORDS = ("kaj", "কাজ", "resell", "রিসেল", "income", "ইনকাম", "job",
               "চাকরি", "salary", "বেতন", "moderator", "মডারেটর", "team",
               "টিম", "reference", "রেফারেন্স", "shuru", "শুরু", "download",
               "ডাউনলোড", "register", "রেজিস্ট্রেশন", "account", "অ্যাকাউন্ট")


def _join_asked(customer_text="", context=""):
    """Explicit join/start in THIS message (or short follow-up
    to a work conversation) — the only pitch/link licence."""
    cust_ctx = " ".join(ln for ln in (context or "").splitlines()
                        if ln.startswith("customer:"))
    raised = ((customer_text or "") + " " + cust_ctx).lower()
    low_now = (customer_text or "").lower()
    if any(w in low_now for w in ("order", "অর্ডার", "product",
            "প্রোডাক্ট", "hoodie", "হুডি", "dam koto", "দাম কত")):
        return False
    join_now = any(w in low_now for w in (
        "kaj korte chai", "কাজ করতে চাই", "kaj chai", "কাজ চাই",
        "কাজ করতে আগ্রহী", "kaj korte agrohi",
        "join", "যোগ দি", "shuru korte", "শুরু করতে",
        "kivabe shuru", "কিভাবে শুরু", "account khul",
        "অ্যাকাউন্ট খুল", "register", "রেজিস্ট্রেশন",
        "link den", "link din", "link ta din", "link ta den",
        "link daw", "link dao", "link pathao", "link chai",
        "লিংক দেন", "লিংক দিন", "লিংকটা দিন", "লিংক চাই",
        "website link", "page link", "group link", "app link",
        "grup", "ওয়েবসাইট লিংক", "পেজ লিংক", "গ্রুপ লিংক",
        "interested", "interest", "আগ্রহী", "bistarito",
        "বিস্তারিত", "details den", "details din", "details chai",
        "reseller hote", "রিসেলার হতে", "kaj shuru", "কাজ শুরু",
        "income korte", "ইনকাম করতে", "moderator", "মডারেটর",
        "salary", "বেতন", "chakri", "চাকরি",
        "kivabe kaj", "কিভাবে কাজ", "কীভাবে কাজ", "kaj kivabe",
        "কাজ কিভাবে", "কাজ কীভাবে", "app kothay", "অ্যাপ কোথায়", "app কোথায়", "অ্যাপ kothay",
        "app pabo", "অ্যাপ পাবো", "অ্যাপ পাব", "download kothay",
        "ডাউনলোড কোথায়", "download kivabe", "ডাউনলোড কিভাবে",
        "app link", "অ্যাপ লিংক", "link abar", "লিংক আবার"))
    if low_now.strip(" ?।!.") in ("কিভাবে", "কীভাবে", "kivabe"):
        return True
    short_followup = len(low_now.split()) <= 3 and \
        any(w in low_now for w in ("tarpor", "তারপর", "hmm", "হুম",
            "link", "লিংক", "ji", "জি", "ha", "হ্যাঁ", "ok",
            "acha", "আচ্ছা", "den", "দেন", "din", "দিন")) and \
        any(w in raised for w in _WORK_WORDS)
    return join_now or short_followup or _reseller_interest(customer_text, context)


def _identity_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in ("ke apni", "k apny", "কে আপনি",
            "apni ke", "আপনি কে", "tumi ki ai", "তুমি কি ai",
            "আপনি কি ai", "bot naki", "বট নাকি", "robot naki",
            "মানুষ নাকি", "manush naki", "apnar nam ki",
            "আপনার নাম কি"))


def _correction_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in ("bhul bujh", "vul bujh", "ভুল বুঝ",
            "na bhai", "না ভাই", "oita na", "ami bolchi",
            "আমি বলছি", "bujho nai", "বুঝো নাই", "vul reply",
            "bhul reply", "ভুল রিপ্লাই", "faltu service",
            "baje service", "ফালতু সার্ভিস", "tumi vul",
            "তুমি ভুল"))


def _scolding_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return _correction_ask(customer_text) or any(
        m in low_c for m in ("faltu", "baje", "birokto", "ফালতু",
            "বাজে", "বিরক্ত", "khub kharap", "খুব খারাপ",
            "service kharap", "সার্ভিস খারাপ"))


def _assa_next_ask(customer_text=""):
    low_c = re.sub(r"[^a-z\u0980-\u09ff ]", " ",
                   (customer_text or "").lower())
    return any(m in low_c for m in (
        "assa bujsi", "accha bujhsi", "আচ্ছা বুঝছি", "akhone ki",
        "ekhon ki hoy", "ekhon ki hobe", "এখন কি হয়", "এখন কী হয়",
        "এখন কি হবে", "তারপর কি", "tarpor ki"))


def _download_problem_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in (
        "download hocche na", "download hoitese na",
        "download korte parsi na", "download korte pari na",
        "download hoyna", "download hoy na", "install hocche na",
        "install korte parsi na",
        "ডাউনলোড হচ্ছে না", "ডাউনলোড করতে পারছি না",
        "ডাউনলোড হয় না", "ইনস্টল হচ্ছে না", "download problem",
        "ডাউনলোড সমস্যা"))


# Reseller-interest understood from meaning/context (Sha Ali
# 16 Dec 00:01: not only 'কিভাবে' — as soon as interest in
# work/reselling/income/join/details is understood, same reply
# gets download+register+guide once; don't wait for re-asking).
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

def _reseller_interest(customer_text="", context=""):
    low = (customer_text or "").lower()
    if _download_problem_ask(customer_text):
        return False
    # Strong interest words count even beside product talk
    # ("reselling e interested, product details den").
    strong = any(w in low for w in (
        "আগ্রহী", "agrohi", "interested", "income", "ইনকাম",
        "earn", "আয়", "resell", "রিসেল", "kaj", "কাজ", "join"))
    if any(w in low for w in _NOT_INTEREST) and not strong:
        return False
    if any(w in low for w in _INTEREST_WORDS):
        return True
    # Bare details/ji/tarpor follow-up after customer work talk.
    cust_ctx = " ".join(ln for ln in (context or "").splitlines()
                        if ln.startswith("customer:")).lower()
    if len(low.split()) <= 4 and any(w in low for w in (
            "details", "বিস্তারিত", "ডিটেইলস", "bistarito",
            "aro jan", "আরো জান", "ji", "জি", "tarpor", "তারপর")) \
            and any(w in cust_ctx for w in _WORK_WORDS + _INTEREST_WORDS):
        return True
    return False

def _bujlam_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in (
        "bujlam na", "bujhlam na", "bujhi nai", "bujhte parlam na",
        "বুঝলাম না", "বুঝি নাই", "বুঝতে পারলাম না", "বুঝতে পারছি না"))


def _office_work_ask(customer_text=""):
    """Office AND work asked (text or voice transcript, any
    wording) — both parts must be answered. An explicit
    join/start ask is not this (it gets the work links)."""
    low_c = (customer_text or "").lower()
    if any(w in low_c for w in ("kaj korte chai", "কাজ করতে চাই",
            "join", "যোগ দি", "shuru korte", "শুরু করতে",
            "kaj korte cai")):
        return False
    return any(w in low_c for w in ("office", "অফিস", "ofis")) and any(
            w in low_c for w in ("ki kaj", "কি কাজ", "কী কাজ",
            "kaj koren", "কাজ করেন", "kaj koro", "কাজ করো",
            "kaj hoy", "কাজ হয়", "ki koren", "কি করেন",
            "ekhane ki", "এখানে কি", "এখানে কী", "apnara ki",
            "আপনারা কি", "kaj ki", "কাজ কি", "resell", "রিসেল",
            "ki koro", "কি করো", "apnara", "আপনারা",
            "ki hoy", "কি হয়", "কী হয়", "ekhane", "এখানে",
            "ki ki kaj", "কি কি কাজ", "kajer", "কাজের",
            "ki dhoroner", "কি ধরনের", "kivabe kaj", "কিভাবে কাজ"))


def _sentences(reply):
    # \s* not \s+: "চেক।সেখান" is two fragments glued
    # together, not one complete sentence.
    return [x.strip() for x in
            re.split(r"(?<=[।!?])\s*", (reply or "").strip())
            if x.strip()]


def _nfc(text):
    # Live identity slip: হয়ে/হয়ে and য় composition variants
    # dodged the exact repair patterns. Normalise first.
    return unicodedata.normalize("NFC", str(text or ""))


# A first-person/team identity claim in ANY wording (live #4:
# "TawZoon টিম থেকে বলছি" survived — intervening words and
# spelling variants slipped past exact-phrase repair AND the
# exact forbidden list). Legit team-work facts ("টিমের কাজ
# হয়", "টিম হিসেবে কাজ") are not identity claims.
_IDENTITY_CLAIM = re.compile(
    r"টিম\s*(?:থেকে|পক্ষ\s*থেকে|হয়ে|হয়ে)"
    r"|টিমের\s*(?:মানুষ|একজন|সদস্য|লোক|পক্ষ)"
    r"|আমি[^।,]{0,40}টিম[^।,]{0,40}(?:বলছি|আছি)"
    r"|আমি\s+(?:একজন\s+)?মানুষ|মানুষ\s+আমি")

# Sentence cut mid-thought (live weather "তথ্য আমার।" and
# dashboard "লিংকটা নিচে ।" from truncation/repair): a
# sentence ending on a dangling possessive/postposition/
# conjunction is never sent as-is.
_DANGLING_END = {
    "আমার", "আপনার", "তার", "তাদের", "নিচে", "উপরে", "কাছে",
    "থেকে", "জন্য", "সাথে", "মধ্যে", "উপর", "আগে", "পরে",
    "আর", "এবং", "কিন্তু", "যে", "করে", "দিয়ে", "নিয়ে",
    "হয়ে", "হয়ে", "বা",
    # Conditional clause cut before its main clause
    # (live hoodie: "ছবিটা পাঠালে" with nothing after).
    "পাঠালে", "দিলে", "হলে", "চাইলে", "করলে", "বললে",
    "গেলে", "নিলে", "থাকলে", "পারলে",
    # Live A-Z truncated endings (15 Dec evening): weather
    # "জেনে।", address "নম্বরটি।", return "এখানে।",
    # dashboard "ভিজিট।", balance "চেক।সেখান" — participle /
    # locative / definite-noun / verb-stem endings with the
    # finishing verb cut off are never sent.
    "জেনে", "দেখে", "শুনে", "বুঝে", "বলে", "পেয়ে", "গিয়ে",
    "এসে", "রেখে", "ধরে", "মিলিয়ে", "খুঁজে", "পাঠিয়ে",
    "এখানে", "ওখানে", "সেখানে", "এখান", "ওখান", "সেখান",
    "ভিতরে", "বাইরে", "পাশে", "সামনে", "পিছনে", "ভেতরে",
    "মাধ্যমে", "অনুযায়ী", "হিসেবে", "বিষয়ে", "সম্পর্কে",
    "নম্বরটি", "নাম্বারটি", "ঠিকানাটি", "লিংকটি", "কোডটি",
    "ছবিটি", "নামটি", "টাকাটি", "অর্ডারটি", "প্রোডাক্টটি",
    "ভিজিট", "চেক", "ক্লিক", "সার্চ", "লগইন", "ডাউনলোড",
    # Balance live truncation "লিংকে ।" + same locative class.
    "লিংকে", "লিংকটিতে", "পেজে", "অংশে", "অপশনে", "বাটনে",
    "ড্যাশবোর্ডে", "অ্যাকাউন্টে", "ওয়েবসাইটে", "অ্যাপে",
    "রেজিস্টার", "স্ক্রল", "ট্যাপ",
    # Infinitive cut before its main verb ("জানতে।" alone).
    "করতে", "বলতে", "জানতে", "দেখতে", "নিতে", "দিতে",
    "পেতে", "যেতে", "আসতে", "থাকতে", "বুঝতে", "শুনতে",
    "পাঠাতে", "খুলতে", "তুলতে", "কিনতে", "বুঝিয়ে",
    "যাতে", "যেন", "যখন", "তখন", "এখন",
}


def _incomplete_sentence(sent):
    s = (sent or "").strip().strip(" ,")
    if not s:
        return True
    if s.endswith((",", ":", "—", "-")):
        return True
    words = re.sub(r"[।!?]+$", "", s).split()
    if not words:
        return True
    # Title alone at the end does not complete a fragment.
    if words[-1] in ("স্যার", "ম্যাম") and len(words) > 1:
        words = words[:-1]
    return words[-1] in _DANGLING_END


def _money_amounts(reply):
    """All taka amounts in a reply, Bangla digits normalised."""
    text = (reply or "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    return [int(x) for x in re.findall(
        r"(?:৳|tk\.?|taka|টাকা|\$)\s?(\d+)|(\d+)\s?(?:৳|tk\.?|taka|টাকা)",
        text.lower()) for x in [next(g for g in x if g)]]


def _delivery_charge_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in (
        "delivery charge", "ডেলিভারি চার্জ", "delivery cost",
        "ডেলিভারি খরচ", "charge koto", "চার্জ কত")) and not any(
        m in low_c for m in ("ferot", "ফেরত", "return", "na nile",
                             "না নিলে", "ke dibe", "কে দিবে"))


DELIVERY_CHARGE_REPLY = (
    "ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে "
    "১২০ টাকা।")


def _delivery_charge_complete(reply):
    """Both known amounts, correctly paired: inside Dhaka
    70 AND outside Dhaka 120. Live truncation sent only
    "ঢাকার বাইরে, ম্যাম।" with the 120 eaten — a delivery
    answer missing either amount is never complete."""
    text = (reply or "").translate(
        str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    inside = re.search(
        r"(?:ঢাকার\s*)?ভিতরে[^।]{0,40}?(?<!\d)70(?!\d)"
        r"(?:\s*টাকা)?", text)
    outside = re.search(
        r"(?:ঢাকার\s*)?বাইরে[^।]{0,40}?(?<!\d)120(?!\d)"
        r"(?:\s*টাকা)?", text)
    return bool(inside and outside)



# --- COD + order total (22 Dec live A-Z: delivery+COD asked
# together got only delivery; total ask got details-ask with
# no total — money validation also rejected a correct total) ---
COD_REPLY = "হ্যাঁ, ক্যাশ অন ডেলিভারি আছে — পণ্য হাতে পেয়ে টাকা দিলেই হবে।"
DELIVERY_COD_REPLY = DELIVERY_CHARGE_REPLY + " " + COD_REPLY


def _cod_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return bool(re.search(r"\bcod\b", low_c)) or any(
        m in low_c for m in (
            "cash on delivery", "cash-on-delivery",
            "ক্যাশ অন ডেলিভারি", "ক্যাশ-অন-ডেলিভারি",
            "হাতে পেয়ে টাকা", "হাতে পেয়ে টাকা",
            "hate peye taka", "hate peye payment",
            "product hate peye", "পণ্য হাতে পেয়ে",
            "delivery te taka", "ডেলিভারিতে টাকা"))


def _cod_complete(reply):
    return any(m in (reply or "") for m in (
        "ক্যাশ অন ডেলিভারি", "হাতে পেয়ে টাকা", "হাতে পেয়ে টাকা"))


def _total_ask(customer_text=""):
    low_c = (customer_text or "").lower()
    return any(m in low_c for m in (
        "total koto", "total kot", "মোট কত", "mot koto",
        "সব মিলিয়ে কত", "sob miliye koto", "shob miliye koto",
        "কত পড়বে", "koto porbe", "কত আসবে", "koto asbe",
        "total ta", "মোটটা", "মোট টাকা"))


def _known_price(customer_text="", context=""):
    """Last exact product price already told to this customer
    (business line 'দাম: N টাকা'), else a price the customer
    stated ('2000 takar ...'). Never a delivery charge."""
    def _num(x):
        return int(str(x).translate(
            str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")).replace(",", ""))
    found = None
    for ln in (context or "").splitlines():
        if ln.startswith("customer:"):
            continue
        for m in re.finditer(
                r"(?:দাম|price)\s*[:：]?\s*([0-9০-৯][0-9০-৯,]*)\s*(?:টাকা|taka)?",
                ln.lower()):
            v = _num(m.group(1))
            if v > 120:
                found = v
    if found:
        return found
    m = re.search(r"([0-9০-৯][0-9০-৯,]*)\s*(?:টাকার|takar|টাকা দামের)",
                  (customer_text or "").lower())
    if m and _num(m.group(1)) > 120:
        return _num(m.group(1))
    return None


def _quantity(customer_text=""):
    t = (customer_text or "").lower().translate(
        str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    m = re.search(r"(?<![0-9])([1-9][0-9]?)\s*(?:ta|টা|টি|pcs|piece|পিস)\b", t)
    if not m:
        m = re.search(r"(?<![0-9])([1-9][0-9]?)\s*(?:টা|টি|পিস)", t)
    if m:
        return max(1, min(20, int(m.group(1))))
    for word, n in (("ekta", 1), ("একটা", 1), ("duita", 2),
                    ("দুইটা", 2), ("tinta", 3), ("তিনটা", 3),
                    ("charta", 4), ("চারটা", 4), ("pachta", 5),
                    ("পাঁচটা", 5)):
        if word in t:
            return n
    return 1


def _order_totals(customer_text="", context=""):
    """(inside_total, outside_total) or None if price unknown."""
    price = _known_price(customer_text, context)
    if not price:
        return None
    base = price * _quantity(customer_text)
    return base + 70, base + 120


def _total_reply(customer_text="", context=""):
    """Short total-first reply, or None if price unknown.
    Place known -> that total; unknown -> both totals."""
    totals = _order_totals(customer_text, context)
    if not totals:
        return None
    inside, outside = totals
    low_c = (customer_text or "").lower()
    outside_ask = any(m in low_c for m in (
        "dhakar baire", "ঢাকার বাইরে", "outside dhaka"))
    inside_ask = not outside_ask and any(m in low_c for m in (
        "dhakar vitore", "dhakar bhitore", "ঢাকার ভিতরে",
        "inside dhaka", "dhaka te", "ঢাকাতে", "ঢাকায়"))
    if outside_ask:
        reply = f"মোট {outside} টাকা পড়বে।"
    elif inside_ask:
        reply = f"মোট {inside} টাকা পড়বে।"
    else:
        reply = (f"ঢাকার ভিতরে মোট {inside} টাকা, "
                 f"ঢাকার বাইরে মোট {outside} টাকা।")
    if any(m in low_c for m in ("order korte", "অর্ডার করতে",
                                "order korbo", "অর্ডার করবো",
                                "nite chai", "নিতে চাই")):
        reply += " অর্ডার করতে নাম, মোবাইল, জেলা, থানা আর ঠিকানা পাঠান।"
    return reply


def _total_complete(reply, customer_text="", context=""):
    totals = _order_totals(customer_text, context)
    if not totals:
        return True  # price unknown: nothing to check against
    return any(t in _money_amounts(reply) for t in totals)

def _wrong_money(reply, customer_text="", context=""):
    amounts = _money_amounts(reply)
    if not amounts:
        return False
    # Correct order total from the price already in context
    # (22 Dec: a right total was rejected as invented money).
    if _total_ask(customer_text):
        totals = _order_totals(customer_text, context)
        if totals:
            price = _known_price(customer_text, context)
            allowed = {70, 120, price, totals[0], totals[1]}
            return not set(amounts) <= allowed
    # Known fact (Sha Ali 15 Dec): inside Dhaka 70, outside 120.
    if _delivery_charge_ask(customer_text) and \
            set(amounts) <= {70, 120}:
        text = (reply or "").translate(
            str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        swapped = re.search(r"ঢাকার\s*বাইরে[^।]{0,30}70\s*টাকা", text) or \
            re.search(r"ঢাকার\s*ভিতরে[^।]{0,30}120\s*টাকা", text)
        return bool(swapped)
    return True


def _assa_choice(reply):
    return any(w in (reply or "") for w in (
        "নাকি", "কোনটা", "কোন অংশ", "কোনটা জানতে",
        "অন্য কিছু", "কি করবেন", "কী করবেন"))


def _title_correction_ask(customer_text=""):
    """Customer correcting how to address them (madam/sir),
    any common Bangla/Banglish wording. Returns the title."""
    low_c = (customer_text or "").lower()
    if any(m in low_c for m in (
            "madam bolen", "madam bolben", "madam bole dakben",
            "madam dakben", "amake madam", "ami madam",
            "ami to madam", "ma'am bolen", "ma'am bolben",
            "mam bolen", "ম্যাম বলেন", "ম্যাম বলবেন",
            "ম্যাম বলে ডাকবেন", "ম্যাম ডাকবেন", "আমাকে ম্যাম",
            "আমি ম্যাডাম", "ami meye", "আমি মেয়ে", "ami mohila",
            "আমি মহিলা", "apu bolen", "আপু বলেন",
            "sir na madam", "স্যার না ম্যাম", "madam hobe",
            "ম্যাম হবে")):
        return "ম্যাম"
    if any(m in low_c for m in (
            "sir bolen", "sir bolben", "sir bole dakben",
            "sir dakben", "amake sir", "ami sir", "ami to sir",
            "স্যার বলেন", "স্যার বলবেন", "স্যার বলে ডাকবেন",
            "স্যার ডাকবেন", "আমাকে স্যার", "ami chele",
            "আমি ছেলে", "ami purush", "আমি পুরুষ",
            "bhaiya bolen", "ভাইয়া বলেন", "madam na sir",
            "ম্যাম না স্যার", "sir hobe", "স্যার হবে")):
        return "স্যার"
    return ""


_BLAME_MARKERS = ("আগে বলেননি", "আগে বলেন নাই", "বলেননি কেন",
                  "বলেন নাই কেন", "বলা উচিত ছিল",
                  "বলতে হতো", "জানাননি কেন", "জানান নাই কেন",
                  "আপনার ভুল", "আপনি ভুল বলেছেন",
                  "ঠিক করে বলেননি", "আগে জানালে")


def _blames_customer(reply):
    return any(m in (reply or "") for m in _BLAME_MARKERS)


def _title_bad_semantics(reply):
    """Madam/sir correction answered with wrong semantics
    (live: "আপনাকে আর কখনো বলা হবে না" — reads as never
    speaking to the customer again). A title correction
    gets ONLY the clean acknowledgement."""
    return bool(re.search(
        r"(?:আপনাকে[^।]{0,40})?(?:আর\s+)?কখনো[^।]{0,40}"
        r"(?:বলা|ডাকা)\s+হবে\s+না"
        r"|আপনাকে\s+আর\s+(?:বলব|ডাকব)\s+না"
        r"|আর\s+কখনো\s+(?:বলব|ডাকব)\s+না", reply or ""))


def _assumes_picture(reply, customer_text="", context=""):
    """Correction reply asking for a picture when neither the
    customer nor the context mentioned any picture/product
    (live A-Z: correction assumed a picture)."""
    if not (_correction_ask(customer_text)
            or _title_correction_ask(customer_text)):
        return False
    if not any(w in (reply or "") for w in (
            "ছবি", "স্ক্রিনশট")):
        return False
    raised = ((customer_text or "") + " " + (context or "")).lower()
    return not any(w in raised for w in (
        "ছবি", "photo", "picture", "screenshot", "স্ক্রিনশট",
        "product", "প্রোডাক্ট", "hoodie", "হুডি", "dam", "দাম",
        "price", "sku", "code", "কোড", "ata ase", "এটা আছে"))


def _repeated(reply):
    """Same sentence twice, or the reference point repeated
    (live A-Z reference repetition)."""
    sents = [re.sub(r"\s+", " ", s).strip(" ।!?")
             for s in _sentences(reply)]
    seen = set()
    for s in sents:
        if s and s in seen:
            return True
        seen.add(s)
    return (reply or "").count("রেফারেন্স ইনকাম") >= 2 or \
        (reply or "").count("রেফারেন্স") >= 3


def _validate_reason(reply, customer_text="", context=""):
    """'' if safe to send, else the exact reject reason (logged,
    never shown to the customer). Loosened (Sha Ali 15 Dec
    evening): only truly broken (dangling fragment), both
    titles, identity/team claim, unasked pitch, wrong facts
    (money/phone/form), a true stall, or a missing core part
    (agent identity / correction sorry / office+work) reject.
    Short 1-2 sentences (max ~320 chars) pass; bigger is rejected."""
    reply = _nfc(reply)
    customer_text = _nfc(customer_text)
    context = _nfc(context)
    if not reply or not BANGLA_LETTER.search(reply):
        return "empty-or-no-bangla"
    stripped = _URL.sub("", reply).replace("TawZoon", "")
    stripped = re.sub(r"SKU-\d+", "", stripped)
    if re.search(r"[A-Za-z]", stripped):
        return "english-words"
    if reply.strip().startswith(("হ্যালো স্যার", "হ্যালো ম্যাম")):
        return "fixed-hello"
    _cust = re.sub(r"[^\w\u0980-\u09ff ]", " ",
                   (customer_text or "").lower()).strip()
    if _cust in ("hello", "hi", "hey", "হ্যালো", "হাই") and any(
            w in reply for w in ("স্বাগতম", "রিসেলিং", "হ্যালো")):
        return "hi-welcome-pitch"
    lowered = reply.lower()
    if any(bad.lower() in lowered for bad in _FORBIDDEN) \
            or _IDENTITY_CLAIM.search(reply):
        return "forbidden-identity-or-form"
    _sura_ctx = any(w in (customer_text + " " + context).lower()
                    for w in ("sura", "সূরা", "সুরা", "fatiha", "ফাতিহা"))
    if not _sura_ctx and any(_incomplete_sentence(x)
                             for x in _sentences(reply)):
        return "incomplete-sentence"
    # Blaming wording is repaired to a warm re-ask in
    # repair_reply; formal-ish but clear Bangla is allowed
    # (live: strict formal/length rejects -> weak stall).
    if "স্যার" in reply and "ম্যাম" in reply:
        return "both-titles"
    # Delivery charge asked: BOTH amounts or it does not go
    # out (live: "ঢাকার বাইরে, ম্যাম।" — 120 missing).
    if _delivery_charge_ask(customer_text) and \
            not _delivery_charge_complete(reply):
        return "delivery-charge-incomplete"
    if _cod_ask(customer_text) and not _cod_complete(reply):
        return "cod-missing"
    if _total_ask(customer_text) and not _total_complete(
            reply, customer_text, context):
        return "total-missing"
    # Madam/sir correction: clean acknowledgement only, never
    # blame the customer for not saying it earlier.
    if _title_correction_ask(customer_text) and \
            _title_bad_semantics(reply):
        return "title-correction-semantics"
    if _title_correction_ask(customer_text) and \
            _blames_customer(reply):
        return "title-correction-blame"
    if _assumes_picture(reply, customer_text, context):
        return "correction-assumes-picture"
    if _repeated(reply):
        return "repetition"
    if any(x.lstrip().startswith(("এবং", "আর ", "কিন্তু", "তবে "))
           for x in _sentences(reply)):
        return "incomplete-sentence"
    if _bujlam_ask(customer_text):
        # Customer didn't understand — never misattribute it
        # to the agent, and actually explain the previous point.
        if any(w in reply for w in ("আমি বুঝলাম না", "আমি বুঝতে পারলাম না",
                                     "আমি বুঝতে পারছি না", "আমার বোঝা হয়নি",
                                     "আমি বুঝি নাই")):
            return "bujlam-misattribute"
    if _download_problem_ask(customer_text) and any(
            w in reply for w in ("রেজিস্টার", "রেজিস্ট্রেশন",
                                  "অ্যাকাউন্ট খুল", "গাইড ভিডিও",
                                  "রিসেলিং", "কাজ শুরু")):
        return "download-pitch"
    if _wrong_money(reply, customer_text, context):
        return "money-amount"
    if _URL.search(reply):
        return "ai-written-url"
    if any(p in reply for p in _PITCH_MARKERS) and \
            not _join_asked(customer_text, context):
        return "unasked-pitch"
    if _assa_next_ask(customer_text) and any(
            w in reply for w in ("রিসেলিং", "রেফারেন্স ইনকাম")) and \
            not _join_asked(customer_text, context):
        return "assa-reselling-push"
    # Assa without an explicit choice, a stray sorry, double
    # comma/title (repaired before validation) are NOT reasons
    # to stall a customer. Only a true stall/non-answer is.
    if any(x in reply for x in ("বুঝতে পারলাম না", "বুঝতে পারছি না",
                                "চেক করে জানাচ্ছি", "দেখে বলছি",
                                "জেনে জানাচ্ছি", "একটু অপেক্ষা করুন",
                                "পরিষ্কার করে বলবেন",
                                "কোন বিষয়ে জানতে চাচ্ছেন")) and \
            not _delivery_charge_ask(customer_text):
        return "generic-nonanswer"
    raised = ((customer_text or "") + " " + (context or "")).lower()
    _sura = any(w in raised for w in
            ("sura", "সূরা", "সুরা", "fatiha", "ফাতিহা", "আলহামদুলিল্লাহ"))
    # Sha Ali 22 Dec: replies too big — 1-2 short sentences
    # only (sura recitation excepted).
    if not _sura and (len(_sentences(reply)) > 2
                      or len(reply) > 320):
        return "too-long"
    if _PHONE.search(reply.replace("01337176925", "")):
        return "phone-number"
    if _identity_ask(customer_text) and "এজেন্ট" not in reply:
        return "identity-not-agent"
    if _correction_ask(customer_text) and not any(
            w in reply for w in ("দুঃখিত", "সরি", "sorry",
                                 "ক্ষমাপ্রার্থী", "মাফ করবেন")):
        return "correction-no-sorry"
    if _office_work_ask(customer_text):
        if "মোহাম্মদপুর" not in reply or not any(
                w in reply for w in ("রিসেলিং", "রেফারেন্স", "টিম")):
            return "office-work-incomplete"
    return ""


def validate_reply(reply, customer_text="", context=""):
    """True only if an AI reply is safe to send as-is."""
    return _validate_reason(reply, customer_text, context) == ""


_EN_WORDS = {
    "automatic": "অটোমেটিক", "admin": "অ্যাডমিন", "sir": "স্যার",
    "maam": "ম্যাম", "madam": "ম্যাম", "ok": "ঠিক আছে",
    "okay": "ঠিক আছে", "sorry": "দুঃখিত", "dashboard": "ড্যাশবোর্ড",
    "product": "প্রোডাক্ট", "order": "অর্ডার", "link": "লিংক",
    "download": "ডাউনলোড", "register": "রেজিস্টার",
    "registration": "রেজিস্ট্রেশন", "app": "অ্যাপ",
    "website": "ওয়েবসাইট", "online": "অনলাইন",
    "delivery": "ডেলিভারি", "charge": "চার্জ",
    "price": "দাম", "size": "সাইজ",
    "stock": "স্টক", "team": "টিম", "agent": "এজেন্ট",
    "human": "মানুষ", "account": "অ্যাকাউন্ট", "balance": "ব্যালেন্স",
    "withdraw": "উইথড্র", "course": "কোর্স", "video": "ভিডিও",
    "screenshot": "স্ক্রিনশট", "photo": "ছবি", "picture": "ছবি",
    "hello": "", "hi": "", "please": "", "thanks": "ধন্যবাদ",
    "thank": "ধন্যবাদ", "you": "", "welcome": "স্বাগতম",
}


def repair_reply(reply, customer_text="", context=""):
    """SAFE repairs only (live 23-step test: clause-dropping /
    truncating repair mutilated sentences — weather "আমার।",
    office order broken, voice "এবং" prefix, app "চেক করে।").

    Allowed: strip a fixed-hello / sorry / conjunction PREFIX,
    strip AI-written URLs/hashtags/markdown, identity
    replacements (টিমের মানুষ -> TawZoon-এর এজেন্ট), known
    English words -> Bangla, blaming -> warm re-ask, and
    one-title/double-comma cleanup. Nothing is cut, dropped,
    merged, completed or appended. Truly broken / pitch /
    wrong-fact replies stay as-is and _validate_reason
    rejects them -> correction retry rewrites the whole reply.
    """
    text = re.sub(r"\*\*|__", "", _nfc(reply)).strip()
    # "চেক।সেখান" — a danda glued to the next word hides two
    # fragments as one sentence; separate them so validation
    # and salvage can see (and drop) each fragment.
    text = re.sub(r"([।!?])(?=[\u0980-\u09ff])", r"\1 ", text)
    text = _URL.sub("", text)
    text = re.sub(r"#\S+", "", text)
    # Identity claims -> agent wording (safe replacement).
    text = re.sub(r"(TawZoon\s*(?:-এর\s+)?)?টিমের\s*(মানুষ|একজন|সদস্য|লোক)",
                  "TawZoon-এর এজেন্ট", text)
    text = re.sub(
        r"আমি\s+(?:TawZoon\s*(?:-এর\s+)?|আমাদের\s+)?টিম(?:ের)?"
        r"[^।,]{0,40}?(?=(?:,|।|$))",
        "আমি TawZoon-এর এজেন্ট", text)
    text = re.sub(
        r"(?:আমি\s+)?(?:TawZoon\s*(?:-এর\s+)?|আমাদের\s+)?টিম(?:ের)?\s*"
        r"(?:থেকে|পক্ষ\s*থেকে|হয়ে|হয়ে)[^।,]{0,40}?"
        r"(?:বলছি|কথা\s*বলছি|আছি)(?=(?:,|।|$))",
        "আমি TawZoon-এর এজেন্ট", text)
    text = re.sub(r"আমি\s+(একজন\s+)?মানুষ", "আমি এজেন্ট", text)
    text = re.sub(r"মানুষ\s+আমি", "এজেন্ট আমি", text)
    # Known English words -> Bangla (dashboard/delivery/app...)
    # instead of rejecting an otherwise strong reply.
    for _en, _bn in sorted(_EN_WORDS.items(),
                           key=lambda kv: -len(kv[0])):
        text = re.sub(r"(?<![A-Za-z])" + re.escape(_en) +
                      r"(?![A-Za-z])", _bn, text, flags=re.I)
    # Blaming bujlam wording -> warm re-ask, sentence kept.
    text = re.sub(r"কোন অংশটা\s*(বুঝেন নাই|বুঝতে পারেন নাই|বুঝলেন না|বুঝেননি)",
                  "কোন অংশটা আবার বলব", text)
    text = re.sub(r"(বুঝেন নাই|বুঝতে পারেন নাই|বুঝলেন না|বুঝেননি)",
                  "আবার বলব", text)
    # One locked title only: a madam/sir correction in the
    # customer words/context wins; else keep the first title.
    _said = ((customer_text or "") + " " + (context or "")).lower()
    if "স্যার" in text and "ম্যাম" in text:
        _want = _title_correction_ask(customer_text) or \
            _title_correction_ask(_said)
        if _want == "ম্যাম":
            text = text.replace("স্যার", "ম্যাম")
        elif _want == "স্যার":
            text = text.replace("ম্যাম", "স্যার")
        else:
            _first = "স্যার" if text.index("স্যার") < text.index("ম্যাম") \
                else "ম্যাম"
            text = text.replace(
                "ম্যাম" if _first == "স্যার" else "স্যার", _first)
    for _title in ("স্যার", "ম্যাম"):
        if text.count(_title) > 1:
            _head, _rest = text.split(_title, 1)
            text = _head + _title + _rest.replace(_title, "")
            text = re.sub(r"\s+([।,!?])", r"\1", text)
            text = re.sub(r",\s*([।!?])", r"\1", text)
    text = re.sub(r",\s*,+", ",", text)
    text = re.sub(r"(আমি\s+)+", "আমি ", text)
    text = re.sub(r"TawZoon-এর\s+আমি\s+TawZoon-এর\s+এজেন্ট",
                  "আমি TawZoon-এর এজেন্ট", text)
    # Safe prefixes only: fixed hello, unneeded sorry clause,
    # dangling conjunction — the rest of the sentence is kept
    # whole or validation rejects it for a rewrite.
    text = re.sub(r"^\s*হ্যালো\s+(স্যার|ম্যাম)\s*[,।!]?\s*", "", text)
    text = re.sub(r"^\s*হ্যালো\s*[,।!]?\s*", "", text)
    if not _scolding_ask(customer_text):
        text = re.sub(
            r"^(জি|হ্যাঁ)?\s*(স্যার|ম্যাম)?\s*[,।]?\s*"
            r"(দুঃখিত|সরি)\s*(স্যার|ম্যাম)?\s*[,।]?\s*"
            r"(আমি\s+)?ভুল\s+বুঝ(?:েছিলাম|েছি|ছিলাম)\s*[,।]\s*",
            "", text).strip()
        text = re.sub(
            r"^(আমি\s+)?ভুল\s+বুঝ(?:েছিলাম|েছি|ছিলাম)\s*[,।]\s*",
            "", text).strip()
        text = re.sub(
            r"^(জি|হ্যাঁ)?\s*(স্যার|ম্যাম)?\s*[,।]?\s*"
            r"(দুঃখিত|সরি)\s*(স্যার|ম্যাম)?\s*[,।]\s*",
            "", text).strip()
    text = re.sub(r"^(এবং|আর|কিন্তু|তবে)\s+", "", text)
    # Exact duplicate sentence said twice (reference
    # repetition): keep the first, drop the repeat whole —
    # never cut inside a sentence.
    _seen_s, _uniq = set(), []
    for _s in _sentences(text):
        _key = re.sub(r"\s+", " ", _s).strip(" ।!?")
        if _key and _key in _seen_s:
            continue
        _seen_s.add(_key)
        _uniq.append(_s)
    text = " ".join(_uniq)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([।,!?])", r"\1", text).strip(" ,")
    text = re.sub(r"^[,।!\s]+", "", text)
    return text


def _salvage_reply(reply, customer_text="", context=""):
    """Last resort AFTER correction retry: a provider DID
    answer, so never stall. Keep only its complete, safe
    sentences (no dangling fragment, pitch, identity claim,
    phone, wrong money, stall line or unknown English).
    A partial-but-true answer beats "চেক করে জানাচ্ছি".
    Returns "" when nothing safe remains."""
    text = repair_reply(reply, customer_text, context)
    _want0 = _title_correction_ask(customer_text)
    if _want0 and _title_bad_semantics(text):
        return (f"ঠিক আছে, এখন থেকে {_want0} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    # Delivery charge: incomplete salvage is replaced whole
    # with the direct fact — never one amount alone.
    if _delivery_charge_ask(customer_text) and _cod_ask(customer_text) and \
            not (_delivery_charge_complete(text) and _cod_complete(text)):
        return DELIVERY_COD_REPLY
    if _delivery_charge_ask(customer_text) and \
            not _delivery_charge_complete(text):
        return DELIVERY_CHARGE_REPLY
    if _cod_ask(customer_text) and not _cod_complete(text):
        return COD_REPLY
    if _total_ask(customer_text) and not _total_complete(
            text, customer_text, context):
        return _total_reply(customer_text, context) or text
    kept = []
    for sent in _sentences(text):
        if _incomplete_sentence(sent):
            continue
        # Blame / assumed-picture / repeated-reference
        # sentences never go out, even in salvage.
        if _title_correction_ask(customer_text) and \
                _blames_customer(sent):
            continue
        if _assumes_picture(sent, customer_text, context):
            continue
        if sent.count("রেফারেন্স") >= 2 and \
                any("রেফারেন্স" in k for k in kept):
            continue
        if "রেফারেন্স" in sent and \
                sum(k.count("রেফারেন্স") for k in kept) >= 2:
            continue
        if _IDENTITY_CLAIM.search(sent) or _PHONE.search(sent.replace("01337176925", "")):
            continue
        if _wrong_money(sent, customer_text, context):
            continue
        if any(bad.lower() in sent.lower() for bad in _FORBIDDEN):
            continue
        stripped = _URL.sub("", sent).replace("TawZoon", "")
        if re.search(r"[A-Za-z]", re.sub(r"SKU-\d+", "", stripped)):
            continue
        if any(x in sent for x in ("বুঝতে পারলাম না",
                                    "চেক করে জানাচ্ছি", "দেখে বলছি",
                                    "জেনে জানাচ্ছি")):
            continue
        if any(p in sent for p in _PITCH_MARKERS) and \
                not _join_asked(customer_text, context):
            continue
        if _download_problem_ask(customer_text) and any(
                w in sent for w in ("রেজিস্টার", "রেজিস্ট্রেশন",
                                     "অ্যাকাউন্ট খুল", "গাইড ভিডিও",
                                     "রিসেলিং", "কাজ শুরু")):
            continue
        if _assa_next_ask(customer_text) and any(
                w in sent for w in ("রিসেলিং", "রেফারেন্স ইনকাম")) and \
                not _join_asked(customer_text, context):
            continue
        kept.append(sent)
    out = " ".join(kept[:2]).strip()
    if len(out) > 320 and kept:
        out = kept[0]
    # Office+work asked (voice transcript included): a generic
    # sorry or office-only salvage is NOT an answer — complete
    # it with the known fact, both parts, complete sentences.
    if _office_work_ask(customer_text):
        _core = ("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ। "
                 "এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।")
        if "মোহাম্মদপুর" in out and any(
                w in out for w in ("রিসেলিং", "রেফারেন্স")):
            return out
        if "মোহাম্মদপুর" in out:
            return out + " এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।"
        _sorry = [s for s in kept if any(
            w in s for w in ("দুঃখিত", "সরি"))]
        if _sorry and _correction_ask(customer_text):
            return _sorry[0] + " " + _core
        return _core
    # Title correction with only blame salvaged away: clean
    # acknowledgement with that one title, never a stall.
    _want = _title_correction_ask(customer_text)
    if _want and not out:
        return (f"ঠিক আছে, এখন থেকে {_want} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    return out if BANGLA_LETTER.search(out) else ""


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
    gemini_model = _env("GEMINI_MODEL", "gemini-3.8-flash")
    if gemini_model in ("gemini-2.0-flash", "gemini-2.5-flash",
                        "gemini-2.5-flash-lite"):  # 404 dead live
        gemini_model = "gemini-3.8-flash"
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
def _ask_gemini(api_key, model, message, image_url=None, image_bytes=None, image_mime=None, system_prompt=None, temperature=0.25, timeout=10, max_tokens=900, json_mode=False, audio_bytes=None, audio_mime=None, no_thinking=False):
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
    # Lite OCR eyes (15 Dec logs): lite models 400
    # INVALID_ARGUMENT on the full payload (generationConfig /
    # thinkingConfig / responseMimeType unsupported there), so
    # screenshot OCR on a lite model sends the MINIMAL payload:
    # one text part (extract prompt + message) + inline image,
    # no system_instruction, no generationConfig at all. The
    # parser already pulls JSON out of plain text. Big models
    # keep the exact payload as before; conversation unchanged.
    _lite = "lite" in str(model).lower()
    def _payload(minimal):
        if minimal:
            text = "\n\n".join(
                t for t in (system_prompt, message) if t)
            mparts = [{"text": text}] + [
                pt for pt in parts if "inline_data" in pt]
            return {"contents": [{"role": "user", "parts": mparts}]}
        return {
            **({} if system_prompt == "" else
               {"system_instruction": {"parts": [{"text": system_prompt or SYSTEM_PROMPT}]}}),
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature,
                "maxOutputTokens": max_tokens,
                **({"responseMimeType": "application/json"}
                   if json_mode and not _lite else {}),
                **({"thinkingConfig": {"thinkingBudget": 0}}
                   if (json_mode or no_thinking) and not _lite
                   else {})},
        }
    def _post(payload):
        return requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent",
            headers={"x-goog-api-key": api_key,
                     "Content-Type": "application/json"},
            json=payload, timeout=timeout)
    try:
        response = _post(_payload(minimal=_lite and json_mode))
        if response.status_code == 400 and json_mode \
                and not (_lite and json_mode):
            # Any other model rejecting the OCR config: one
            # minimal-payload retry on the same slot.
            print(f"Gemini {model} OCR 400 — minimal retry",
                  flush=True)
            response = _post(_payload(minimal=True))
    except requests.RequestException as error:
        _record_status("gemini", api_key, model, 0)
        print(f"Gemini {model} failed: {type(error).__name__}",
              flush=True)
        return None
    _record_status("gemini", api_key, model, response.status_code)
    if response.status_code != 200:
        print(f"Gemini {model} refused ({response.status_code}): "
              f"{getattr(response, 'text', '')[:200]}", flush=True)
        return None
    try:
        cand = response.json()["candidates"][0]
        parts_out = cand["content"]["parts"]
        out = "".join(p.get("text", "") for p in parts_out).strip()
        if not out:
            print(f"Gemini {model} empty reply "
                  f"finish={cand.get('finishReason')}", flush=True)
        return out or None
    except (KeyError, IndexError, TypeError):
        print(f"Gemini {model} unparseable: "
              f"{getattr(response, 'text', '')[:200]}", flush=True)
        return None


def _ask_openai_compatible(api_key, base_url, model, name, message, image_url=None, system_prompt=None, temperature=0.25, image_bytes=None, image_mime=None, timeout=10):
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
                "max_tokens": 600,
            },
            timeout=timeout,
        )
    except requests.RequestException as error:
        _record_status("openai", api_key, model, 0)
        print(f"{name} {model} failed: {type(error).__name__}", flush=True)
        return None
    _record_status("openai", api_key, model, response.status_code)
    if response.status_code != 200:
        print(f"{name} refused ({response.status_code}): {response.text[:200]}")
        return None
    try:
        return response.json()["choices"][0]["message"]["content"].strip() or None
    except (KeyError, IndexError, TypeError):
        return None



EXTRACT_PROMPT = """You are the eyes for TawZoon: LOOK at the whole
customer picture first, whatever it is — product photo, product
page/post, comment/chat/text screenshot, app screen, logo/brand
mark, banner, document, person or scene — and READ ALL visible
text in it (logo/brand words, header/footer, title, SKU/code,
price, buttons, comment/chat lines) in reading order.
The image may be a plain product photo, OR a screenshot of a product
page/post/app screen containing the product picture plus visible UI
text (title, SKU/code, price, buttons, other products).
Reply with ONLY one JSON object, no markdown, no explanation:
{"kind":"product|text|app_ui|logo|other","sku":"","name":"","name_truncated":false,
 "description":"","price_visible":"","details_visible":"",
 "ambiguous":false,"candidates":[{"sku":"","name":"","price_visible":""}],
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
  name_truncated true. A logo/brand/shop/page/person name (e.g.
  the word TawZoon in a logo or header) is NEVER a product title:
  it goes in visible_text only, name stays empty.
- MAIN product = the largest/central product, the one whose page/post
  this is, or the one the customer caption points to.
- description: what the MAIN product/picture ACTUALLY looks like,
  in one short plain sentence (Bangla or English): product type,
  colour, design/pattern, material-looking, for men/women/kids —
  ONLY what is clearly visible. For a non-product picture, one
  short sentence on what the screen/scene/logo shows. Never guess
  a brand/model/material you cannot actually see; empty if unclear.
- price_visible: the price text shown FOR THE MAIN product, copied
  exactly (e.g. "৳800", "800 টাকা", crossed old price + sale price
  both if both are shown, labelled old/sale). ONLY if that price
  clearly belongs to the main product; a price of a related/other
  product, delivery charge, balance or phone number is NOT it.
  Empty if no main-product price is readable — never estimate.
- details_visible: other readable main-product facts, short:
  sizes, colours, stock/in-stock/out-of-stock, discount/offer,
  delivery charge, rating — only text actually visible, empty
  if none. In candidates, price_visible is that candidate's own
  visible price under the same rule.
- If several different products are shown (grid/list/related items)
  and no single main product is clear, set ambiguous true, leave
  sku/name empty, and list up to 4 visible products in candidates
  with their visible sku/name. If one main product IS clear, set
  ambiguous false and ignore smaller/related products.
- kind product: ONLY an actual product photo, or a product page/post
  screenshot where a product for sale is actually shown.
  kind text: a text/comment/chat/message/post screenshot with NO
  product for sale shown — e.g. a Facebook comment/replies thread,
  Messenger/WhatsApp chat, or a text post about reselling/work.
  Words like product/reselling/price in the text do NOT make it
  kind product when no product itself is shown. For kind text set
  sku/name empty and candidates [] (a visible SKU code in the text
  may still go in sku), and copy the key comment/message lines
  into visible_text so the reply can use that context.
  kind app_ui: an app/website screen with no single product for sale
  (dashboard, orders, balance, login, error, settings...).
  kind logo: a logo/brand mark, shop/page logo, profile picture,
  icon or banner where NO sellable product itself is shown — a
  logo is NEVER a product, even our own TawZoon logo. Set sku/name
  empty, candidates [], and put the logo/brand words in
  visible_text. (Logo/header PLUS a shown product for sale =
  kind product for that product; logo words only in visible_text.)
  kind other: anything else with no product for sale shown
  (person, scene, document, receipt, notice...).
- visible_text: ALL readable visible text that explains the
  picture, in reading order — logo/brand words, header, comment/
  chat lines, buttons, footer (max 1200 chars). Do not include
  phone numbers.
- Plain product photo with no readable text: kind product, sku and
  name empty, ambiguous false, but description still says what
  the product looks like.
- Look at the WHOLE picture carefully before answering: corners,
  small text under/beside the product, price tags, size labels
  and buttons count. Blurry/cut-off text: copy only the part you
  can truly read, never complete it by guessing."""


def _clean_sku(value):
    """Visible product code only; never a phone/price/date number."""
    raw = str(value or "").strip().upper()
    raw = raw.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    m = re.search(r"\b(?:SKU|TNX)\s*[-:#]?\s*([A-Z0-9][A-Z0-9-]{2,})\b", raw)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(\d{4,7})", raw)
    return m.group(1) if m else ""


def _clean_visible_fact(value, cap=240):
    """Description/details read from the picture: plain short
    text, never a phone number carried out of a screenshot."""
    text = re.sub(r"\s+", " ", str(value or "")).strip(" \"'।,")
    text = re.sub(r"(?:\+?880|0)1[3-9]\d{8}", "", text).strip()
    if text.upper() in ("NONE", "NULL", "N/A"):
        return ""
    return text[:cap]


def _clean_price_visible(value):
    """Visible main-product price text only: must carry a digit,
    never a phone number, never an invented amount."""
    text = _clean_visible_fact(value, cap=80)
    digits = text.translate(str.maketrans("০১২৩৪৫৬৭৮৯",
                                          "0123456789"))
    if not re.search(r"\d", digits):
        return ""
    if re.search(r"(?:\+?880|0)1[3-9]\d{8}", digits):
        return ""
    return text


def _clean_name(value):
    name = re.sub(r"\s+", " ", str(value or "")).strip(" \"'।,")
    if name.upper() in ("NONE", "NULL", "N/A"):
        return ""
    return name[:160]


NON_PRODUCT_KINDS = ("text", "app_ui", "logo", "other")

_BRAND_ONLY_TOKENS = {
    "tawzoon", "tawzoonbd", "তাওজুন", "তাওয়জুন", "logo", "লোগো",
    "brand", "shop", "store", "page", "profile", "official",
    "facebook", "whatsapp", "messenger", "bd", "bangladesh",
}

_NON_PRODUCT_TEXT_RE = re.compile(
    r"comment|reply|replies|inbox|message|chat|logo|লোগো|"
    r"কমেন্ট|ইনবক্স|মেসেজ|write a|public comment|"
    r"কাজ করতে আগ্রহী|অভিজ্ঞতা আছে", re.I)


def _is_brand_only_name(value):
    """True when a read 'name' is only brand/logo words."""
    tokens = re.findall(r"[\w\u0980-\u09FF]+",
                        str(value or "").lower())
    return bool(tokens) and all(t in _BRAND_ONLY_TOKENS
                                for t in tokens)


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
    visible_raw = re.sub(r"\s+", " ",
                         str(data.get("visible_text") or ""))
    # Never carry a phone number out of a screenshot.
    visible_raw = re.sub(r"(?:\+?880|0)1[3-9]\d{8}", "", visible_raw)
    if kind not in ("product", "text", "app_ui", "logo", "other"):
        if _is_brand_only_name(data.get("name")):
            kind = "logo"
        elif data.get("sku") or data.get("name"):
            kind = "product"
        elif visible_raw:
            kind = "text"
        else:
            kind = ""
    candidates, seen = [], set()
    for item in data.get("candidates") or []:
        if not isinstance(item, dict):
            continue
        cand = {"sku": _clean_sku(item.get("sku")),
                "name": _clean_name(item.get("name")),
                "price_visible": _clean_price_visible(
                    item.get("price_visible"))}
        key = (cand["sku"], cand["name"].lower())
        if (cand["sku"] or cand["name"]) and key not in seen:
            seen.add(key)
            candidates.append(cand)
    main_sku = _clean_sku(data.get("sku"))
    main_name = _clean_name(data.get("name"))
    description = _clean_visible_fact(data.get("description"))
    price_visible = _clean_price_visible(data.get("price_visible"))
    details_visible = _clean_visible_fact(
        data.get("details_visible"))
    # Deterministic eyes guard: a brand/logo word read as the
    # "product name" (live: TawZoon logo treated as a product)
    # is a logo, never a product — unless a real SKU was read.
    if kind == "product" and not main_sku \
            and _is_brand_only_name(main_name):
        kind = "logo"
    # Comment/chat/logo markers in the read text + no SKU + no
    # real product title = non-product picture mislabelled
    # product; the AI answers from the text, never not-found.
    if kind == "product" and not main_sku and not main_name \
            and _NON_PRODUCT_TEXT_RE.search(visible_raw):
        kind = "text"
    if kind in NON_PRODUCT_KINDS:
        # Non-product screenshot (comment/chat/app/logo/other): a name
        # read from the text (a person, a page) is NOT a product
        # title and must never enter exact product search. A
        # visible SKU code in the text may still be answered.
        main_name, candidates = "", []
        # A balance/other number on a non-product screen is not
        # a product price; description (what the screen shows)
        # is kept so the reply can match the picture.
        price_visible, details_visible = "", ""
    # A visible main SKU/title (e.g. one post showing 4 colours of
    # the SAME product) wins over an ambiguous flag — never erase it.
    ambiguous = (kind == "product"
                 and data.get("ambiguous") is True
                 and len(candidates) > 1 and not main_sku)
    return {
        "kind": kind,
        "sku": "" if ambiguous else main_sku,
        "name": "" if ambiguous else main_name,
        "name_truncated": data.get("name_truncated") is True,
        "description": description,
        "price_visible": "" if ambiguous else price_visible,
        "details_visible": "" if ambiguous else details_visible,
        "ambiguous": ambiguous,
        "candidates": candidates[:4],
        "visible_text": visible_raw.strip()[:1200],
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
    """Best merged extraction: SKU wins, then candidates/name.

    Eyes voting: several slots reading a non-product picture
    (logo/text/chat) beat a slot that called it an empty
    product — a logo must not become exact-not-found. A real
    SKU/title/candidates still win exactly as before, and the
    longest read text is carried onto the winning info."""
    infos = [i for i in infos if i]
    if not infos:
        return {}
    longest_text = max((i.get("visible_text") or "" for i in infos),
                       key=len, default="")
    def _with_text(info):
        # Enrich the winner with what other eyes read: longest
        # visible text/description, first visible price/details.
        extra = {}
        if longest_text and not info.get("visible_text"):
            extra["visible_text"] = longest_text
        for field in ("description", "details_visible"):
            best = max((i.get(field) or "" for i in infos),
                       key=len, default="")
            if best and len(best) > len(info.get(field) or ""):
                extra[field] = best
        if not info.get("price_visible"):
            for i in infos:
                if i.get("price_visible") and \
                        i.get("kind") == "product":
                    extra["price_visible"] = i["price_visible"]
                    break
        if extra:
            info = dict(info); info.update(extra)
        return info
    for info in infos:
        if info.get("sku"):
            return _with_text(info)
    non_product = [i for i in infos
                   if i.get("kind") in NON_PRODUCT_KINDS]
    productish = [i for i in infos if i.get("kind") == "product"]
    if non_product and not any(i.get("candidates") for i in infos) \
            and all(not i.get("name") or _is_brand_only_name(i.get("name"))
                    for i in productish) \
            and (len(non_product) >= 2 or not productish
                 or any(i.get("kind") == "logo" for i in non_product)):
        return max(non_product,
                   key=lambda i: len(i.get("visible_text") or ""))
    cand_skus = {c["sku"] for i in infos for c in i.get("candidates") or []
                 if c.get("sku")}
    if len(cand_skus) == 1:
        merged = dict(infos[0]); merged["sku"] = cand_skus.pop()
        merged["ambiguous"] = False
        return _with_text(merged)
    for info in infos:
        if info.get("name") or info.get("candidates"):
            return _with_text(info)
    if non_product:
        return max(non_product,
                   key=lambda i: len(i.get("visible_text") or ""))
    return _with_text(infos[0])


def extract_screenshot_product_info(image_bytes=None, image_mime=None,
                                    caption="", image_url=None):
    """Vision OCR -> parse_screenshot_extraction.

    Gemini vision uses the SAME quota failover as conversation
    replies: _expanded_slots() puts the lite models in the first
    parallel wave, 429 slots enter cooldown and are skipped, and
    a dead (key, model) is never retried. If no SKU/name/
    candidates come back, enlarged text-band crops are retried
    on fresh/untried slots. Returns {} only when every vision
    attempt fails — caller then uses visual/category search.
    Visible text only; claim needs exact catalog match.
    """
    if not image_bytes and not image_url:
        return {}
    message = ("Read this customer image/screenshot and return the JSON."
               + (f" Customer caption: {caption}" if caption else ""))
    slots = provider_slots()
    # Gemini-only expansion here: other vision providers remain
    # the final fallback below, exactly as before. The product
    # visual search itself is untouched by this routing.
    candidates = _expanded_slots(
        [s for s in slots if s[1] == "gemini"])
    variants = _ocr_image_variants(image_bytes, image_mime) \
        if image_bytes else [(None, None)]
    attempted = set()

    def _ident(slot):
        return (slot[1], _key_fp(slot[2]), slot[4])

    def run_round(img_bytes, img_mime, limit=4, allow_reuse=False):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        fresh = [s for s in candidates if not _in_cooldown(s)]
        ordered = [s for s in fresh if _ident(s) not in attempted]
        if allow_reuse:
            # A crop is a different image, so a slot that merely
            # read no SKU/name may look again — but only after
            # untried slots, and never one in 429 cooldown.
            ordered += [s for s in fresh if _ident(s) in attempted]
        use = ordered[:limit]
        if not use:
            return []
        attempted.update(_ident(s) for s in use)
        def ask(slot):
            name, _k, key, _u, model = slot
            reply = _ask_gemini(key, model, message,
                                image_url=image_url if not img_bytes else None,
                                image_bytes=img_bytes, image_mime=img_mime,
                                system_prompt=EXTRACT_PROMPT,
                                temperature=0, timeout=12,
                                max_tokens=1600, json_mode=True)
            if not reply and _last_status("gemini", key, model) == 429:
                _mark_cooldown(slot)
            info = parse_screenshot_extraction(reply)
            if not info:
                print(f"Screenshot OCR {name}/{model}: no usable JSON "
                      f"({str(reply)[:100]!r})", flush=True)
            return info
        infos = []
        ex = ThreadPoolExecutor(max_workers=len(use))
        futs = [ex.submit(ask, s) for s in use]
        try:
            done_iter = as_completed(futs, timeout=13)
        except TypeError:
            done_iter = as_completed(futs)
        try:
         for fut in done_iter:
            try:
                info = fut.result()
            except Exception:
                continue
            infos.append(info)
            # Safe early exit: a visible SKU is the strongest OCR
            # result and _merge_ocr returns the first SKU anyway,
            # so waiting for slower slots cannot change the claim.
            # (Name/candidates still wait: a later SKU could win.)
            if info and info.get("sku"):
                break
        except Exception:
            pass  # round deadline: slow slots cannot hold reply
        ex.shutdown(wait=False)
        return infos

    info = _merge_ocr(run_round(variants[0][0], variants[0][1]))
    if not info:
        # First wave produced nothing usable (e.g. every slot in
        # it 429'd): one failover wave of untried fresh slots on
        # the full image, same as conversation replies. Dead
        # slots are in cooldown now and cannot be retried.
        info = _merge_ocr(run_round(variants[0][0], variants[0][1],
                                    limit=6))
    if info.get("sku") or info.get("name"):
        return info
    if info.get("kind") in NON_PRODUCT_KINDS \
            and (info.get("visible_text")
                 or info.get("description")):
        # Understood non-product screenshot: do not retry text-band
        # crops (they could hallucinate a product from comment
        # text); the AI layer answers from this context.
        return info
    if info.get("kind") == "product" and info.get("description") \
            and not info.get("visible_text"):
        # Plain product photo, no text to OCR: the eyes already
        # described it; text-band crops have nothing to read.
        return info
    # Retry: text-band crops on untried fresh slots first
    # (lite failover included); never a hard-coded alternate
    # model, never a slot in 429 cooldown.
    for vb, vm in variants[1:]:
        retry = _merge_ocr(run_round(vb, vm, limit=3,
                                     allow_reuse=True))
        merged = _merge_ocr([info, retry])
        if merged.get("sku") or merged.get("name") \
                or merged.get("candidates") \
                or (merged.get("kind") in NON_PRODUCT_KINDS
                    and (merged.get("visible_text")
                         or merged.get("description"))):
            return merged
        info = merged or info
    if info:
        return info
    for slot in slots:
        name, kind, key, base_url, model = slot
        if kind == "gemini" or _in_cooldown(slot):
            continue
        reply = _ask_openai_compatible(
            key, base_url, model, name, message, image_url=image_url,
            system_prompt=EXTRACT_PROMPT, temperature=0,
            image_bytes=image_bytes, image_mime=image_mime)
        if not reply and _last_status(kind, key, model) == 429:
            _mark_cooldown(slot)
        info = parse_screenshot_extraction(reply)
        if info:
            return info
    return {}


def classify_clear_nonproduct_picture(image_bytes=None,
                                      image_mime=None, caption=""):
    """Second-eye gate after exact visual search found no
    exact product and first OCR read nothing. Structured
    re-read only: returns the extraction ONLY for a clear
    text/chat, logo/brand or app screen with visible text
    and no sellable-product evidence. Product/other/empty
    (sellable or unclear) returns None, so the caller keeps
    exact-not-found and never sends a generic collection
    reply for an absent item."""
    info = extract_screenshot_product_info(
        image_bytes=image_bytes, image_mime=image_mime,
        caption=caption) or {}
    if info.get("kind") in ("text", "logo", "app_ui") \
            and str(info.get("visible_text") or "").strip() \
            and not info.get("sku") and not info.get("name") \
            and not info.get("candidates") \
            and not info.get("ambiguous"):
        return info
    return None


def extract_product_query_from_image(image_bytes=None, image_mime=None, caption=""):
    """Back-compat wrapper: visible SKU/name query, or ''."""
    info = extract_screenshot_product_info(image_bytes, image_mime, caption)
    if info.get("sku"):
        return "SKU-" + info["sku"]
    return info.get("name") or ""



TRANSCRIBE_PROMPT = """Listen to this WHOLE voice note carefully,
from the first quiet word to the last, ignoring background noise,
music and other people; follow the main speaker. Transcribe
exactly as spoken. The speaker may use Bangla, Banglish or
English, often about TawZoon reselling: words like TawZoon,
রিসেলিং/reselling, প্রোডাক্ট/product, SKU code (e.g. SKU-32633),
দাম/dam, অর্ডার/order, ডেলিভারি, অ্যাকাউন্ট, রেজিস্টার, ডাউনলোড,
ড্যাশবোর্ড, ব্যালেন্স, উত্তোলন/withdraw, অফিস, মোহাম্মদপুর,
মডারেটর, রেফারেন্স, হুডি/hoodie, শার্ট, প্যান্ট, জুতা, বোরকা,
শাড়ি, সাইজ, কালার. Write numbers, prices, phone numbers and
SKU codes exactly as spoken, digit by digit. Return ONLY the
transcript text, in the language/script they used, no explanation,
no quotes, no translation, no speaker labels. Never invent words
you did not hear; if a word is truly unclear, write your best
hearing of it. If there is no clear speech, return empty."""

def _clean_transcript(reply):
    text = re.sub(r"\s+", " ", str(reply or "")).strip()
    text = re.sub(r"^```\w*\s*|\s*```$", "", text).strip(" \"'")
    text = re.sub(r"^(transcript|transcription)\s*:\s*", "", text, flags=re.I)
    text = re.sub(r"^\s*(speaker|বক্তা)\s*\d*\s*:\s*", "", text, flags=re.I)
    text = re.sub(r"\[(inaudible|unclear|music|noise|background[^\]]*)\]",
                  "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip()
    if text.lower() in ("empty", "none", "no speech", "[no speech]",
                        "no clear speech", "inaudible"):
        return ""
    return text[:1000]

def _sniff_audio_mime(audio_bytes, audio_mime):
    """Real container from magic bytes beats a wrong/absent
    Content-Type (Messenger often serves octet-stream/mp4;
    WhatsApp ogg/opus). Sending mp4 bytes as audio/ogg made
    Gemini reject/empty-reply live."""
    b = audio_bytes or b""
    if b[:4] == b"OggS": return "audio/ogg"
    if b[:4] == b"RIFF": return "audio/wav"
    if b[:4] == b"fLaC": return "audio/flac"
    if b[:3] == b"ID3" or b[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if b[4:8] == b"ftyp": return "audio/mp4"
    if b[:6] == b"#!AMR\n": return "audio/amr"
    mime = (audio_mime or "").split(";")[0].strip().lower()
    if mime in ("audio/opus", "audio/x-opus", "audio/oga"): return "audio/ogg"
    if mime in ("audio/x-m4a", "audio/m4a"): return "audio/mp4"
    if mime.startswith("audio/"): return mime
    return "audio/ogg"

def _whisper_attempt(label, url, key, model, audio_bytes, mime, timeout=8):
    """One OpenAI-compatible speech-to-text attempt (Groq/OpenAI)."""
    import time as _t
    ext = {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a",
           "audio/wav": "wav", "audio/flac": "flac",
           "audio/amr": "amr"}.get(mime, "ogg")
    t0 = _t.time()
    try:
        r = requests.post(url.rstrip("/") + "/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (f"voice.{ext}", audio_bytes, mime)},
            data={"model": model, "response_format": "json",
                  "prompt": ("Bangla, Banglish or English voice note "
                             "about TawZoon reselling: product, SKU "
                             "code, dam, order, delivery, account, "
                             "register, download, dashboard, balance, "
                             "withdraw, office Mohammadpur, moderator, "
                             "reference, hoodie, shirt, size, colour. "
                             "Numbers and codes exactly as spoken.")},
            timeout=timeout)
    except requests.RequestException as e:
        print(f"Voice {label}/{model} error {type(e).__name__} "
              f"in {_t.time()-t0:.1f}s", flush=True); return ""
    if r.status_code != 200:
        print(f"Voice {label}/{model} refused ({r.status_code}) "
              f"in {_t.time()-t0:.1f}s: {r.text[:160]}", flush=True)
        return ""
    try: text = _clean_transcript(r.json().get("text"))
    except ValueError: text = ""
    print(f"Voice {label}/{model} {'ok' if text else 'empty'} "
          f"in {_t.time()-t0:.1f}s", flush=True)
    return text

# Live Railway logs 15 Dec: gemini-2.5-flash(-lite) and
# gemini-2.0-flash return 404 "no longer available"; API
# suggests gemini-3.5-flash-lite / gemini-3.8-flash. Those
# first, then the -latest aliases. 400 INVALID_ARGUMENT on
# some attempts: likely thinkingConfig / system_instruction
# / mime — transcription sends neither thinking nor system,
# and mime is sniffed clean (no "; codecs=opus" suffix).
_TRANSCRIBE_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash",
                      "gemini-flash-lite-latest", "gemini-flash-latest")


_HALLUCINATIONS = ("thanks for watching", "thank you for watching",
    "please subscribe", "subscribe to", "like and share",
    "music playing", "[music]", "আপনারা দেখছেন")
def _transcript_quality(text):
    """Score a transcript; <=0 = reject as garbled/hallucinated.
    First-success racing picked wrong transcripts live, so
    candidates are compared, not just raced."""
    t = (text or "").strip()
    if len(t) < 2:
        return 0
    low = t.lower()
    letters = sum(c.isalpha() for c in t)
    if letters < 2:
        return 0  # truly empty/gibberish only
    if any(h in low for h in _HALLUCINATIONS) and letters < 40:
        return 0  # hallucination-only, not a real sentence
    words = low.split()
    # Live 15 Dec: both forwarded voices failed after brain fix.
    # A short/repetitive Bangla/Banglish transcript is still a
    # plausible voice ("office kothay office kothay") — score it
    # low, NEVER reject it into the fail SMS. Only empty/symbol
    # gibberish above returns 0.
    penalty = 0.0
    if letters < len(t) * 0.5:
        penalty += 1.0  # many digits/symbols: low, not rejected
    if len(words) >= 4 and len(set(words)) == 1:
        penalty += 1.5  # repeated word: low, not rejected
    if re.search(r"(.)\1{6,}", t):
        penalty += 1.0
    score = min(len(t), 120) / 10.0 + min(len(words), 20) * 0.3
    if BANGLA_LETTER.search(t):
        score += 2.0
    if any(w in low for w in ("ami","apni","product","প্রোডাক্ট",
            "kaj","কাজ","dam","দাম","office","অফিস","order","অর্ডার",
            "ache","আছে","kothay","কোথায়","kivabe","কিভাবে",
            "tawzoon","sku","reselling","রিসেলিং","delivery",
            "ডেলিভারি","balance","ব্যালেন্স","withdraw","উত্তোলন",
            "register","রেজিস্টার","download","ডাউনলোড")):
        score += 1.5
    return max(0.1, score - penalty)

def _pick_transcript(candidates):
    """candidates: [(label, text, elapsed)] -> best by quality
    + consensus (token overlap with other candidates) +
    provider priority (Whisper > Gemini). Longest meaningful
    wins over a short wrong first arrival."""
    scored = []
    toks = [set(re.findall(r"[\w\u0980-\u09ff]+", t.lower()))
            for _l, t, _e in candidates]
    for i, (label, text, elapsed) in enumerate(candidates):
        q = _transcript_quality(text)
        if q <= 0:
            continue
        consensus = 0.0
        for j, other in enumerate(toks):
            if i != j and toks[i] and other:
                consensus += len(toks[i] & other) / max(1, len(toks[i]))
        prio = 2.0 if "Whisper" in label else 0.0
        scored.append((q + consensus * 3.0 + prio - elapsed * 0.05,
                       label, text))
    if not scored:
        # Fallback: best plausible candidate beats fail SMS.
        plausible = [(sum(c.isalpha() for c in t), label, t)
                     for label, t, _e in candidates
                     if sum(c.isalpha() for c in t) >= 2
                     and not any(h in t.lower()
                                 for h in _HALLUCINATIONS)]
        if plausible:
            plausible.sort(reverse=True)
            print(f"Voice fallback low-quality transcript from "
                  f"{plausible[0][1]}: {plausible[0][2][:80]!r}",
                  flush=True)
            return plausible[0][2], plausible[0][1]
        return "", ""
    scored.sort(reverse=True)
    return scored[0][2], scored[0][1]

def transcribe_audio(audio_bytes=None, audio_mime=None):
    """Voice -> transcript, FAST: every provider/model/key races
    in parallel, first success wins, 8s per attempt, ~12s total
    deadline (was up to 15 sequential x 20-25s = minutes late)."""
    if not audio_bytes:
        return ""
    import time as _t
    from concurrent.futures import ThreadPoolExecutor, as_completed
    mime = _sniff_audio_mime(audio_bytes, audio_mime)
    attempts = []  # (label, callable)
    for name in ("GROQ_API_KEY", "GROQ_API_KEY_2"):
        if _env(name):
            attempts.append((f"GroqWhisper/{name}", lambda k=_env(name):
                _whisper_attempt("GroqWhisper",
                    _env("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
                    k, _env("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo"),
                    audio_bytes, mime)))
    if _env("OPENAI_API_KEY"):
        attempts.append(("OpenAIWhisper", lambda:
            _whisper_attempt("OpenAIWhisper",
                _env("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                _env("OPENAI_API_KEY"),
                _env("OPENAI_WHISPER_MODEL", "whisper-1"),
                audio_bytes, mime)))
    keys = [(n, k) for n, kind, k, _u, _m in provider_slots()
            if kind == "gemini"]
    _tm = _env("GEMINI_TRANSCRIBE_MODEL")
    if _tm in ("gemini-2.0-flash", "gemini-2.5-flash",
               "gemini-2.5-flash-lite"):
        _tm = ""
    models = list(dict.fromkeys(
        ([_tm] if _tm else []) + list(_TRANSCRIBE_MODELS)))
    # Diverse first wave: each model on a rotating key, so one
    # dead model / quota'd key cannot block the rest.
    # Each model on up to 2 rotating keys: one quota'd/dead key
    # must not kill that model (live: all 4 single-key attempts
    # empty/rejected -> fail SMS on a previously-heard voice).
    for i, mdl in enumerate(models):
        if not keys: break
        for j in range(min(2, len(keys))):
            name, key = keys[(i + j) % len(keys)]
            attempts.append((f"{name}/{mdl}", lambda k=key, m=mdl, n=name:
                _clean_transcript(_ask_gemini(k, m, TRANSCRIBE_PROMPT,
                    audio_bytes=audio_bytes, audio_mime=mime,
                    system_prompt="", temperature=0, timeout=8,
                    max_tokens=1000, no_thinking=False))))
    if not attempts:
        print("Voice: no transcription provider key configured", flush=True)
        return ""
    deadline = float(_env("VOICE_TRANSCRIBE_DEADLINE", "12") or 12)
    grace = float(_env("VOICE_TRANSCRIBE_GRACE", "1.5") or 1.5)
    t0 = _t.time()
    print(f"Voice race: {len(attempts)} attempts parallel, mime={mime}, "
          f"deadline={deadline:.0f}s grace={grace:.1f}s", flush=True)
    ex = ThreadPoolExecutor(max_workers=min(8, len(attempts)))
    futs = {ex.submit(fn): label for label, fn in attempts}
    candidates = []  # (label, text, elapsed)
    pending = set(futs)
    grace_end = None
    while pending:
        remaining = deadline - (_t.time() - t0)
        if remaining <= 0:
            break
        wait = remaining
        if grace_end is not None:
            wait = min(wait, max(0.0, grace_end - _t.time()))
            if wait == 0:
                break
        try:
            done = next(as_completed(list(pending), timeout=wait))
        except Exception:
            break
        pending.discard(done)
        try: text = done.result()
        except Exception as e:
            print(f"Voice {futs[done]} crashed: {e}", flush=True)
            continue
        if text:
            q = _transcript_quality(text)
            print(f"Voice {futs[done]} candidate q={q:.1f} "
                  f"len={len(text)}: {text[:80]!r}", flush=True)
            candidates.append((futs[done], text, _t.time() - t0))
            if q > 0 and grace_end is None and pending:
                # Brief consensus window: a fast wrong/short
                # transcript must not beat a slightly slower
                # correct one; still far inside the deadline.
                grace_end = _t.time() + grace
        else:
            print(f"Voice {futs[done]} empty transcript", flush=True)
    ex.shutdown(wait=False, cancel_futures=True)
    text, winner = _pick_transcript(candidates)
    if text:
        print(f"Voice transcribed by {winner} in "
              f"{_t.time()-t0:.1f}s ({len(candidates)} candidate(s)): "
              f"{text[:120]}", flush=True)
        return text
    print(f"Voice transcription failed on every provider "
          f"in {_t.time()-t0:.1f}s", flush=True)
    return ""

def _diverse_slots(slots, limit=6):
    """First slots of EACH provider family first: 3+ Gemini
    keys must not crowd Groq/OpenRouter/custom out of the
    race (live 18:35 every reply fell back)."""
    families = {}
    for slot in slots:
        fam = slot[0].split("#")[0]
        families.setdefault(fam, []).append(slot)
    picked, round_no = [], 0
    while len(picked) < min(limit, len(slots)):
        progressed = False
        for fam_slots in families.values():
            if round_no < len(fam_slots) and len(picked) < limit:
                picked.append(fam_slots[round_no])
                progressed = True
        if not progressed:
            break
        round_no += 1
    return picked


_GEMINI_FAILOVER_MODELS = ("gemini-3.5-flash-lite",
                           "gemini-flash-lite-latest",
                           "gemini-flash-latest")


def _expanded_slots(slots):
    """Every Gemini key x failover models + other providers.
    429 on gemini-3.8-flash must immediately fail over to a
    different model AND/OR key, plus Groq/OpenAI/OpenRouter/
    custom when their env keys exist. Order: other providers
    and alternate Gemini models interleaved early, never the
    same (key, model) twice."""
    gemini = [s for s in slots if s[1] == "gemini"]
    others = [s for s in slots if s[1] != "gemini"]
    models = []
    for _n, _k, _key, _u, model in gemini:
        if model not in models:
            models.append(model)
    for model in _GEMINI_FAILOVER_MODELS:
        if model not in models:
            models.append(model)
    combos, seen = [], set()
    # Diagonal first: (key1,model1),(key2,model2),(key3,model3)
    # so one wave spans models+keys; then the full grid.
    for i, model in enumerate(models):
        if gemini:
            name, kind, key, url, _m = gemini[i % len(gemini)]
            ident = (kind, _key_fp(key), model)
            if ident not in seen:
                seen.add(ident)
                combos.append((name, kind, key, url, model))
    for model in models:
        for name, kind, key, url, _m in gemini:
            ident = (kind, _key_fp(key), model)
            if ident not in seen:
                seen.add(ident)
                combos.append((name, kind, key, url, model))
    # Interleave: 2 gemini combos, 1 other provider, repeat —
    # Groq/OpenAI are in wave 1, not crowded out by Gemini.
    out, gi, oi = [], 0, 0
    while gi < len(combos) or oi < len(others):
        for _ in range(2):
            if gi < len(combos):
                out.append(combos[gi]); gi += 1
        if oi < len(others):
            out.append(others[oi]); oi += 1
    return out


def get_ai_reply(message, image_url=None, customer_name="", image_bytes=None, image_mime=None, context=""):
    """Diverse provider slots race in parallel. A reply is
    repaired (fixed hello/English/URL/pitch-sentence/length)
    before validation; exact reject reason + provider status
    are logged (never keys). If the first wave yields nothing
    usable, ONE retry: remaining slots, else a correction
    retry telling a responding provider why its reply was
    rejected. Fallback only if every provider truly fails."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import time as _t
    msg = message
    if context:
        msg = ("Conversation so far, oldest first (customer/business). "
               "Use it to resolve eta/oita/tarpor and what is already "
               "known; do not repeat a previous business reply:\n"
               + context + "\n\nLatest customer message (answer THIS, "
               "every part of it): " + str(message))
    all_slots = provider_slots()
    if not all_slots:
        print("AI reply: no provider slot configured", flush=True)
        return None, None
    candidates = _expanded_slots(all_slots)
    fresh = [s for s in candidates if not _in_cooldown(s)]
    if not fresh and candidates:
        # Everything cooled down: one attempt on the slot whose
        # cooldown ends first, never a 3x retry of it.
        fresh = [min(candidates, key=lambda s: _SLOT_COOLDOWN.get(
            (s[0], s[1], _key_fp(s[2]), s[4]), 0))]
        print("AI reply: all slots in 429 cooldown, trying "
              "earliest-expiry slot once", flush=True)
    first_wave = fresh[:4]  # quota-friendly wave
    rest = fresh[4:]
    all_invalid = []  # every responding-but-rejected candidate

    def ask(slot, prompt):
        name, kind, key, base_url, model = slot
        t0 = _t.time()
        try:
            r = _ask_gemini(key, model, prompt, image_url,
                            image_bytes, image_mime) \
                if kind == "gemini" else \
                _ask_openai_compatible(key, base_url, model, name,
                                       prompt, image_url)
        except Exception as e:  # provider crash must not kill reply
            print(f"AI {name}/{model} crashed: {type(e).__name__}",
                  flush=True)
            return slot, None, _t.time() - t0
        if not r and _last_status(kind, key, model) == 429:
            _mark_cooldown(slot)
        return slot, r, _t.time() - t0

    def run_wave(slots, prompt, label):
        """-> (reply, provider, best_invalid) ; best_invalid =
        (slot, raw_reply, reason) for the correction retry."""
        if not slots:
            return None, None, None
        found, invalid = {}, []
        ex = ThreadPoolExecutor(max_workers=min(6, len(slots)))
        futs = {ex.submit(ask, slot, prompt): i
                for i, slot in enumerate(slots)}
        pending = set(futs)
        grace_end = None
        while pending:
            wait = 14
            if grace_end is not None:
                wait = max(0.0, grace_end - _t.time())
                if wait == 0:
                    break
            try:
                done = next(as_completed(list(pending), timeout=wait))
            except Exception:
                break
            pending.discard(done)
            idx = futs[done]
            try:
                slot, reply, elapsed = done.result()
            except Exception:
                continue
            name, _k, _key, _u, model = slot
            if not reply:
                print(f"AI {label} {name}/{model} empty "
                      f"in {elapsed:.1f}s", flush=True)
                continue
            repaired = repair_reply(reply, str(message), context)
            reason = _validate_reason(repaired, str(message), context)
            if not reason:
                print(f"AI {label} {name}/{model} accepted "
                      f"in {elapsed:.1f}s"
                      + (" (repaired)" if repaired != reply.strip()
                         else ""), flush=True)
                if idx == 0:
                    ex.shutdown(wait=False, cancel_futures=True)
                    return repaired, name, None
                found[idx] = (repaired, name)
                if grace_end is None:
                    grace_end = _t.time() + 1.2  # prefer slot 0
            else:
                print(f"AI {label} {name}/{model} rejected "
                      f"({reason}) in {elapsed:.1f}s: "
                      f"{reply[:100]!r}", flush=True)
                invalid.append((slot, reply, reason))
                all_invalid.append((slot, reply, reason))
        ex.shutdown(wait=False, cancel_futures=True)
        for idx in sorted(found):
            return found[idx][0], found[idx][1], None
        best = max(invalid, key=lambda x: len(x[1])) if invalid else None
        return None, None, best

    reply, provider, invalid = run_wave(first_wave, msg, "wave1")
    if reply:
        return reply, provider
    # One retry only: untried slots first (quota/down provider),
    # otherwise correction retry on a provider that responded.
    if rest:
        reply, provider, invalid2 = run_wave(
            [s for s in rest if not _in_cooldown(s)][:6],
            msg, "retry-slots")
        if reply:
            return reply, provider
        invalid = invalid or invalid2
    if all_invalid:
        # Correction retry on up to 3 DISTINCT responding
        # providers in parallel — it must produce the actual
        # answer now, never a stall line.
        _seen, _slots = set(), []
        for _slot, _raw, _reason in sorted(
                all_invalid, key=lambda x: -len(x[1])):
            _ident = (_slot[0], _key_fp(_slot[2]))
            if _ident in _seen or _in_cooldown(_slot):
                continue
            _seen.add(_ident); _slots.append(_slot)
            if len(_slots) >= 3:
                break
        _slot0, raw, reason = max(all_invalid, key=lambda x: len(x[1]))
        correction = (
            msg + "\n\nYour previous reply was rejected (" + reason
            + "): " + raw[:300] + "\nRewrite it now and give the "
            "ACTUAL answer — never stall with চেক করে জানাচ্ছি / "
            "দেখে বলছি / অপেক্ষা করুন. Answer the latest customer "
            "message directly in VERY SHORT Bangla: 1 short "
            "sentence, at most 2, under 220 characters, Bangla script "
            "only (TawZoon name excepted), no link, no phone "
            "number, no reselling pitch unless they asked to "
            "join/start work, never start with হ্যালো স্যার/ম্যাম, "
            "identity is TawZoon-এর এজেন্ট never a human/team, "
            "sorry first if they corrected/scolded you, "
            "office+work BOTH parts (Mohammadpur, Dhaka, "
            "Bangladesh + reselling/reference work) if asked, "
            "delivery charge = ঢাকার ভিতরে ৭০ টাকা, ঢাকার বাইরে "
            "১২০ টাকা stated directly, app download problem = "
            "troubleshoot (internet/storage, try again/another "
            "browser, screenshot where stuck) with NO register/"
            "guide/work pitch, madam/sir correction = clean "
            "acknowledgement using ONLY that one title, hoodie/"
            "product price with no picture = complete sentence "
            "asking which exact one (picture/name/code), "
            "complete sentences only (never start with এবং, "
            "never end mid-thought or on জেনে/নম্বরটি/এখানে/"
            "ভিজিট/চেক/সেখান — finish with the verb), "
            "madam/sir correction = clean acknowledgement only "
            "(never আপনাকে আর কখনো বলা হবে না), never blame "
            "the customer, correction = never "
            "assume a picture unless one was mentioned, say "
            "each fact once (no repeated reference point), "
            "only ONE of স্যার/ম্যাম "
            "never both, assa bujsi = offer a next-step choice, "
            "bujlam na = the CUSTOMER did not understand so "
            "explain the previous point simply.")
        if _slots:
            reply, provider, _ = run_wave(_slots, correction,
                                          "retry-fix")
            if reply:
                return reply, provider
        # Providers answered but every rewrite still failed a
        # hard check: send the best safe complete sentences
        # rather than a weak stall.
        for _slot, _raw, _reason in sorted(
                all_invalid, key=lambda x: -len(x[1])):
            salvaged = _salvage_reply(_raw, str(message), context)
            if salvaged:
                print(f"AI reply salvaged after correction "
                      f"({_reason}) from {_slot[0]}", flush=True)
                return salvaged, _slot[0]
    print("AI reply: every provider failed — "
          "short honest fallback", flush=True)
    return None, None

# Write TawZoon in English only, never তাওয়জুন. Short reply, no long pitch repeat.

# Never use customer name in reply. Only Hello Sir/Maam prefix is added by system.

