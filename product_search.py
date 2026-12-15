# ============================================================
#  TawZoon live product search (WhatsApp bot)
#
#  Verified from the public TawZoon site on 15 Dec 2026:
#    GET  /api/public/products/{SKU-or-plain-digits}
#    GET  /api/public/products?search={name}&page=1&limit=200
#    POST /api/public/visual-search
#         {"imageBase64": "data:image/...;base64,...",
#          "mimeType": "image/..."}
#         -> {"success": true, "detectedItem": {...},
#             "matchedProducts": [{"product": {...},
#             "matchScore": 99, "isExactMatch": true}]}
#
#  No login/secret is needed for these public endpoints.
#  A product is claimed only on an exact SKU/name match, or
#  a visual match the site itself marks exact / >=85 score.
#  Exact link format (verified live):
#    https://tawzoon.ai.studio/?product=SKU-19772
# ============================================================
import base64
import os
import re
import time
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import quote, unquote

import requests

TAWZOON_SITE = os.getenv("TAWZOON_BASE_URL", "https://tawzoon.ai.studio/").rstrip("/") + "/"
PRODUCT_API = TAWZOON_SITE + "api/public/products"
VISUAL_SEARCH_API = TAWZOON_SITE + "api/public/visual-search"

FALLBACK_REPLY = (
    "একটু অপেক্ষা করুন। এই ওয়েবসাইটে ঢুকে উপরে সার্চ আইকনে "
    "প্রোডাক্টের ছবি দিয়ে সার্চ করে সব ডিটেইলস দেখতে পারবেন:\n"
    + TAWZOON_SITE
)
EXACT_NOT_FOUND_REPLY = (
    "এই ছবির exact প্রোডাক্টটা TawZoon-এ পাই নাই। "
    "সব প্রোডাক্ট এখানে দেখতে পারবেন:\n" + TAWZOON_SITE
)
INVALID_SKU_REPLY = (
    "এই কোডে কোনো প্রোডাক্ট পাওয়া যায়নি। কোডটা আবার দেখে "
    "সঠিক কোডটা পাঠাবেন?\n" + TAWZOON_SITE
)

_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_SYNONYMS = {
    "হুডি": "hoodie", "হুডী": "hoodie",
    "শার্ট": "shirt", "সার্ট": "shirt",
    "প্যান্ট": "pant", "ট্রাউজার": "trouser",
    "জ্যাকেট": "jacket", "জেকেট": "jacket",
    "পাঞ্জাবি": "panjabi", "পাঞ্জাবী": "panjabi",
    "শাড়ি": "saree", "শারি": "saree",
    "থ্রি": "three", "পিস": "piece", "পিছ": "piece",
    "প্রিমিয়াম": "premium", "সলিড": "solid",
    "কনট্রাস্ট": "contrast", "কালো": "black", "সাদা": "white",
    "লাল": "red", "নীল": "blue", "সবুজ": "green",
}
_FILLER = {
    "dam", "koto", "price", "product", "products", "kinbo", "kinte",
    "chai", "nibo", "nite", "eta", "etar", "tar", "ta", "ti", "please",
    "plz", "den", "din", "link", "ache", "ase", "ki", "kina", "code",
    "sku", "er", "the", "a", "an", "show", "see", "want", "buy",
    "দাম", "কত", "প্রোডাক্ট", "পণ্য", "কিনব", "কিনতে", "চাই", "নিব",
    "নিতে", "এটা", "এটার", "টা", "টি", "দেন", "দিন", "লিংক", "আছে",
    "কি", "কিনা", "মূল্য", "প্রাইস", "কোড", "এর", "দেখতে", "দেখান",
}
_CACHE = {}
_CACHE_TTL = 120


def normalize(value):
    """Normalise Bangla/English/Banglish text for matching."""
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.translate(_BANGLA_DIGITS).lower()
    text = re.sub(r"sku\s*[-:#]?\s*", "sku ", text)
    text = re.sub(r"[^\w\u0980-\u09ff]+", " ", text, flags=re.UNICODE)
    words = [_SYNONYMS.get(w, w) for w in text.split()]
    return " ".join(words).strip()


def extract_sku(text):
    """Return a product code from a link, SKU text or plain digits."""
    raw = unquote(str(text or "")).translate(_BANGLA_DIGITS)
    # Exact product link, e.g. ?product=SKU-19772 / ?productId=19772
    m = re.search(r"(?i)[?&](?:product|productid|code|id)=((?:sku|tnx)?-?[a-z0-9][a-z0-9\-]{2,})", raw)
    if m:
        return m.group(1).upper()
    m = re.search(r"(?i)\b(?:sku|tnx)\s*[-:#]?\s*([a-z0-9][a-z0-9\-]{2,})\b", raw)
    if m:
        return m.group(1).upper()
    # "19772 code er product", "code 19772", "কোড ১৯৭৭২"
    m = re.search(r"(?i)(?:code|কোড)\s*[:#-]?\s*(\d{4,7})\b", raw)
    if m:
        return m.group(1)
    m = re.search(r"\b(\d{4,7})\s*(?:code|কোড)\b", raw, flags=re.I)
    if m:
        return m.group(1)
    cleaned = re.sub(
        r"(?i)\b(dam|koto|price|product|eta|tar|ta|ache|link|den|din|"
        r"দাম|কত|প্রোডাক্ট|এটার|টা|আছে|লিংক|দেন|দিন)\b", " ", raw)
    m = re.fullmatch(r"\s*(\d{4,7})\s*", cleaned)
    return m.group(1) if m else ""


def clean_product_query(text):
    sku = extract_sku(text)
    if sku:
        return sku
    words = [w for w in normalize(text).split() if w not in _FILLER]
    return " ".join(words).strip()


def is_likely_product_query(text, has_image=False):
    if has_image:
        return True
    if extract_sku(text):
        return True
    low = normalize(text)
    cues = ("dam", "price", "kinbo", "kinte", "nite chai", "nibo",
            "product", "দাম", "কিনব", "কিনতে", "নিতে চাই", "প্রোডাক্ট", "পণ্য")
    if any(c in low for c in cues):
        return bool(clean_product_query(text))
    words = low.split()
    blocked = {"kaj", "কাজ", "hello", "হ্যালো", "salam", "সালাম",
               "dashboard", "ড্যাশবোর্ড", "order", "অর্ডার", "balance",
               "ব্যালেন্স", "withdraw", "moderator", "মডারেটর",
               "login", "লগইন", "register", "রেজিস্ট্রেশন"}
    return 2 <= len(words) <= 8 and not (set(words) & blocked)


def _product_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("products", "items", "data", "results", "matchedProducts"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = _product_list(value)
                if nested:
                    return nested
        if payload.get("productCode") or payload.get("nameEn") or payload.get("nameBn"):
            return [payload]
    return []


def _field(product, *names):
    for name in names:
        value = product.get(name)
        if value not in (None, ""):
            return value
    return None


def _sizes(product):
    sizes = product.get("sizes") or product.get("size") or []
    if isinstance(sizes, str):
        sizes = [s.strip() for s in re.split(r"[,/]", sizes) if s.strip()]
    out = []
    for size in sizes if isinstance(sizes, list) else []:
        if isinstance(size, dict):
            size = _field(size, "name", "label", "size", "value")
        if size not in (None, ""):
            out.append(str(size).strip())
    if not out:
        # Many live records keep sizes only in the description.
        desc = str(_field(product, "shortDescBn", "shortDescEn",
                          "fullDescBn", "fullDescEn") or "")
        m = re.search(r"(?i)size\s*[:\-]+\s*([A-Za-z0-9,\.\s/]{1,40})", desc)
        if m:
            raw = m.group(1).split("\n")[0]
            out = [s.strip(" .") for s in re.split(r"[,./]", raw)
                   if s.strip(" .") and len(s.strip(" .")) <= 6][:8]
    return out


def _colors(product):
    colors = product.get("colors") or product.get("colours") or []
    out = []
    for color in colors if isinstance(colors, list) else []:
        if isinstance(color, dict):
            color = _field(color, "name", "label", "color", "value")
        if color not in (None, ""):
            out.append(str(color).strip())
    return out


def exact_product_url(sku):
    code = str(sku or "").strip().upper()
    if not code:
        return ""
    if not re.match(r"^(SKU|TNX)-", code):
        code = "SKU-" + code
    return TAWZOON_SITE + "?product=" + quote(code)


def normalise_product(product):
    if not isinstance(product, dict):
        return None
    if isinstance(product.get("product"), dict):  # visual-search wrapper
        wrapper = product
        product = dict(product["product"])
        product["_matchScore"] = wrapper.get("matchScore")
        product["_isExactMatch"] = wrapper.get("isExactMatch")
    if product.get("isActive") is False or product.get("isArchived") is True:
        return None
    name = _field(product, "nameEn", "nameBn", "name", "title", "product_name")
    name_bn = _field(product, "nameBn", "name", "title")
    sku = _field(product, "productCode", "sku", "code", "product_code")
    if not name and not sku:
        return None
    sku_text = str(sku or "").strip().upper()
    supplied_url = str(_field(product, "url", "link", "product_url") or "").strip()
    return {
        "name": str(name or "").strip(),
        "name_bn": str(name_bn or "").strip(),
        "sku": sku_text,
        "id": str(product.get("id") or "").strip(),
        "price": _field(product, "sellingPrice", "sale_price", "price"),
        "stock": _field(product, "stockQuantity", "stock", "quantity"),
        "stock_status": str(product.get("stockStatus") or "").strip(),
        "sizes": _sizes(product),
        "colors": _colors(product),
        "category": str(_field(product, "parentSub", "subcategoryBn",
                               "subcategoryEn", "categorySlug") or "").strip(),
        "images": [i.get("url") for i in (product.get("images") or [])
                   if isinstance(i, dict) and i.get("url")],
        "match_score": product.get("_matchScore"),
        "is_exact_match": product.get("_isExactMatch"),
        # Verified exact-link pattern; only from the live product code.
        "url": exact_product_url(sku_text) if sku_text else supplied_url,
    }


def _is_normalised(product):
    return isinstance(product, dict) and "url" in product and "sku" in product \
        and "stock_status" in product


def _get_json(url, timeout=15):
    """Return (status_code, json_or_None). Short cache for repeats."""
    now = time.time()
    cached = _CACHE.get(url)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1], cached[2]
    try:
        response = requests.get(
            url, timeout=timeout,
            headers={"Accept": "application/json",
                     "User-Agent": "TawZoon-WhatsApp-Bot/1.0"})
        try:
            payload = response.json()
        except ValueError:
            payload = None
        result = (response.status_code, payload)
    except requests.RequestException:
        result = (0, None)
    if result[0] in (200, 404):
        _CACHE[url] = (now, result[0], result[1])
    return result


def fetch_product_detail(code):
    """(status, product): found / not_found / unavailable."""
    code = str(code or "").strip()
    if not code:
        return "unavailable", None
    # Env override keeps the old configurable behaviour if ever set.
    override = (os.getenv("TAWZOON_PRODUCT_SEARCH_URL") or "").strip()
    if override:
        url = (override.replace("{query}", quote(code))
               .replace("{sku}", quote(code)))
        status, payload = _get_json(url)
        products = [normalise_product(p) for p in _product_list(payload)]
        products = [p for p in products if p]
        if status == 200 and products:
            return "found", products[0]
        return ("not_found" if status == 404 else "unavailable"), None
    status, payload = _get_json(PRODUCT_API + "/" + quote(code))
    if status == 200 and isinstance(payload, dict):
        product = normalise_product(payload)
        if product:
            return "found", product
        return "not_found", None
    if status == 404:
        return "not_found", None
    return "unavailable", None


def fetch_catalog(query=""):
    """Live name search. Returns normalised products ([] on failure)."""
    override = (os.getenv("TAWZOON_PRODUCT_CATALOG_URL") or "").strip()
    if override:
        status, payload = _get_json(override)
    else:
        url = PRODUCT_API + "?search=" + quote(query or "") + "&page=1&limit=200"
        status, payload = _get_json(url)
    if status != 200:
        return []
    products = [normalise_product(p) for p in _product_list(payload)]
    return [p for p in products if p]


def _match_in_catalog(query, products):
    cleaned = clean_product_query(query)
    if not cleaned or not products:
        return None
    sku = extract_sku(query)
    if sku:
        wanted_code = normalize(sku).replace(" ", "")
        for product in products:
            code = normalize(product["sku"]).replace(" ", "")
            if code == wanted_code or code == "sku" + wanted_code:
                return product
        return None
    wanted = normalize(cleaned)
    for product in products:  # exact name (English or Bangla field)
        if wanted in (normalize(product["name"]), normalize(product.get("name_bn"))):
            return product
    wanted_words = set(wanted.split())
    subset = [p for p in products
              if wanted_words and (
                  wanted_words <= set(normalize(p["name"]).split())
                  or wanted_words <= set(normalize(p.get("name_bn")).split()))]
    if len(subset) == 1:
        return subset[0]
    scored = sorted(
        ((max(SequenceMatcher(None, wanted, normalize(p["name"])).ratio(),
              SequenceMatcher(None, wanted, normalize(p.get("name_bn"))).ratio()), p)
         for p in products),
        key=lambda item: item[0], reverse=True)
    if scored and scored[0][0] >= 0.92:
        if len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05:
            return scored[0][1]
    return None


def search_products(query, catalog=None):
    """Exact match in a supplied catalog, else the live site."""
    if catalog is not None:
        products = [p if _is_normalised(p) else normalise_product(p)
                    for p in catalog]
        return _match_in_catalog(query, [p for p in products if p])
    return search_live_product_result(query)[1]


def search_live_product_result(query):
    """(status, product): found / not_found / unavailable.

    SKU/plain-digit/link queries use the detail endpoint, so an
    invalid code is a real 404. Name queries use live search and
    only an exact/unique match is claimed.
    """
    sku = extract_sku(query)
    if sku:
        return fetch_product_detail(sku)
    cleaned = clean_product_query(query)
    if not cleaned:
        return "unavailable", None
    products = fetch_catalog(cleaned)
    if not products:
        # Empty live search for a name = not found; a network failure
        # also lands here, so the caller uses the safe fallback reply.
        return "not_found", None
    product = _match_in_catalog(query, products)
    return ("found", product) if product else ("not_found", None)


def search_live_product(query, catalog=None):
    if catalog is not None:
        return search_products(query, catalog=catalog)
    return search_live_product_result(query)[1]



def _visual_once(image_bytes, mime):
    """One visual-search call -> (status, [normalised matches], keywords)."""
    data_uri = "data:%s;base64,%s" % (mime, base64.b64encode(image_bytes).decode())
    try:
        response = requests.post(
            VISUAL_SEARCH_API, timeout=55,
            headers={"Content-Type": "application/json",
                     "User-Agent": "TawZoon-Bot/1.0"},
            json={"imageBase64": data_uri, "mimeType": mime})
        if response.status_code != 200:
            return "unavailable", [], []
        payload = response.json()
    except (requests.RequestException, ValueError):
        return "unavailable", [], []
    detected = payload.get("detectedItem") or {}
    keywords = [str(k) for k in (detected.get("keywords") or []) if k]
    matches = [normalise_product(m) for m in (payload.get("matchedProducts") or [])]
    return "ok", [m for m in matches if m and m.get("sku")], keywords


# ---------- deterministic catalog image verification ----------
# Live 15 Dec round 2: the site visual API is nondeterministic and,
# after WhatsApp/Messenger JPEG compression, often ties many SKUs at
# the same score (90) or drops the true product to 68, so score-only
# claiming gave false "exact product not found" for catalog products
# (maroon Ferrari, green/black Only God). The screenshot photo is
# usually the catalog photo itself, so we verify directly: crop the
# photo band out of the screenshot (UI/black bars removed), then
# compare it pixel-wise with candidate catalog images. True matches
# measured MSE 0.003-0.009 / corr 0.91-0.99; a grid screenshot with
# no single product measured MSE 0.046 / corr 0.06 (no claim).
_IMG_FEATURE_CACHE = {}


def _jpeg_bytes(im, quality=90):
    import io
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def _content_bands(im):
    """Photo bands in a tall screenshot: rows that are not uniform
    black/white UI bars. Returns [(start_frac, end_frac), ...]."""
    small = im.resize((90, 200))
    px = list(small.getdata())
    bands, start = [], None
    for y in range(200):
        row = px[y * 90:(y + 1) * 90]
        vals = [sum(p) / 3.0 for p in row]
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        content = var ** 0.5 > 12 or 25 < mean < 235
        if content and start is None:
            start = y
        if not content and start is not None:
            if y - start > 15:
                bands.append((start / 200.0, y / 200.0))
            start = None
    if start is not None and 200 - start > 15:
        bands.append((start / 200.0, 1.0))
    # Largest photo band first: a thin header/UI strip band used
    # to win crops[0] (brown Ferrari live miss, round 2/3) and
    # poison the visual variants with a header-only image.
    bands.sort(key=lambda b: b[1] - b[0], reverse=True)
    if bands:
        biggest = bands[0][1] - bands[0][0]
        bands = [b for b in bands if b[1] - b[0] >= max(0.16, biggest * 0.35)]
    return bands


def _screenshot_crops(im):
    """Band crops (with small boundary variations) + fixed crops."""
    w, h = im.size
    crops = []
    for s, e in _content_bands(im):
        for ds, de in ((0, 0), (-.02, .02), (.02, -.02), (-.04, 0), (0, .04)):
            crops.append(im.crop((0, int(h * max(s + ds, 0)), w,
                                  int(h * min(e + de, 1)))))
    # Grid screenshots (4 colour variants, visible SKU below):
    # each quadrant is one catalog photo, so quadrant crops let
    # pixel verification claim the product even when OCR and
    # the visual API both return nothing (grid live miss).
    if crops:
        band = crops[0]; bw, bh = band.size
        for fx in (0, .5):
            for fy in (0, .5):
                crops.append(band.crop((int(bw * fx), int(bh * fy),
                                        int(bw * (fx + .5)),
                                        int(bh * (fy + .5)))))
    if h > w * 1.15:
        for box in ((0, int(h * .18), w, int(h * .82)),
                    (0, int(h * .32), w, int(h * .97))):
            crops.append(im.crop(box))
    return crops or [im]


def _image_variants(image_bytes, mime):
    """JPEG variants for the visual API: photo-band crop first
    (closest to a plain product photo), then full frame. Sending
    JPEG instead of a large PNG also avoids API timeouts."""
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        crops = _screenshot_crops(im)
        variants = [(_jpeg_bytes(crops[0]), "image/jpeg"),
                    (_jpeg_bytes(im), "image/jpeg")]
        if len(crops) > 1:
            variants.append((_jpeg_bytes(crops[min(3, len(crops) - 1)]),
                             "image/jpeg"))
        return variants
    except Exception:
        return [(image_bytes, mime)]


def _feature(im, size=44):
    """Downscaled RGB pixels + per-channel mean/std for MSE/corr."""
    px = list(im.resize((size, size)).getdata())
    channels = [[p[c] / 255.0 for p in px] for c in range(3)]
    stats = []
    for ch in channels:
        mean = sum(ch) / len(ch)
        var = sum((v - mean) ** 2 for v in ch) / len(ch)
        stats.append((mean, var ** 0.5 or 1e-9))
    return channels, stats


def _feature_similarity(feat_a, feat_b):
    """(mse, mean per-channel correlation)."""
    mse_total, corrs = 0.0, []
    for c in range(3):
        a, b = feat_a[0][c], feat_b[0][c]
        ma, sa = feat_a[1][c]
        mb, sb = feat_b[1][c]
        mse = cov = 0.0
        for x, y in zip(a, b):
            d = x - y
            mse += d * d
            cov += (x - ma) * (y - mb)
        mse_total += mse / len(a)
        corrs.append(cov / len(a) / (sa * sb))
    return mse_total / 3.0, sum(corrs) / 3.0


def _candidate_image_feature(url):
    if url in _IMG_FEATURE_CACHE:
        return _IMG_FEATURE_CACHE[url]
    feat = None
    try:
        import io
        from PIL import Image
        full = url if url.startswith("http") else TAWZOON_SITE.rstrip("/") + url
        r = requests.get(full, timeout=12,
                         headers={"User-Agent": "TawZoon-Bot/1.0"})
        if r.status_code == 200 and r.content:
            feat = _feature(Image.open(io.BytesIO(r.content)).convert("RGB"))
    except Exception:
        feat = None
    if len(_IMG_FEATURE_CACHE) > 600:
        _IMG_FEATURE_CACHE.clear()
    _IMG_FEATURE_CACHE[url] = feat
    return feat


def _catalog_candidates(keywords, visual_skus):
    """Candidate products (with images) from visual-API SKUs and
    keyword catalog search, so the true product is in the set even
    when the visual API scored it low or tied it with others."""
    by_sku = {}
    for sku in visual_skus:
        status, payload = _get_json(PRODUCT_API + "/" + quote(sku))
        if status == 200 and isinstance(payload, dict):
            p = normalise_product(payload)
            if p and p.get("sku"):
                by_sku[p["sku"].upper()] = p
    terms = []
    for kw in keywords:
        for word in re.findall(r"[a-z]{4,}", str(kw).lower()):
            if word not in terms and word not in ("winter", "premium",
                                                  "stylish", "mens", "men"):
                terms.append(word)
    _cat = ("hoodie", "shirt", "pant", "jacket", "panjabi", "saree",
            "shoes", "sneakers", "watch", "bag", "tshirt", "trouser")
    terms.sort(key=lambda w: _cat.index(w) if w in _cat else 99)
    for term in terms[:3]:
        for p in fetch_catalog(term):
            if p.get("sku"):
                by_sku.setdefault(p["sku"].upper(), p)
    return list(by_sku.values())[:130]


def _verify_by_catalog_images(im, candidates, priority_skus=()):
    """Best per-SKU pixel match of screenshot crops vs catalog
    images. Returns [(mse, corr, product), ...] sorted best first."""
    crop_feats = [_feature(c) for c in _screenshot_crops(im)[:13]]
    jobs = []
    for p in candidates:
        # All images for visual-matched SKUs (the exact colour
        # photo is often image 4+); first 4 for catalog candidates.
        limit = 8 if p["sku"].upper() in priority_skus else 4
        for url in (p.get("images") or [])[:limit]:
            jobs.append((p, url))
    jobs = jobs[:270]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=24) as ex:
        feats = list(ex.map(lambda j: _candidate_image_feature(j[1]), jobs))
    best = {}
    for (p, _url), feat in zip(jobs, feats):
        if feat is None:
            continue
        for cf in crop_feats:
            mse, corr = _feature_similarity(cf, feat)
            sku = p["sku"].upper()
            if sku not in best or mse < best[sku][0]:
                best[sku] = (mse, corr, p)
    return sorted(best.values(), key=lambda x: x[0])


def visual_search_live(image_bytes, image_mime="image/jpeg"):
    """Site visual search + deterministic catalog verification.
    (status, product, detected_keywords).

    Sequential, band-crop first: parallel visual calls overload
    the site API (live: all variants unavailable), and one good
    call gives keywords/candidates enough for pixel verification
    against catalog images. Extra variants/retry only run when
    verification has not claimed yet. A product is claimed only
    on strong pixel verification with margin, or a site exact /
    >=85 score with no near tie. Similar never claimed.
    """
    if not image_bytes:
        return "unavailable", None, []
    mime = (image_mime or "image/jpeg").split(";")[0].strip() or "image/jpeg"
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        im = None
    variants = _image_variants(image_bytes, mime)
    if im is not None:
        crop = _screenshot_crops(im)[0]
        small = crop.copy(); small.thumbnail((640, 640))
        variants.append((_jpeg_bytes(small, 72), "image/jpeg"))
    results, keywords, visual_best = [], [], {}
    _verified_for = set()

    def absorb(result):
        nonlocal keywords
        results.append(result)
        _st, matches, kw = result
        keywords = keywords or kw
        for top in matches:
            try:
                score = float(top.get("match_score"))
            except (TypeError, ValueError):
                score = 0.0
            exact = top.get("is_exact_match") is True
            sku = top["sku"].upper()
            if sku not in visual_best or score > visual_best[sku][0]:
                visual_best[sku] = (score, exact, top)

    def _claim_from_ranked(ranked_img, require_signal=True):
        if not ranked_img:
            return None
        mse, corr, top = ranked_img[0]
        second = ranked_img[1] if len(ranked_img) > 1 else None
        margin = (second is None or second[0] >= mse * 1.3
                  or second[1] <= corr - 0.04)
        vscore, vexact, _vp = visual_best.get(top["sku"].upper(),
                                              (0, False, None))
        print(f"Image verify best {top['sku']} mse={mse:.4f} "
              f"corr={corr:.3f}", flush=True)
        if mse <= 0.012 and corr >= 0.88 and margin \
                and (not require_signal or vexact or vscore >= 60
                     or keywords):
            status, detail = fetch_product_detail(top["sku"])
            if status == "found" and detail and detail.get("sku") \
                    and detail["sku"].upper() == top["sku"].upper():
                detail["match_score"] = vscore
                detail["is_exact_match"] = True
                return detail
        return None

    def verified_claim():
        if im is None or not (keywords or visual_best):
            return None
        key = (frozenset(visual_best), tuple(keywords[:2]))
        if key in _verified_for:
            return None
        _verified_for.add(key)
        try:
            candidates = _catalog_candidates(keywords, list(visual_best))
            ranked_img = _verify_by_catalog_images(
                im, candidates, set(visual_best))
        except Exception as exc:
            print(f"Catalog image verify failed: {exc}", flush=True)
            return None
        return _claim_from_ranked(ranked_img)

    def category_scan_claim():
        # Deterministic fallback when the visual API returns no
        # keywords/matches at all (live brown/grid): scan common
        # catalog categories and pixel-verify. Strict thresholds
        # keep absent products unclaimed; image features and the
        # catalog cache stay warm in-process for the next image.
        if im is None:
            return None
        kw_terms = []
        for kw in keywords:
            for word in re.findall(r"[a-z]{4,}", str(kw).lower()):
                if word not in kw_terms:
                    kw_terms.append(word)
        scan = kw_terms + [t for t in ("hoodie", "jacket", "shirt",
                                       "pant", "panjabi", "shoes",
                                       "saree", "watch", "bag")
                           if t not in kw_terms]
        for term in scan[:6]:
            try:
                candidates = _catalog_candidates([term], [])
                if not candidates:
                    continue
                ranked_img = _verify_by_catalog_images(im, candidates, set())
            except Exception as exc:
                print(f"Category scan {term} failed: {exc}", flush=True)
                continue
            detail = _claim_from_ranked(ranked_img, require_signal=False)
            if detail:
                print(f"Category scan claimed via {term}", flush=True)
                return detail
        return None

    empty_ok = 0
    for variant in variants:
        absorb(_visual_once(variant[0], variant[1]))
        detail = verified_claim()
        if detail:
            return "found", detail, keywords
        if results[-1][0] == "ok" and not keywords and not visual_best:
            empty_ok += 1
            if empty_ok >= 2:
                break  # API has nothing; category scan decides
        if results[-1][0] == "ok" and (keywords or visual_best) \
                and variant is not variants[0]:
            break
    detail = category_scan_claim()
    if detail:
        return "found", detail, keywords
    any_ok = any(st == "ok" for st, _m, _k in results)
    strong = {s: v for s, v in visual_best.items() if v[1] or v[0] >= 85}
    if strong:
        ranked = sorted(strong.values(), key=lambda x: (x[1], x[0]),
                        reverse=True)
        score, exact, top = ranked[0]
        tied = [r for r in ranked[1:] if not exact and r[0] >= score - 4]
        if not tied:
            status, detail = fetch_product_detail(top["sku"])
            if status == "found" and detail and detail.get("sku") \
                    and detail["sku"].upper() == top["sku"].upper():
                detail["match_score"] = score
                detail["is_exact_match"] = exact
                return "found", detail, keywords
        print(f"Visual ambiguous {[(r[2]['sku'], r[0]) for r in ranked]}",
              flush=True)
    return ("not_found" if any_ok else "unavailable"), None, keywords


def _alternate_images(im):
    """Alternate band/compression views for the second-pass scan.

    Round 4 live: maroon Ferrari screenshot was OCR-classified
    app/other, so visual search never ran and the AI gave a
    generic pitch. The retry must not depend on the same single
    crop/compression that just failed: band crop, side-trimmed
    band, centre square, and a recompressed/downscaled band each
    get pixel-verified against catalog images."""
    w, h = im.size
    crops = _screenshot_crops(im)
    band = crops[0] if crops else im
    bw, bh = band.size
    alts = [band]
    if bw > 80:
        alts.append(band.crop((int(bw * .04), 0, int(bw * .96), bh)))
    side = min(bw, bh)
    alts.append(band.crop(((bw - side) // 2, (bh - side) // 2,
                           (bw + side) // 2, (bh + side) // 2)))
    try:
        import io
        from PIL import Image
        small = band.copy(); small.thumbnail((640, 640))
        alts.append(Image.open(io.BytesIO(
            _jpeg_bytes(small, 70))).convert("RGB"))
        full = im.copy(); full.thumbnail((720, 720))
        alts.append(Image.open(io.BytesIO(
            _jpeg_bytes(full, 80))).convert("RGB"))
    except Exception:
        pass
    return alts


def _detail_if_pixel_claim(ranked_img):
    """Strict pixel claim -> detail-verified product, else None.
    Same thresholds/margin as visual_search_live; similar or
    absent products stay unclaimed."""
    if not ranked_img:
        return None
    mse, corr, top = ranked_img[0]
    second = ranked_img[1] if len(ranked_img) > 1 else None
    margin = (second is None or second[0] >= mse * 1.3
              or second[1] <= corr - 0.04)
    print(f"Second-pass verify best {top['sku']} mse={mse:.4f} "
          f"corr={corr:.3f}", flush=True)
    if mse <= 0.012 and corr >= 0.88 and margin:
        status, detail = fetch_product_detail(top["sku"])
        if status == "found" and detail and detail.get("sku") \
                and detail["sku"].upper() == top["sku"].upper():
            detail["is_exact_match"] = True
            return detail
    return None


def deterministic_pixel_scan(image_bytes, image_mime="image/jpeg",
                             keywords=()):
    """Second pass: category/pixel scan over alternate bands and
    compressions, no visual-API or OCR dependence. Returns a
    detail-verified exact product or None (never similar)."""
    if not image_bytes:
        return None
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        return None
    kw_terms = []
    for kw in keywords or ():
        for word in re.findall(r"[a-z]{4,}", str(kw).lower()):
            if word not in kw_terms and word not in (
                    "winter", "premium", "stylish", "mens", "men"):
                kw_terms.append(word)
    scan = kw_terms + [t for t in ("hoodie", "jacket", "shirt",
                                   "pant", "panjabi", "shoes",
                                   "saree", "watch", "bag")
                       if t not in kw_terms]
    alts = _alternate_images(im)
    for term in scan[:6]:
        try:
            candidates = _catalog_candidates([term], [])
        except Exception as exc:
            print(f"Second-pass scan {term} failed: {exc}", flush=True)
            continue
        if not candidates:
            continue
        for alt in alts:
            try:
                ranked = _verify_by_catalog_images(alt, candidates, set())
            except Exception as exc:
                print(f"Second-pass verify failed: {exc}", flush=True)
                continue
            detail = _detail_if_pixel_claim(ranked)
            if detail:
                print(f"Second-pass scan claimed via {term}", flush=True)
                return detail
    return None


def format_product_reply(product):
    """Correct live info + exact product link. No work links."""
    if not product:
        return FALLBACK_REPLY
    bits = []
    if product.get("name"):
        bits.append(product["name"])
    if product.get("sku"):
        bits.append(f"কোড: {product['sku']}")
    reply = "প্রোডাক্টটা পেয়েছি: " + ", ".join(bits) + "।"
    details = []
    # Sha Ali rule: selling price ONLY — never wholesale/original/
    # previous price in a product reply.
    if product.get("price") not in (None, ""):
        details.append(f"দাম: {product['price']} টাকা")
    status = (product.get("stock_status") or "").lower()
    if status == "in_stock":
        details.append("স্টক আছে")
    elif status in ("out_of_stock", "stock_out", "sold_out"):
        details.append("স্টক শেষ")
    elif product.get("stock") not in (None, ""):
        details.append(f"স্টক: {product['stock']}")
    if product.get("sizes"):
        details.append("সাইজ: " + ", ".join(product["sizes"]))
    if details:
        reply += " " + ", ".join(details) + "।"
    reply += "\n" + (product.get("url") or TAWZOON_SITE)
    return reply
