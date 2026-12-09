# ============================================================
#  BUILT-IN FAQ — the last answer before handing off to Sha Ali.
#
#  No AI is needed for these. The bot tries the AI first
#  (see ai.py); if both AI providers fail or hit their limit,
#  it answers from this small list instead. Every answer is
#  in Bangla, and none of them invents a price.
#
#  To change an answer, edit the text on the right.
#  To add a question, add a new line: "word": "answer",
#  (the word is matched inside the customer's message).
# ============================================================

# The shop facts, in one place so they stay the same everywhere.
WEBSITE = "https://tawzoon.ai.studio/"
HELP_PHONE = "01722-439516"

# Hand off to the human owner — used when no FAQ answer fits,
# and whenever the customer needs help we cannot give.
HANDOFF_REPLY = (
    "দুঃখিত, এই বিষয়ে আমি আপনাকে সাহায্য করতে পারছি না। "
    "আমি আপনার চ্যাটটি আমাদের মালিক শা আলীর কাছে পাঠিয়ে দিচ্ছি, "
    "দয়া করে একটু অপেক্ষা করুন। সরাসরি যোগাযোগ করতে কল করুন: 01722-439516।"
)

# Keyword -> Bangla answer. Matching is simple: if the word
# appears anywhere in the customer's message, this answer wins.
# Order matters — the first match in this list is used.
FAQ = [
    # --- Reseller (check this FIRST: "reseller" questions must
    # --- never get a price or delivery answer by mistake) ---
    (
        ["রিসেলার", "reseller", "রিসেল", "বিক্রেতা", "আয় করতে", "ইনকাম"],
        "আমাদের রিসেলার প্রোগ্রামে যোগ দেওয়া সম্পূর্ণ ফ্রি, কোনো টাকা লাগবে না। "
        "আমরা ১০ জন রিসেলার নিচ্ছি — আকর্ষণীয় কমিশন আর প্রফেশনাল সাপোর্ট পাবেন। "
        "যোগ দিতে তাওজুন অ্যাপে একটি অ্যাকাউন্ট খুলুন: https://tawzoon.ai.studio/ "
        "রিসেলার বিষয়ে যেকোনো প্রশ্ন থাকলে সরাসরি যোগাযোগ করুন: 01722-439516।",
    ),
    # --- Cash on delivery (COD) ---
    (
        ["cod", "cash on delivery", "cash", "ক্যাশ অন ডেলিভারি", "ক্যাশ", "নগদ", "পেমেন্ট", "payment", "টাকা দেব"],
        "হ্যাঁ, ক্যাশ অন ডেলিভারি (COD) আছে। পণ্য হাতে পেয়ে তারপর টাকা দেবেন। "
        "পণ্য দেখতে আমাদের ওয়েবসাইটে যান: https://tawzoon.ai.studio/",
    ),
    # --- Price ---
    # NOTE: bare "কত" is NOT a keyword here on purpose — "ডেলিভারি
    # চার্জ কত?" must reach the delivery answer below, not this one.
    (
        ["দাম", "price", "প্রাইস", "কত টাকা", "মূল্য"],
        "আমাদের ১০,০০০+ পণ্য আছে, তাই দাম পণ্য অনুযায়ী আলাদা। "
        "আপনি যে পণ্যটি চান তার দাম এখানে দেখুন: https://tawzoon.ai.studio/ "
        "কোনো নির্দিষ্ট পণ্য সম্পর্কে জানতে চাইলে তার নাম লিখে পাঠান।",
    ),
    # --- Delivery ---
    (
        ["ডেলিভারি", "delivery", "ডেলিভারি চার্জ", "কুরিয়ার", "পাঠাতে", "কবে পাব"],
        "আমরা সারা বাংলাদেশে ডেলিভারি দিই। ডেলিভারি চার্জ আর সময় আপনার ঠিকানার ওপর নির্ভর করে। "
        "আপনার ঠিকানাটি জানালে আমরা সঠিক চার্জটি নিশ্চিত করতে পারব। "
        "পণ্য দেখতে: https://tawzoon.ai.studio/",
    ),
    # --- Order / help / problem ---
    (
        ["অর্ডার", "order", "সাহায্য", "help", "সমস্যা", "অভিযোগ", "ক্যানসেল", "রিটার্ন"],
        HANDOFF_REPLY,
    ),
    # --- Greeting ---
    (
        ["salam", "সালাম", "আসসালামু", "hello", "হ্যালো", "hi", "হাই"],
        "ওয়ালাইকুম আসসালাম! তাওজুনে স্বাগতম। 😊 "
        "আমাদের ১০,০০০+ পণ্য আছে, ক্যাশ অন ডেলিভারি সুবিধাসহ। "
        "কোনো পণ্য সম্পর্কে জানতে চাইলে বলুন, অথবা ওয়েবসাইট দেখুন: https://tawzoon.ai.studio/",
    ),
]


def faq_reply(message):
    """Find a Bangla FAQ answer for the message, or None.

    The message is lowercased first, so "COD", "Cod" and "cod"
    all match. The first keyword that matches wins.
    """
    text = message.lower()
    for keywords, answer in FAQ:
        for word in keywords:
            if word.lower() in text:
                return answer
    return None
