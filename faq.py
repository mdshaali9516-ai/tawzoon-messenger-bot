# ============================================================
#  INTENT + BUILT-IN REPLIES — TawZoon Messenger bot
#
#  The bot first UNDERSTANDS what the customer wants
#  (detect_intent), then replies for that intent. Known
#  intents are answered here directly — fast, always in
#  Bangla, links always correct. Unknown/complex messages
#  go to the AI layer (ai.py); if every AI fails, this file
#  still gives a sensible reply, so a reply NEVER fails.
#
#  Sha Ali's rules (14 Dec 2026, NEW_BOT_SPEC.md):
#    - 3 links in serial, NO hashtags:
#        register -> app download -> guide video
#    - Messenger channel: WhatsApp number ONLY when the
#      customer asks for it, a genuine emergency, or human
#      handoff. Never first/easily, never for a picture or
#      exact product (Sha Ali 20 Dec 21:40).
#    - Moderator not needed now -> offer reselling/reference.
#    - Team work coming very soon, not now.
#    - Never invent prices/delivery time/office. Delivery
#      charge is known: inside Dhaka 70, outside 120 taka.
#    - Never say a number of resellers.
#    - Never give a recruitment form link.
#    - Sound human, never mention AI/bot.
# ============================================================

import re

REGISTER_LINK = "https://tawzoon.ai.studio/register"
DOWNLOAD_LINK = "https://tawzoon.ai.studio/download"
GUIDE_LINK = "https://youtube.com/shorts/In_FoAMyM7Q?feature=share"
WHATSAPP = "01337176925"  # Messenger: emergency/asked/handoff only
TAWZOON_SITE = "https://tawzoon.ai.studio/"
LOGIN_LINK = "https://tawzoon.ai.studio/login"
DASHBOARD_LINK = "https://tawzoon.ai.studio/dashboard"
ORDERS_LINK = "https://tawzoon.ai.studio/orders"
CART_LINK = "https://tawzoon.ai.studio/cart"
PAGE_LINK = "https://www.facebook.com/profile.php?id=61561144460273"

# The 3 links, nicely in serial — exactly as Sha Ali gave them,
# minus the hashtags (he said those went by mistake).
LINKS_BLOCK = (
    "প্রথমে অ্যাপটা ডাউনলোড করুন: "
    f"{DOWNLOAD_LINK}\n\n"
    "তারপর এখানে অ্যাকাউন্ট তৈরি করুন: "
    f"{REGISTER_LINK}\n\n"
    "না বুঝলে এই ছোট ভিডিওটা দেখুন: "
    f"{GUIDE_LINK}"
)

# Human handoff on Messenger (Sha Ali 16 Dec): NO wait/30-min
# line here — that wording stays on WhatsApp only. Short:
# admin will talk + WhatsApp number for direct human talk.
HANDOFF_REPLY = (
    "ঠিক আছে, অ্যাডমিন আপনার সাথে কথা বলবে। "
    "জরুরি দরকার হলে হোয়াটসঅ্যাপে যোগাযোগ করুন: "
    f"{WHATSAPP}"
)
PRODUCT_FALLBACK_REPLY = (
    "একটু অপেক্ষা করুন। এই ওয়েবসাইটে ঢুকে উপরে সার্চ আইকনে "
    "প্রোডাক্টের ছবি দিয়ে সার্চ করে সব ডিটেইলস দেখতে পারবেন: "
    + TAWZOON_SITE
)

# ------------------------------------------------------------
#  INTENT DETECTION
#  Customers write Bangla, Banglish, or English — keywords
#  cover all three. Order matters: specific intents first
#  (moderator/salary/download...) before general ones
#  (kaj/greeting), so "moderator kaj korte chai" is a
#  moderator question, not a general kaj question.
# ------------------------------------------------------------
_INTENT_KEYWORDS = [
    # Number asked directly (20 Dec): only then give it.
    ("contact_number", [
        "whatsapp number", "whatsapp er number", "whatsapp namber",
        "হোয়াটসঅ্যাপ নাম্বার", "হোয়াটসঅ্যাপ নম্বর", "whatsapp e kotha",
        "হোয়াটসঅ্যাপে কথা", "contact number", "phone number",
        "mobile number", "number den", "number din", "number dao",
        "number ta den", "number ta din", "number ta dao",
        "namber den", "namber din", "নাম্বার দেন", "নাম্বার দিন",
        "নাম্বার দাও", "নাম্বারটা দেন", "নাম্বারটা দিন", "নম্বর দেন",
        "নম্বর দিন", "নম্বর দাও", "যোগাযোগের নাম্বার",
        "যোগাযোগের নম্বর", "call korar number", "কল করার নাম্বার",
        "number ache", "নাম্বার আছে", "whatsapp ache",
        "হোয়াটসঅ্যাপ আছে", "number lagbe", "নাম্বার লাগবে",
    ]),
    ("human_handoff", [
        "ai এর সাথে", "ai-এর সাথে", "ai er sathe", "ai diye na",
        "ai diye kotha na", "bot er sathe na", "robot er sathe na",
        "মানুষের সাথে কথা", "মানুষের সাথে", "মানুষ এর সাথে",
        "manusher sathe kotha", "manush er sathe kotha",
        "manush er sathe", "manusher sathe", "manush diye kotha",
        "karo sathe kotha", "human",
        "মালিকের সাথে", "maliker sathe", "malik er sathe",
        "admin er sathe", "agent er sathe", "প্রতিনিধি",
        "representative", "customer care", "কাস্টমার কেয়ার",
        "সাপোর্ট টিম", "support team",
        "সরাসরি কথা", "shorasori kotha", "আসল মানুষ", "real person",
    ]),
    ("withdraw", [
        "withdraw", "উইথড্র", "টাকা তুলবো", "taka tulbo", "টাকা উত্তোলন",
        "taka uthano", "বিকাশে টাকা", "bkash e taka", "নগদে টাকা",
        "পেমেন্ট কিভাবে পাবো", "payment kivabe",
    ]),
    ("login_help", ["login kivabe", "login korte", "লগইন কিভাবে", "লগইন করতে", "login link", "লগইন লিংক", "sign in", "সাইন ইন", "login page", "লগইন পেজ"]),
    ("dashboard_help", ["dashboard", "ড্যাশবোর্ড"]),
    # How-to-order must land here (deterministic steps), not in
    # orders_tracking or the general "kivabe" work reply.
    ("order_help", [
        "order kivabe", "অর্ডার কিভাবে", "kivabe order",
        "কিভাবে অর্ডার", "order process", "অর্ডার প্রসেস",
        "order deyar niyom", "অর্ডার দেওয়ার নিয়ম",
        "order korar niyom", "অর্ডার করার নিয়ম",
    ]),
    ("orders_tracking", ["order status", "order tracking", "tracking", "track order", "অর্ডার স্ট্যাটাস", "অর্ডার ট্র্যাকিং", "ট্র্যাকিং", "order koi", "অর্ডার কোথায়", "orders", "অর্ডারস", "pending order", "delivered order", "cancelled order", "returned order", "order list", "অর্ডার লিস্ট"]),
    ("cart_checkout", ["cart", "কার্ট", "checkout", "চেকআউট", "add to cart", "sale price change", "profit hisab", "প্রফিট হিসাব"]),
    ("income_history", ["income history", "ইনকাম হিস্ট্রি", "income ledger", "আয়ের হিসাব", "transaction history", "লেনদেনের হিসাব"]),
    ("balance_income", ["balance", "ব্যালেন্স", "commission koto", "কমিশন কত", "add balance", "ব্যালেন্স যোগ", "wallet", "ওয়ালেট"]),
    # Audit 19 Dec: these intents were ignored/misread.
    ("approval_help", ["approve koren", "approve korun", "approval", "অনুমোদন", "approve hobe", "active kore den", "অ্যাকাউন্ট অ্যাপ্রুভ", "account approve", "pending ache", "পেন্ডিং আছে"]),
    ("vendor_help", ["vendor", "ভেন্ডর", "supplier", "সাপ্লায়ার", "product supply", "প্রোডাক্ট সাপ্লাই", "পাইকারি দিবো", "wholesale dibo"]),
    ("commission_help", ["commission koto percent", "কমিশন কত পারসেন্ট", "commission percent", "কমিশন কত %", "profit koto percent", "লাভ কত পারসেন্ট"]),
    # Video-link ask = ONLY the guide video (20 Dec): no
    # download/register extra, whatever the context.
    ("guide_video", ["video link dao", "video link den", "video link din",
        "video link", "ভিডিও লিংক দাও", "ভিডিও লিংক দেন", "ভিডিও লিংক",
        "guide link", "guideline link", "গাইড লিংক", "গাইডলাইন লিংক",
        "tutorial link", "guide video dao", "guide video den",
        "guide video", "গাইড ভিডিও", "video dao", "ভিডিও দাও",
        "video ta den", "ভিডিওটা দেন", "video den", "ভিডিও দেন",
        "video din", "ভিডিও দিন", "video pathao", "ভিডিও পাঠাও",
        "শুধু ভিডিও", "shudhu video", "only video"]),
    ("link_help", ["link koi", "লিংক কই", "link kothay", "লিংক কোথায়", "link ta den", "লিংকটা দেন", "link pathan", "লিংক পাঠান"]),
    ("courses_help", ["course", "কোর্স", "training video", "ট্রেনিং ভিডিও", "guideline video panel"]),
    ("campaign_video", ["campaign", "ক্যাম্পেইন", "video generator", "ভিডিও জেনারেটর", "poster", "পোস্টার", "1080p video", "video edit app", "ভিডিও এডিট অ্যাপ"]),
    ("notifications_help", ["notification", "নোটিফিকেশন", "notice", "নোটিশ"]),
    ("profile_account", ["profile", "প্রোফাইল", "password", "পাসওয়ার্ড", "login history", "লগইন হিস্ট্রি", "logout other", "অন্য ডিভাইস লগআউট"]),
    ("create_website", ["create website", "ওয়েবসাইট তৈরি", "nijer shop", "নিজের শপ", "shop link", "শপ লিংক", "website banabo", "ওয়েবসাইট বানাব"]),
    # Bare "referral" must land here (dashboard/referral section),
    # not in the general "reference" onboarding reply below.
    ("referral_help", ["referral", "রেফারেল", "referral code", "রেফারেল কোড", "referral page", "রেফারেল পেজ", "referral link", "রেফারেল লিংক", "referral income", "রেফারেল ইনকাম"]),
    ("favorites_help", ["favourite", "favorite", "favourites", "favorites", "ফেভারিট", "wishlist", "উইশলিস্ট", "পছন্দের প্রোডাক্ট", "pochonder product"]),
    ("categories_help", ["category", "categories", "ক্যাটাগরি", "ক্যাটাগরী"]),
    ("all_products", ["all product", "all products", "সব প্রোডাক্ট", "সকল পণ্য", "shob product", "sob product"]),
    ("products_work", ["ki ki product ache kaj", "product ache kaj korte", "কি কি প্রোডাক্ট আছে কাজ", "কী কী পণ্য আছে কাজ", "product dekhe kaj", "প্রোডাক্ট দেখে কাজ"]),
    ("products_list", ["ki ki product", "কি কি প্রোডাক্ট", "কী কী পণ্য", "ki product ache", "কি প্রোডাক্ট আছে", "product list", "প্রোডাক্ট লিস্ট", "product dekhao", "প্রোডাক্ট দেখাও", "product dekhte chai", "প্রোডাক্ট দেখতে চাই"]),
    ("home_shop", ["home page", "হোম পেজ", "home link", "হোম লিংক", "website link", "ওয়েবসাইট লিংক", "copy post", "image download product", "sku copy"]),
    ("product_page", ["size select", "সাইজ সিলেক্ট", "product page", "প্রোডাক্ট পেজ", "stock ache", "স্টক আছে", "return policy product", "রিটার্ন পলিসি"]),
    ("support_help", ["help support", "হেল্প সাপোর্ট", "support page", "সাপোর্ট পেজ", "faq", "জিজ্ঞাসা", "help lagbe", "হেল্প লাগবে", "support lagbe"]),
    ("product_buy", [
        "এটা নিবো", "eta nibo", "এটা নিতে চাই", "eta nite chai",
        "কিনতে চাই", "kinte chai", "kinbo", "কিনবো", "অর্ডার করতে চাই", "order korte chai",
        "এই প্রোডাক্টটা চাই", "product ta nibo",
    ]),
    ("marketing", ["marketing kivabe","মার্কেটিং কিভাবে","post korbo kothay","share korbo kivabe","group e post","কোন গ্রুপে","sell kivabe korbo","বিক্রি করবো কিভাবে","customer pabo kivabe","order pabo kivabe"]),
    ("app_help", [
        "অ্যাপে বুঝতেছি না", "app e bujhtesi na", "app e bujhi na", "guide video", "গাইড ভিডিও", "প্রোফাইল আইকন", "profile icon",
        "ভিডিও কোথায়", "video kothay", "অ্যাপের ভিতরে", "app er vitore",
    ]),
    # Genuine emergency only (20 Dec): activation/login/money
    # questions are normal help, NOT a reason to push number.
    ("emergency", [
        "জরুরি", "খুব জরুরি", "urgent", "emergency", "অভিযোগ",
        "complaint", "প্রতারণা", "fraud", "ekhoni lagbe",
        "এখনই লাগবে",
            ]),
    ("moderator", [
        "moderator", "modarator", "মডারেটর", "মডারেটার", "mod lagbe",
        "মড লাগবে",
    ]),
    ("salary", [
        "salary", "স্যালারি", "বেতন", "beton", "fixed salary",
        "মাসিক বেতন", "চাকরি", "chakri",
    ]),
    ("download_help", [
        "download korte parsi na", "download hocche na", "ডাউনলোড হচ্ছে না",
        "ডাউনলোড করতে পারছি না", "app download", "অ্যাপ ডাউনলোড",
        "download link", "ডাউনলোড লিংক", "app pabo", "অ্যাপ পাবো",
        "install", "ইনস্টল",
    ]),
    ("registration_help", [
        "registration", "রেজিস্ট্রেশন", "register", "অ্যাকাউন্ট খুলবো",
        "account khulbo", "account khulte", "অ্যাকাউন্ট খুলতে",
        "sign up", "signup", "কিভাবে খুলবো", "kivabe khulbo",
        "বুঝতেছি না", "bujhtesi na", "bujhina", "বুঝি না", "বুঝতে পারছি না",
    ]),
    ("reference", [
        "reference", "রেফারেন্স", "refer", "রেফার", "রেফারেন্স ইনকাম",
        "রেফারেন্স ইনকাম",
    ]),
    ("team", [
        "team", "টিম", "team hisabe", "টিম হিসেবে",
    ]),
    ("money", [
        "টাকা লাগবে", "taka lagbe", "টাকা দিতে হবে", "taka dite hobe",
        "অগ্রিম", "advance", "fee",
        "টাকা লাগে", "কোনো টাকা",
    ]),
    ("customer_return", [
        "ferot dile", "ferot dibe", "ferot dey", "ফেরত দিলে", "ফেরত দিবে",
        "product ferot", "প্রোডাক্ট ফেরত", "return korle", "return dile",
        "রিটার্ন করলে", "na nile ki hobe", "na nile ki", "না নিলে কি",
        "না নিলে কী", "customer na nile", "কাস্টমার না নিলে",
        "refuse korle", "delivery charge ke dibe", "ডেলিভারি চার্জ কে দিবে",
    ]),
    ("delivery_charge", [
        "delivery charge", "ডেলিভারি চার্জ", "delivery cost",
        "ডেলিভারি খরচ", "charge koto", "চার্জ কত",
        "dhakar vitore charge", "dhakar baire charge",
    ]),
    ("product_price", [
        "দাম কত", "dam koto", "দাম", "price", "প্রাইস", "মূল্য", "কত টাকা",
        "showroom", "শোরুম",
        "কিনতে চাই", "kinte chai",
    ]),
    ("kaj_reseller", [
        "ki vabe","kivabe","কিভাবে","ji","জী","job dorkar","জবের খুব দরকার","job korte chai", "job chai", "kaj korte chai","guideline","guide den","hello kaj","kaj resume","kivabe kaj korbo","কিভাবে কাজ করবো","kothay kaj","কোথায় কাজ","kivabe shuru","কিভাবে শুরু","kaj korte cai","kaj korte. cai","korte cai","kaj cai","i want to work","want to work","i want work","work korte","kaj korbo","কাজ করবো", "কাজ করতে চাই", "kaj chai", "কাজ চাই",
        "reseller", "রিসেলার", "reselling", "রিসেলিং", "riselin",
        "আয় করতে", "income", "ইনকাম", "interested", "আগ্রহী",
        "কাজটা কি", "kajta ki", "কি কাজ", "ki kaj", "link dan",
        "লিংক দেন", "link din", "লিংক দিন", "link", "লিংক",
        "শুরু করতে চাই", "shuru korte chai",
    ]),
    ("who_are_you", ["tumi ki ai","আপনি কি ai","তুমি কি ai","robot naki","মানুষ নাকি","bot naki"]),
    ("thanks", ["thank you","thanks","ধন্যবাদ","dhonnobad","শুকরিয়া","shukriya"]),
    ("smalltalk", [
        "কেমন আছেন", "kemon achen", "kemon asen", "kamon asen", "kamon achen", "কেমন আছো", "kemon acho",
        "how are you","how r you","ki koren","কি করেন","ki korcho", "কি খবর", "ki khobor", "ভালো আছেন", "bhalo achen",
        "আপনার নাম কি", "apnar nam ki", "কে আপনি", "ke apni", "শুভ সকাল", "শুভ রাত্রি", "good morning",
        "good night", "আল্লাহ হাফেজ", "allah hafez", "bye", "বিদায়",
    ]),
    ("greeting", [
        "assalamu", "আসসালামু", "salam", "সালাম", "hello", "হ্যালো",
        "hi", "হাই", "hey",
    ]),
]


def detect_intent(text, has_image=False):
    """Return the intent name for a customer message.

    has_image=True means the customer sent a screenshot/photo.
    A screenshot with no (or unclear) text is its own intent.
    """
    lowered = (text or "").strip().lower()
    if ("product" in lowered or "প্রোডাক্ট" in lowered or "পণ্য" in lowered) and \
            any(w in lowered for w in ("kaj", "কাজ", "work", "resell", "রিসেল")) and \
            any(w in lowered for w in ("ki ki", "কি কি", "কী কী", "ache", "আছে", "dekhe", "দেখে")):
        return "products_work"

    # Office ask / scolding / outside topic must never be
    # hijacked by "ki kaj"/"kivabe" into a reselling pitch
    # (live office-voice fail, 15 Dec). Explicit join/start
    # still falls through to the work intents below.
    _join = any(w in lowered for w in (
        "kaj korte chai", "কাজ করতে চাই", "join korte", "যোগ দিতে",
        "shuru korte", "শুরু করতে", "account khul", "অ্যাকাউন্ট খুল",
        "office e giye kaj", "অফিসে গিয়ে কাজ"))
    if lowered and not _join:
        if any(w in lowered for w in ("office", "অফিস", "ofis")) and \
                any(w in lowered for w in (
                    "kothay", "কোথায়", "কই", "koi", "address",
                    "ঠিকানা", "location", "ki kaj", "কি কাজ",
                    "কী কাজ", "kaj koren", "কাজ করেন", "ki koren",
                    "কি করেন", "ekhane ki", "এখানে কি", "ache",
                    "আছে", "apnara ki", "আপনারা কি", "ekhane",
                    "এখানে", "ki hoy", "কি হয়", "কী হয়",
                    "kaj ki", "কাজ কি", "apnara", "আপনারা")):
            return "office_help"
        if any(w in lowered for w in (
                "vul reply", "bhul reply", "ভুল রিপ্লাই",
                "faltu service", "baje service", "ফালতু সার্ভিস",
                "বাজে সার্ভিস", "tumi vul", "তুমি ভুল")):
            return "complaint_scold"
        if any(w in lowered for w in (
                "weather", "abhawa", "আবহাওয়া", "brishti", "বৃষ্টি",
                "khela", "খেলা", "cricket", "ক্রিকেট", "football",
                "ফুটবল", "score", "স্কোর")):
            return "outside_topic"

    if lowered:
        for intent, keywords in _INTENT_KEYWORDS:
            for word in keywords:
                # Latin keywords match whole words/phrases only:
                # "ok" must not fire inside "okhane", "hi" inside
                # "this", "job" inside another word. Bangla keeps
                # substring matching (suffixes attach to the stem).
                if word.isascii():
                    hit = re.search(r"(?<![a-z])" + re.escape(word) +
                                    r"(?![a-z])", lowered)
                else:
                    hit = word in lowered
                if hit:
                    return intent

    if has_image:
        return "screenshot"
    if not lowered:
        return "screenshot" if has_image else "unknown"
    return "unknown"


# ------------------------------------------------------------
#  REPLIES — human, warm, short. Links only where they help.
# ------------------------------------------------------------
_REPLIES = {
    "who_are_you": "আমি TawZoon-এর এজেন্ট, আপনাকে সাহায্য করার জন্যই আছি। বলুন, কি জানতে চাচ্ছেন?",
    "thanks": "আপনাকেও অনেক ধন্যবাদ। 😊 আর কিছু জানতে চাইলে বলবেন, আমি আছি।",
    "smalltalk": (
        "আমি ভালো আছি, আলহামদুলিল্লাহ। 😊 আপনি কেমন আছেন? "
        "আজ আপনাকে কিভাবে সাহায্য করতে পারি বলুন।"
    ),
    # hi/hello alone: short varied human reply, NEVER a
    # welcome/reselling pitch (Sha Ali 15 Dec 18:22) — work
    # pitch only on explicit work interest.
    "greeting": "জি, বলুন।",
    # Audit 19 Dec fixes: answer the actual intent, short,
    # full link only where asked, no time promise.
    "approval_help": (
        "আপনার অ্যাকাউন্টের মোবাইল নাম্বারটা এখানে লিখে পাঠান, "
        "অ্যাডমিন চেক করে অনুমোদনের বিষয়টা দেখবে।"
    ),
    "vendor_help": (
        "ভেন্ডর বা সাপ্লায়ার হিসেবে যোগ দেওয়ার বিষয়টা অ্যাডমিন "
        "দেখবে। আপনার নাম, মোবাইল নাম্বার আর কি প্রোডাক্ট দিতে "
        "চান, এখানে লিখে পাঠান।"
    ),
    "commission_help": (
        "কমিশন প্রোডাক্ট অনুযায়ী আলাদা হয়, নির্দিষ্ট একটা "
        "পারসেন্ট সবার জন্য এক না। অ্যাপে প্রতিটা প্রোডাক্টের "
        "পাশেই আপনার লাভের হিসাবটা দেখতে পারবেন: " + TAWZOON_SITE
    ),
    "guide_video": "এই ছোট ভিডিওটা দেখুন: " + GUIDE_LINK,
    "link_help": (
        "অ্যাপ ডাউনলোডের লিংক: " + DOWNLOAD_LINK +
        "\n\nঅ্যাকাউন্ট তৈরির লিংক: " + REGISTER_LINK
    ),
    "kaj_reseller": (
        "অবশ্যই, বলছি। 😊 TawZoon একটা রিসেলিং অ্যাপ — এখানে আপনি "
        "রিসেলিং করে আয় করতে পারবেন, আবার আপনার রেফারেন্সে কেউ "
        "যোগ দিলে রেফারেন্স ইনকাম-ও করতে পারবেন।\n\n"
        + LINKS_BLOCK
        + "\n\nকোনো জায়গায় আটকে গেলে আমাকে বলবেন, বুঝিয়ে দেব।"
    ),
    "moderator": (
        "আপাতত মডারেটর লাগতেছে না, তবে লাগলে অবশ্যই আপনাকে জানাবো। "
        "এর মধ্যে চাইলে রিসেলিং বা রেফারেন্স ইনকাম শুরু করতে পারেন — "
        "TawZoon অ্যাপে রিসেলিং করে আয় করা যায়, আর আপনার রেফারেন্সে "
        "কেউ যোগ দিলে সেখান থেকেও ইনকাম হয়।\n\n"
        + LINKS_BLOCK
    ),
    "salary": (
        "একটা বিষয় পরিষ্কার করে বলি — এটা ফিক্সড স্যালারির চাকরি না। "
        "TawZoon একটা রিসেলিং অ্যাপ। এখানে রিসেলিং করে আয় করতে "
        "পারবেন, আর আপনার রেফারেন্সে কেউ যোগ দিলে রেফারেন্স "
        "ইনকামও হবে। যত কাজ করবেন, আয় তত বাড়বে।\n\n"
        + LINKS_BLOCK
    ),
    "registration_help": (
        "সমস্যা নাই, সহজ করে বলছি। 😊 প্রথমে এই লিংক থেকে অ্যাকাউন্ট "
        "তৈরি করুন: "
        f"📝 {REGISTER_LINK}\n\n"
        "তারপর অ্যাপটা ডাউনলোড করে নিন: "
        f"📥 {DOWNLOAD_LINK}\n\n"
        "আর পুরো প্রসেসটা এই ছোট্ট গাইড ভিডিওতে দেখানো আছে, দেখে নিলে "
        "একদম পরিষ্কার হয়ে যাবে: "
        f"🎬 {GUIDE_LINK}\n\n"
        "কোন ধাপে আটকে গেলে স্ক্রিনশট পাঠাবেন, আমি দেখে বুঝিয়ে দেব।"
    ),
    "download_help": (
        "আচ্ছা, আগে ফোনের ইন্টারনেট আর স্টোরেজে জায়গা আছে কিনা "
        "একটু দেখে নিন, তারপর নিচের লিংক থেকে আবার ডাউনলোড করে "
        "দেখুন। তবু না হলে অন্য ব্রাউজার দিয়ে চেষ্টা করুন, আর কোন "
        "জায়গায় আটকাচ্ছে সেটার স্ক্রিনশট পাঠালে ঠিকটা বলে দিচ্ছি।\n"
        "অ্যাপ ডাউনলোড: " + DOWNLOAD_LINK
    ),
    "delivery_charge": (
        "ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে "
        "১২০ টাকা। অর্ডারের সময় ঠিকানাটা দিলেই মোট হিসাবটা "
        "পরিষ্কার দেখতে পারবেন।"
    ),
    "reference": (
        "হ্যাঁ, রেফারেন্স ইনকাম-এর সুযোগ আছে। 😊 আপনার রেফারেন্সে "
        "কেউ TawZoon-এ যোগ দিয়ে কাজ করলে সেখান থেকে আপনি ইনকাম "
        "পাবেন। রেফারেল পেজে আপনার কোড, শেয়ার লিংক আর রেফারেল "
        "ইনকাম দেখতে পারবেন।\n\n"
        + LINKS_BLOCK
    ),
    "team": (
        "হ্যাঁ, আমাদের টিম হিসেবেও কাজ করতে পারবেন। 😊 এখন রিসেলার "
        "হিসেবে নিয়োগ চলতেছে — রিসেলিং, রেফারেন্স ইনকাম আর টিম "
        "হিসেবে কাজ, সবই এখন চলমান। শুরু করতে অ্যাকাউন্ট খুলুন:\n\n"
        + LINKS_BLOCK
    ),
    "money": (
        "না, এক টাকাও লাগবে না, অগ্রিমও নেওয়া হয় না। 😊 শুধু একটা "
        "নিয়ম আছে — অর্ডার করার পর কাস্টমার যদি প্রোডাক্টটা না নেয়, "
        "তাহলে ওই প্রোডাক্টের ডেলিভারি চার্জটা আপনাকে বহন করতে হবে, "
        "কোম্পানি বহন করবে না। এছাড়া ক্যারিয়ার হিসেবে কাজ করে ভালো "
        "ইনকাম করতে পারবেন।\n\n"
        + LINKS_BLOCK
    ),
    "customer_return": (
        "কাস্টমার প্রোডাক্টটা না নিলে বা ফেরত দিলে ওই অর্ডারের "
        "ডেলিভারি চার্জটা আপনাকে বহন করতে হবে, কোম্পানি বহন করবে না। "
        "অর্ডারটা ডেলিভারি হয়ে গেছে কিনা আর অর্ডার নাম্বারটা জানালে, "
        "ওই অর্ডারের বিষয়টা চেক করে জানাচ্ছি।"
    ),
    "product_price": PRODUCT_FALLBACK_REPLY,
    "screenshot": PRODUCT_FALLBACK_REPLY,
    "login_help": (
        "এই লিংকে ক্লিক করে লগইন করুন: " + LOGIN_LINK +
        "\nলগইনের পর ড্যাশবোর্ড থেকে অর্ডার, ব্যালেন্স আর বাকি "
        "সেকশনগুলোতে যেতে পারবেন।"
    ),
    "dashboard_help": (
        "এই লিংকে ক্লিক করলেই ড্যাশবোর্ড খুলবে: " + DASHBOARD_LINK +
        "\nওখানে ব্যালেন্স, মোট কমিশন, মোট উত্তোলন আর পেন্ডিং "
        "উত্তোলন দেখতে পারবেন; অর্ডার, কার্ট, কোর্স, ক্যাম্পেইন, "
        "রেফারেল আর টাকা উত্তোলনেও ওখান থেকে যাওয়া যায়।"
    ),
    "order_help": (
        "অর্ডার করতে এইভাবে করুন:\n"
        "1. ড্যাশবোর্ডে ঢুকুন: " + DASHBOARD_LINK + "\n"
        "2. ড্যাশবোর্ডের গাইডলাইন ভিডিওগুলো দেখুন।\n"
        "3. পছন্দের প্রোডাক্টে ক্লিক করুন।\n"
        "4. সাইজ সিলেক্ট করে কার্টে নিন, তারপর অর্ডার করুন।\n"
        "5. কাস্টমারের তথ্য দিন — নাম, মোবাইল নাম্বার, জেলা, "
        "থানা/উপজেলা, গ্রাম/এলাকা, বাসা/হোল্ডিং, প্রোডাক্টের নাম, পরিমাণ।\n"
        "6. সব ঠিক থাকলে অর্ডার কনফার্ম করুন।"
    ),
    "orders_tracking": (
        "এই লিংকে ক্লিক করলেই অর্ডারস খুলবে: " + ORDERS_LINK +
        "\nওখানে পেন্ডিং, প্রসেসিং, শিপড, ডেলিভারড, ক্যানসেলড "
        "আর রিটার্নড অর্ডার আলাদা করে দেখতে পারবেন। স্ট্যাটাস, "
        "তারিখ বা সার্চ দিয়ে ট্র্যাকিংও করা যাবে।"
    ),
    "cart_checkout": (
        "এই লিংকে ক্লিক করলেই কার্ট খুলবে: " + CART_LINK +
        "\nকার্টে সেল প্রাইস বদলাতে, পরিমাণ বাড়াতে-কমাতে আর "
        "প্রফিটের হিসাব দেখতে পারবেন। চেকআউটে কাস্টমারের নাম, "
        "মোবাইল, ঠিকানা, জেলা, থানা আর ডেলিভারির ধরন দিতে হয়।"
    ),
    "income_history": (
        "এই লিংকে ড্যাশবোর্ডে ঢুকে ইনকাম হিস্ট্রি অংশে যান: "
        + DASHBOARD_LINK +
        "\nওখানে কবে কত টাকা যোগ বা কাটা হয়েছে, তার তারিখসহ "
        "হিসাব দেখতে পারবেন।"
    ),
    "balance_income": (
        "এই লিংকে ড্যাশবোর্ডে ঢুকলেই ব্যালেন্স দেখতে পারবেন: "
        + DASHBOARD_LINK +
        "\nব্যালেন্স যোগ করতে অ্যাড ব্যালেন্স থেকে বিকাশ, নগদ বা "
        "নেক্সাস পে বেছে ট্রানজেকশন আইডি দিতে হয়।"
    ),
    "courses_help": (
        "কোর্সেস অংশে অ্যাকাউন্ট খোলা, অ্যাপ ইনস্টল, অর্ডার করা "
        "আর প্রোডাক্ট শেয়ার — এই গাইড ভিডিওগুলো আছে। কোনটা "
        "দেখা শেষ হয়েছে, অগ্রগতিও ওখানে দেখতে পারবেন। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "campaign_video": (
        "ক্যাম্পেইনস অংশে ভিডিও জেনারেটর দিয়ে প্রোডাক্টের ভিডিও "
        "বানিয়ে প্রিভিউ দেখতে পারবেন, আর পোস্টার জেনারেটরে "
        "টেমপ্লেট বেছে ক্যাম্পেইন পোস্টারও বানাতে পারবেন। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "notifications_help": (
        "নোটিফিকেশন পেজে সব নোটিশ একসাথে দেখতে পারবেন, চাইলে "
        "সব পড়া হয়েছে বলে চিহ্নিতও করতে পারবেন। পুরোনো নোটিশ "
        "কিছুদিন পর নিজে থেকেই মুছে যায়। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "profile_account": (
        "প্রোফাইল থেকে নিজের তথ্য বদলাতে আর পাসওয়ার্ড পরিবর্তন "
        "করতে পারবেন। লগইন হিস্ট্রিতে কোন ডিভাইসে লগইন আছে "
        "দেখা যায়, চাইলে অন্য ডিভাইসগুলো থেকে লগআউটও করা যায়। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "create_website": (
        "ক্রিয়েট ওয়েবসাইট অংশ থেকে নিজের শপের নাম, যোগাযোগের "
        "তথ্য আর থিমের রং বদলাতে পারবেন। ওখান থেকে শপের লিংক "
        "কপি করে শেয়ার করা আর শপটা দেখে নেওয়াও যায়। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "referral_help": (
        "এই লিংকে ড্যাশবোর্ডে ঢুকে রেফারেল অংশে যান: "
        + DASHBOARD_LINK +
        "\nওখানে আপনার রেফারেল কোড, শেয়ার লিংক আর রেফারেল "
        "ইনকাম দেখতে পারবেন।"
    ),
    "favorites_help": (
        "এই হোম লিংকে ঢুকে উপরে পছন্দ/ফেভারিট অংশে যান: "
        + TAWZOON_SITE +
        "\nআগে পছন্দ করে রাখা প্রোডাক্টগুলো ওখানে একসাথে "
        "দেখতে পারবেন।"
    ),
    "categories_help": (
        "সব ক্যাটাগরি এই হোম লিংকেই পাবেন: " + TAWZOON_SITE +
        "\nক্যাটাগরিতে ক্লিক করলেই ওই ধরনের প্রোডাক্টগুলো "
        "দেখতে পারবেন, উপরে সার্চও করতে পারবেন।"
    ),
    "all_products": (
        "সব প্রোডাক্ট এই হোম লিংকেই দেখতে পারবেন: " + TAWZOON_SITE +
        "\nওখানে সকল পণ্য, ক্যাটাগরি আর সার্চ — সব একসাথে আছে।"
    ),
    "products_list": (
        "আমাদের সব প্রোডাক্ট এই হোম লিংকে দেখতে পারবেন: "
        + TAWZOON_SITE +
        "\nক্যাটাগরি ধরে দেখতে পারবেন, আবার উপরে নাম, কোড বা "
        "ছবি দিয়ে সার্চও করতে পারবেন।"
    ),
    "products_work": (
        "সব প্রোডাক্ট আগে এই হোম লিংকে দেখে নিন: " + TAWZOON_SITE +
        "\n\nআর কাজ শুরু করতে:\n" + LINKS_BLOCK
    ),
    "home_shop": (
        "এই হোম লিংকে ঢুকলেই সার্চ আর ক্যাটাগরি দিয়ে প্রোডাক্ট "
        "খুঁজতে পারবেন: " + TAWZOON_SITE +
        "\nপ্রোডাক্ট কার্ডে দাম আর প্রফিট দেখা যায়; কোড কপি, "
        "পছন্দে রাখা, পোস্ট কপি আর ছবি ডাউনলোডও করা যায়।"
    ),
    "product_page": (
        "প্রোডাক্ট পেজে আগে সাইজ বেছে নিতে হয়, তারপর কার্টে "
        "যোগ বা অর্ডার করা যায়। ওখানে দাম, প্রফিট, স্টক, "
        "ডেলিভারি চার্জ আর রিটার্নের তথ্যও দেখানো থাকে।"
    ),
    "support_help": (
        "হেল্প বা সাপোর্ট অংশে সাধারণ জিজ্ঞাসার উত্তর পাবেন। "
        "ওখানে সমাধান না পেলে এখানে লিখে জানান, আমরা দেখে "
        "বুঝিয়ে দেব। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "human_handoff": HANDOFF_REPLY,
    "contact_number": (
        "হ্যাঁ, এই নাম্বারে হোয়াটসঅ্যাপে যোগাযোগ করতে পারবেন: "
        + WHATSAPP
    ),
    "withdraw": (
        "ড্যাশবোর্ড থেকে টাকা উত্তোলনে যান। সেখানে উত্তোলনযোগ্য "
        "ব্যালেন্স দেখে বিকাশ বা নগদ বেছে ক্যাশ আউট বা সেন্ড মানি "
        "করতে পারবেন, আর আগের উত্তোলনের হিস্ট্রিও দেখতে পারবেন। ড্যাশবোর্ড: " + DASHBOARD_LINK
    ),
    "product_buy": PRODUCT_FALLBACK_REPLY,
    "marketing": (
        "অ্যাপের ভিতরে ড্যাশবোর্ড → মার্কেটিং অংশে যান, আর কোর্সেসের "
        "প্রোডাক্ট শেয়ার ভিডিওটা দেখুন। প্রোডাক্টের ছবি/লিংক নিজের "
        "ফেসবুক প্রোফাইল আর পরিচিতদের কাছে শেয়ার করুন — কেউ অর্ডার "
        "করলে কমিশন আপনার। কোনো জায়গায় আটকালে স্ক্রিনশট পাঠাবেন।"
    ),
    "app_help": (
        "সমস্যা নাই, সহজ করে বলছি। 😊 অ্যাপের উপরে ডান পাশে আপনার "
        "প্রোফাইল ছবিতে ক্লিক করে অ্যাকাউন্টে লগইন করুন, তারপর "
        "ড্যাশবোর্ডে যান। ড্যাশবোর্ডে ‘কোর্সেস’-এ ক্লিক করলেই "
        "রিসেলিংয়ের সব ভিডিও গাইডলাইন পাবেন — অ্যাকাউন্ট খোলা, "
        "অ্যাপ ইনস্টল, অর্ডার করা আর প্রোডাক্ট শেয়ার, সব দেখানো আছে। "
        "ভিডিওগুলো দেখলেই ইনশাআল্লাহ ইনকাম শুরু হয়ে যাবে। কোনো "
        "সমস্যা থাকলে অবশ্যই জানাবেন, আমরা হেল্প করার চেষ্টা করবো।"
    ),
    "emergency": (
        "বুঝতে পারছি, বিষয়টা জরুরি। সরাসরি হোয়াটসঅ্যাপে "
        "যোগাযোগ করুন: " + WHATSAPP
    ),
    "office_help": (
        "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ। এখানে মূলত "
        "রিসেলিংয়ের কাজ হয় — প্রোডাক্ট শেয়ার করে অর্ডার নেওয়া, "
        "আর রেফারেন্সে কেউ যোগ দিলে রেফারেন্স ইনকামও হয়।"
    ),
    "complaint_scold": (
        "দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম — ওটা বাদ দিন। "
        "আপনি যেটা জানতে চাইছিলেন, সেটা বললেই ঠিক করে "
        "জানিয়ে দিচ্ছি।"
    ),
    "outside_topic": (
        "ওই খবরটা এই মুহূর্তে আমার কাছে ঠিকভাবে নাই, ভুলভাল "
        "বলতে চাই না।"
    ),
    "unknown": "কথাটা আরেকটু পরিষ্কার করে বলবেন? কোন বিষয়ে জানতে চাচ্ছেন সেটা বললেই ঠিকভাবে বুঝিয়ে দিচ্ছি।",
}


def faq_reply(text, has_image=False):
    """Reply for a message from intent rules. Never returns None."""
    intent = detect_intent(text, has_image=has_image)
    return _REPLIES[intent]


def intent_reply(intent):
    """Reply text for a known intent name."""
    return _REPLIES.get(intent, _REPLIES["unknown"])
# Reseller panel: dashboard, orders, cart, balance, withdraw, referral, courses, campaigns video, notifications, support.
