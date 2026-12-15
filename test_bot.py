"""Simulated Messenger webhook tests. Send/AI/product mocked.
Run: python3 test_bot.py"""
import os, sys, time
os.environ["VERIFY_TOKEN"]="test-verify"; os.environ["PAGE_ACCESS_TOKEN"]="test-token"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot, product_search, ai
bot.FOLLOWUP_WAIT_SECONDS=1
SENT=[]
bot.send_message=lambda to,text: SENT.append((to,text)) or True
bot.send_typing=lambda rid: None
bot.get_ai_reply=lambda *a,**k:(None,None)
NAMES={}
bot.customer_name=lambda sid: NAMES.get(sid,"Rahim")
bot.fetch_image_bytes=lambda url:(b"fakejpg","image/jpeg")
bot.deterministic_pixel_scan=lambda *a,**k:None
client=bot.app.test_client(); n=[0]; fails=[]; total=[0]
def payload(text=None,sender="111",image=False,audio=False):
    n[0]+=1; msg={"mid":f"m{n[0]}"}
    if text: msg["text"]=text
    if image: msg["attachments"]=[{"type":"image","payload":{"url":"https://example.com/p.jpg"}}]
    if audio: msg["attachments"]=[{"type":"audio","payload":{"url":"https://example.com/v.ogg"}}]
    return {"object":"page","entry":[{"messaging":[{"sender":{"id":sender},"recipient":{"id":bot.PAGE_ID},"message":msg}]}]}
def send(p):
    before=len(SENT); r=client.post("/webhook",json=p); assert r.status_code==200
    return SENT[before:]
def check(label,cond,detail=""):
    total[0]+=1; print(("PASS " if cond else "FAIL ")+label+("" if cond else f" :: {detail}"))
    if not cond: fails.append(label)
check("health",client.get("/").data==b"TawZoon Messenger Bot is running!")
check("verify",client.get("/webhook?hub.mode=subscribe&hub.verify_token=test-verify&hub.challenge=42").data==b"42")
NAMES["111"]="Alisa Rahman"
r=send(payload("hello")); check("hello maam no name",r and r[0][1].startswith("হ্যালো ম্যাম") and "Alisa" not in r[0][1],r)
r=send(payload("Assalamualaikum","222")); check("full salam",r and r[0][1].startswith("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ"),r)
r=send(payload("malik ke","222")); check("owner no H",r and "শা আলী" in r[0][1] and "শাহ আলী" not in r[0][1],r)
r=send(payload("ami kaj korte chai","333")); check("work links",r and "tawzoon.ai.studio/download" in r[0][1] and "tawzoon.ai.studio/register" in r[0][1],r)
r=send(payload("referral","444")); check("referral dashboard",r and "tawzoon.ai.studio/dashboard" in r[0][1] and "download" not in r[0][1],r)
r=send(payload("order kivabe korbo","555")); check("order steps",r and "dashboard" in r[0][1] and "সাইজ সিলেক্ট" in r[0][1] and "অর্ডার কনফার্ম" in r[0][1],r)
for q,needle in [("dashboard link den","/dashboard"),("order tracking","/orders"),("cart","/cart"),("login link den","/login"),("register link den","/register"),("download link den","/download"),("ki ki product ache","https://tawzoon.ai.studio/")]:
    r=send(payload(q,"6"+str(n[0]))); check("section "+q,r and needle in r[0][1],r)
prod={"name":"Premium Stylish North Face Hoodie","sku":"SKU-32633","price":800,"stock_status":"in_stock","sizes":["M","L","XL"],"url":"https://tawzoon.ai.studio/?product=SKU-32633"}
bot.search_live_product_result=lambda text:("found",prod) if "32633" in text or "Hoodie" in text else ("not_found",None)
bot.fetch_catalog=lambda name:[prod]
for q in ["SKU-32633 product ta ache?","32633 code er product ta den","Premium Stylish North Face Hoodie dam koto","https://tawzoon.ai.studio/?product=SKU-32633"]:
    bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
    r=send(payload(q,"777")); check("exact "+q[:20],r and "800 টাকা" in r[0][1] and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1],r)
bot.RECENT_TRIGGERS.clear(); r=send(payload("SKU-999999 product ta ache?","888"))
check("invalid sku",bool(r) and "SKU-32633" not in r[0][1],r)
bot.extract_screenshot_product_info=lambda **k:{}
bot.visual_search_live=lambda b,m:("found",prod,[])
bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
r=send(payload("ei product ta ache?","999",image=True)); check("picture exact",r and "SKU-32633" in r[0][1] and "800" in r[0][1],r)
r=send(payload("ata ase","999")); check("picture followup no duplicate",r==[],r)
bot.visual_search_live=lambda b,m:("not_found",None,["hoodie"])
bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
r=send(payload(None,"1000",image=True)); check("picture strict not found",r and "SKU-32633" not in r[0][1],r)
# --- screenshot understanding: visible SKU/name first, visual last ---
visual_calls=[]
def visual_not_found(b,m):
    visual_calls.append(1); return ("not_found",None,["hoodie"])
bot.visual_search_live=visual_not_found
def fresh():
    bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear(); visual_calls.clear()
# screenshot with visible SKU (visual would fail on UI screenshot)
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
fresh(); r=send(payload("eta ache?","4001",image=True))
check("screenshot visible SKU exact",r and "SKU-32633" in r[0][1] and "800 টাকা" in r[0][1] and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1] and not visual_calls,r)
# screenshot with visible exact title only
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
fresh(); r=send(payload(None,"4002",image=True))
check("screenshot visible name exact",r and "SKU-32633" in r[0][1] and "800 টাকা" in r[0][1] and not visual_calls,r)
# visible title but catalog returns a DIFFERENT (similar) product: never claim
bot.fetch_catalog=lambda name:[{"name":"Premium Stylish Hoodie Jacket","sku":"SKU-11111","price":900,"stock_status":"in_stock","sizes":[],"url":"https://tawzoon.ai.studio/?product=SKU-11111"}]
bot.search_live_product_result=lambda text:("found",{"name":"Premium Stylish Hoodie Jacket","sku":"SKU-11111","price":900,"stock_status":"in_stock","sizes":[],"url":"https://tawzoon.ai.studio/?product=SKU-11111"})
fresh(); r=send(payload(None,"4003",image=True))
check("screenshot similar name not claimed",r and "SKU-11111" not in r[0][1] and "900" not in r[0][1] and visual_calls,r)
bot.search_live_product_result=lambda text:("found",prod) if "32633" in text or "Hoodie" in text else ("not_found",None)
bot.fetch_catalog=lambda name:[prod]
# visible SKU not in TawZoon + no title: visual exact still tried, then honest not-found
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"999999","name":"","ambiguous":False,"candidates":[]}
fresh(); r=send(payload(None,"4004",image=True))
check("screenshot unknown SKU no false claim",r and "SKU-32633" not in r[0][1] and visual_calls,r)
# several products, no clear main: ask which, claim none
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":True,"candidates":[{"sku":"32633","name":"Premium Stylish North Face Hoodie"},{"sku":"19772","name":"Pure Cotton full Sleeve Check Shirt"}]}
fresh(); r=send(payload("dam koto","4005",image=True))
check("screenshot ambiguous asks which",r and "কোন প্রোডাক্টটা" in r[0][1] and "SKU-32633" in r[0][1] and "SKU-19772" in r[0][1] and "?product=" not in r[0][1] and "800" not in r[0][1] and visual_calls,r)
# plain photo, no visible text: visual exact search
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m:("found",prod,[])
fresh(); r=send(payload(None,"4006",image=True))
check("photo no text visual exact",r and "SKU-32633" in r[0][1] and "800" in r[0][1],r)
# app screenshot: AI answers from screen, no product claim, no WhatsApp number
bot.visual_search_live=lambda b,m:("not_found",None,[])
bot.extract_screenshot_product_info=lambda **k:{"kind":"app_ui","sku":"","name":"","ambiguous":False,"candidates":[],"visible_text":"Dashboard balance"}
bot.get_ai_reply=lambda *a,**k:("এটা ড্যাশবোর্ড স্ক্রিন, এখানে ব্যালেন্স দেখা যাচ্ছে।","mock")
fresh(); r=send(payload("eta bujhi na","4007",image=True))
check("app screenshot understood",r and "ড্যাশবোর্ড" in r[0][1] and "01337176925" not in r[0][1],r)
bot.get_ai_reply=lambda *a,**k:(None,None)
# extraction parser: fenced JSON, phone never a SKU, candidates kept
info=ai.parse_screenshot_extraction('```json\n{"kind":"product","sku":"01337176925","name":"Hoodie","ambiguous":false,"candidates":[]}\n```')
check("parser phone not sku",info.get("sku")=="" and info.get("name")=="Hoodie",info)
info=ai.parse_screenshot_extraction('{"kind":"product","sku":"SKU-32633","name":"Premium Stylish North Face Hoodie","ambiguous":true,"candidates":[{"sku":"32633","name":"A"},{"sku":"19772","name":"B"}]}')
check("parser visible SKU beats ambiguous",info.get("ambiguous") is False and info.get("sku")=="32633",info)
check("parser garbage empty",ai.parse_screenshot_extraction("sorry no") == {},"")
r=send(payload("manush er sathe kotha bolbo","2000"))
check("handoff with number",r and "01337176925" in r[0][1] and "অপেক্ষা" in r[0][1],r)
r=send(payload("hello","2000")); check("handoff pause",r==[],r)
r=send(payload("hello","2001")); check("other chat continues",bool(r),r)
bot.RECENT_TRIGGERS.clear()
r=send(payload("product kinbo","3000")); check("buyer number",r and "01337176925" in r[0][1],r)
# --- 15 Dec live failures: double reply / silenced new screenshot ---
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m:("found",prod,[])
fresh(); r1=send(payload(None,"5001",image=True)); r2=send(payload("ata ase","5001"))
check("picture+ata ase one reply only",len(r1)==1 and r2==[],(r1,r2))
r3=send(payload(None,"5001",image=True))
check("new screenshot same SKU answered again",len(r3)==1 and "SKU-32633" in r3[0][1],r3)
bot.visual_search_live=lambda b,m:("not_found",None,["hoodie"])
bot.extract_screenshot_product_info=lambda **k:{}
fresh(); r1=send(payload(None,"5002",image=True)); r2=send(payload("ata ase","5002"))
check("fallback then ata ase no double",len(r1)==1 and r2==[],(r1,r2))
# duplicate title: name alone must not claim one of several SKUs
bot.fetch_catalog=lambda name:[prod,dict(prod,sku="SKU-11111",url="https://tawzoon.ai.studio/?product=SKU-11111")]
check("duplicate title not claimed by name",bot._strict_name_reply("Premium Stylish North Face Hoodie") is None,"")
bot.fetch_catalog=lambda name:[prod]
# crop variants for tall screenshots
import io as _io
from PIL import Image as _Im
_buf=_io.BytesIO(); _Im.new("RGB",(720,1600),(200,30,30)).save(_buf,"PNG")
check("screenshot crop variants",len(product_search._image_variants(_buf.getvalue(),"image/png"))>=2,"")
_buf=_io.BytesIO(); _Im.new("RGB",(800,800),(200,30,30)).save(_buf,"PNG")
check("plain photo no crops",len(product_search._image_variants(_buf.getvalue(),"image/png"))>=1,"")

# --- round 2: band crop + catalog pixel verification ---
_shot=_Im.new("RGB",(720,1600),(0,0,0))
_shot.paste(_Im.new("RGB",(720,720),(180,40,40)),(0,480))
_bands=product_search._content_bands(_shot)
check("content band finds photo",bool(_bands) and abs(_bands[0][0]-0.30)<0.04 and abs(_bands[0][1]-0.75)<0.04,_bands)
_f1=product_search._feature(_Im.new("RGB",(100,100),(180,40,40)))
_f2=product_search._feature(_Im.new("RGB",(100,100),(180,40,40)))
_f3=product_search._feature(_Im.new("RGB",(100,100),(40,40,180)))
check("feature identical mse0",product_search._feature_similarity(_f1,_f2)[0]==0,"")
check("feature different colour mse high",product_search._feature_similarity(_f1,_f3)[0]>0.05,"")
check("normalise keeps images",product_search.normalise_product({"nameEn":"X","productCode":"SKU-1","images":[{"url":"/uploads/a.webp"}]})["images"]==["/uploads/a.webp"],"")


# --- round 3: header strip band, grid quadrant, OCR merge ---
_shot=_Im.new("RGB",(720,1600),(0,0,0))
_shot.paste(_Im.new("RGB",(720,220),(90,90,90)),(0,170))
_shot.paste(_Im.new("RGB",(720,980),(180,40,40)),(0,480))
_bands=product_search._content_bands(_shot)
check("largest band first not header strip",bool(_bands) and _bands[0][1]-_bands[0][0]>0.5,_bands)
check("quadrant crops present",len(product_search._screenshot_crops(_shot))>=9,"")
check("ocr merge unique candidate sku",ai._merge_ocr([{"candidates":[{"sku":"34696","name":"A"},{"sku":"34696","name":"B"}]}]).get("sku")=="34696","")
check("ocr merge sku wins",ai._merge_ocr([{"name":"X"},{"sku":"34375"}]).get("sku")=="34375","")
_buf=_io.BytesIO(); _Im.new("RGB",(720,1600),(200,30,30)).save(_buf,"JPEG")
check("ocr text band variants",len(ai._ocr_image_variants(_buf.getvalue(),"image/jpeg"))==3,"")
# grid ambiguous but one visible SKU -> claim, never ask/not-found
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":True,"candidates":[{"sku":"32633","name":"A"},{"sku":"32633","name":"B"}]}
fresh(); r=send(payload("ata ase","9001",image=True))
check("grid unique visible SKU claimed",r and "SKU-32633" in r[0][1] and "কোন প্রোডাক্টটা" not in r[0][1],r)
# category scan claims when visual API empty (mocked candidates)
_orig_once,_orig_cand,_orig_verify,_orig_detail=(product_search._visual_once,product_search._catalog_candidates,product_search._verify_by_catalog_images,product_search.fetch_product_detail)
_prod2=prod
product_search._visual_once=lambda b,m:("ok",[],[])
product_search._catalog_candidates=lambda kw,skus:[_prod2] if kw==["hoodie"] else []
product_search._verify_by_catalog_images=lambda im,cands,prio:[(0.004,0.95,_prod2)]
product_search.fetch_product_detail=lambda code:("found",_prod2)
_st,_p,_kw=product_search.visual_search_live(_buf.getvalue(),"image/jpeg")
check("category scan claims visual-empty",_st=="found" and _p["sku"]=="SKU-32633",(_st,_p))
product_search._verify_by_catalog_images=lambda im,cands,prio:[(0.05,0.1,_prod2)]
_st,_p,_kw=product_search.visual_search_live(_buf.getvalue(),"image/jpeg")
check("category scan absent not claimed",_st=="not_found" and _p is None,(_st,_p))
product_search._visual_once,_orig_cand2= _orig_once,None
product_search._catalog_candidates,_orig_cand=_orig_cand,None
product_search._verify_by_catalog_images=_orig_verify
product_search.fetch_product_detail=_orig_detail



# --- round 3 caption race: text first, image late -> single ---
import threading as _th
bot.FOLLOWUP_WAIT_SECONDS=6
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"","ambiguous":False,"candidates":[]}
fresh(); bot.RECENT_IMAGES.clear()
_t=_th.Thread(target=lambda: send(payload("ata ase","9101"))); _t.start()
time.sleep(1.5); r_img=send(payload(None,"9101",image=True)); _t.join()
check("caption text before image single exact",len(r_img)==1 and "SKU-32633" in r_img[0][1],r_img)
bot.FOLLOWUP_WAIT_SECONDS=1
fresh(); bot.RECENT_IMAGES.clear()
r=send(payload("ata ase","9102"))
check("followup no image asks photo no pitch",r and "ছবিটা আবার পাঠাবেন" in r[0][1] and "download" not in r[0][1] and "register" not in r[0][1],r)
check("followup variants",bot.is_image_followup("eta ki ase") and bot.is_image_followup("product ta ase?"),"")
bot.FOLLOWUP_WAIT_SECONDS=40

# --- round 4: atomic claim, exactly one reply per image+caption ---
# Live round 3: caption text timed out and claimed the PREVIOUS
# answered picture (grid -> prior SKU, maroon/green identical
# doubles), then the real image replied again.
_orig_build=bot.build_reply
def _slow_build(text,has_image=False,image_bytes=None,image_mime=None,image_url=None,**k):
    time.sleep(1.2)  # slow visual search
    sku="SKU-34696" if "grid" in (image_url or "") else "SKU-34375"
    return f"Product {sku} 755 টাকা https://tawzoon.ai.studio/?product={sku}"
bot.build_reply=_slow_build
def payload_url(sender,url=None,text=None,mid=None):
    n[0]+=1; msg={"mid":mid or f"m{n[0]}"}
    if text: msg["text"]=text
    if url: msg["attachments"]=[{"type":"image","payload":{"url":url}}]
    return {"object":"page","entry":[{"messaging":[{"sender":{"id":sender},"recipient":{"id":bot.PAGE_ID},"message":msg}]}]}
def run_pair(sender,first,second,delay=0.3):
    bot.RECENT_IMAGES.pop(sender,None); bot._IMAGE_STATES.pop(sender,None)
    bot.HUMAN_PAUSED.pop(sender,None); bot.RECENT_TRIGGERS.clear()
    before=len(SENT); ts=[]
    for i,p in enumerate([first,second]):
        t=_th.Thread(target=lambda p=p: send(p)); t.start(); ts.append(t)
        if i==0: time.sleep(delay)
    for t in ts: t.join()
    return SENT[before:]
bot.FOLLOWUP_WAIT_SECONDS=5
# text before image, previous picture answered long ago (grid case)
bot.RECENT_IMAGES["9201"]={"bytes":b"x","mime":"image/jpeg","url":"https://e/prev.jpg",
    "caption":"","at":time.time()-300,"answered_at":time.time()-200,"seq":0,
    "mid":"old","state":"answered","claimed_by":"old"}
bot._IMAGE_STATES.pop("9201",None); bot.RECENT_TRIGGERS.clear()
_before=len(SENT)
_t=_th.Thread(target=lambda: send(payload_url("9201",text="ata ase"))); _t.start()
time.sleep(0.5); send(payload_url("9201",url="https://e/grid.jpg")); _t.join()
r=SENT[_before:]
check("round4 text-before grid single correct no stale",
      len(r)==1 and "SKU-34696" in r[0][1] and "SKU-34375" not in r[0][1],r)
# image before text, slow search
r=run_pair("9202",payload_url("9202",url="https://e/maroon.jpg"),
           payload_url("9202",text="ata ase"))
check("round4 image-before slow single",len(r)==1 and "SKU-34375" in r[0][1],r)
# simultaneous
r=run_pair("9203",payload_url("9203",text="ata ase"),
           payload_url("9203",url="https://e/green.jpg"),delay=0)
check("round4 simultaneous single",len(r)==1,r)
r=run_pair("9204",payload_url("9204",url="https://e/green.jpg"),
           payload_url("9204",text="ata ase"),delay=0)
check("round4 simultaneous image-first single",len(r)==1,r)
# caption during slow search + next picture registers meanwhile:
# each picture one reply, caption none, answered flag not stolen
bot.RECENT_IMAGES.pop("9205",None); bot._IMAGE_STATES.pop("9205",None)
bot.RECENT_TRIGGERS.clear(); _before=len(SENT)
_ts=[_th.Thread(target=lambda: send(payload_url("9205",url="https://e/a.jpg")))]
_ts[0].start(); time.sleep(0.3)
_ts.append(_th.Thread(target=lambda: send(payload_url("9205",text="ata ase")))); _ts[1].start()
time.sleep(0.3)
_ts.append(_th.Thread(target=lambda: send(payload_url("9205",url="https://e/grid.jpg")))); _ts[2].start()
for t in _ts: t.join()
r=SENT[_before:]
check("round4 slow+caption+next picture two singles",
      len(r)==2 and "SKU-34375" in r[0][1] and "SKU-34696" in r[1][1],r)
# webhook retry same mid during slow search
bot.RECENT_IMAGES.pop("9206",None); bot._IMAGE_STATES.pop("9206",None)
bot.RECENT_TRIGGERS.clear(); _before=len(SENT)
_p=payload_url("9206",url="https://e/a.jpg",mid="retry-mid-1")
_ts=[_th.Thread(target=lambda: send(_p)),_th.Thread(target=lambda: send(_p))]
for t in _ts: t.start()
for t in _ts: t.join()
r=SENT[_before:]
check("round4 webhook retry same mid single",len(r)==1,r)
# stale answered followup, no new picture: ask-photo, never product
bot.FOLLOWUP_WAIT_SECONDS=1
bot.RECENT_IMAGES["9207"]={"bytes":b"x","mime":"image/jpeg","url":"https://e/grid.jpg",
    "caption":"","at":time.time()-700,"answered_at":time.time()-650,"seq":0,
    "mid":"old7","state":"answered","claimed_by":"old7"}
bot.RECENT_TRIGGERS.clear(); r=send(payload_url("9207",text="ata ase"))
check("round4 stale followup asks photo no stale product",
      len(r)==1 and "ছবিটা আবার পাঠাবেন" in r[0][1] and "SKU-" not in r[0][1],r)
bot.build_reply=_orig_build; bot.FOLLOWUP_WAIT_SECONDS=90


# --- round 5: maroon generic pitch must never happen ---
# Live round 4: maroon Ferrari single but generic AI description,
# no SKU/price/link. OCR app/other short-circuited visual search.
_pitch=lambda *a,**k:("Ferrari hoodie resell korte parben, download korun","mock")
bot.get_ai_reply=_pitch
bot.extract_screenshot_product_info=lambda **k:{"kind":"other","sku":"","name":"","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m:("found",prod,["hoodie"])
fresh(); r=send(payload("ata ase","9301",image=True))
check("round5 OCR other visual exact no pitch",
      len(r)==1 and "SKU-32633" in r[0][1] and "800" in r[0][1]
      and "resell" not in r[0][1],r)
# OCR app_ui + visual fails + second-pass scan claims
bot.extract_screenshot_product_info=lambda **k:{"kind":"app_ui","sku":"","name":"","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m:("not_found",None,["hoodie"])
bot.deterministic_pixel_scan=lambda b,m,keywords=():prod
fresh(); r=send(payload("ata ase","9302",image=True))
check("round5 OCR app second-pass exact",
      len(r)==1 and "SKU-32633" in r[0][1] and "resell" not in r[0][1],r)
# visual exception + OCR exception -> second pass still claims
def _boom(*a,**k): raise RuntimeError("api down")
bot.extract_screenshot_product_info=_boom
bot.visual_search_live=_boom
fresh(); r=send(payload("ata ase","9303",image=True))
check("round5 OCR+visual exception second-pass exact",
      len(r)==1 and "SKU-32633" in r[0][1],r)
# everything fails: exact-not-found + home + WhatsApp only, single
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m:("unavailable",None,[])
bot.deterministic_pixel_scan=lambda *a,**k:None
fresh(); r=send(payload("ata ase","9304",image=True))
check("round5 final fallback exact-not-found home number",
      len(r)==1 and "exact প্রোডাক্টটা" in r[0][1]
      and "https://tawzoon.ai.studio/" in r[0][1]
      and "01337176925" in r[0][1] and "resell" not in r[0][1]
      and "download" not in r[0][1] and "register" not in r[0][1]
      and "?product=" not in r[0][1],r)
# genuine screen-help app screenshot still explained, after scan fails
bot.extract_screenshot_product_info=lambda **k:{"kind":"app_ui","sku":"","name":"","ambiguous":False,"candidates":[],"visible_text":"Dashboard"}
bot.get_ai_reply=lambda *a,**k:("এটা ড্যাশবোর্ড স্ক্রিন।","mock")
fresh(); r=send(payload("eta bujhi na","9305",image=True))
check("round5 screen-help still explained",
      len(r)==1 and "ড্যাশবোর্ড" in r[0][1] and "01337176925" not in r[0][1],r)
bot.get_ai_reply=lambda *a,**k:(None,None)
# deterministic scan: alternate views, strict claim / absent reject
_seen_alts=[]
_orig_cand,_orig_verify,_orig_detail=(product_search._catalog_candidates,
    product_search._verify_by_catalog_images,product_search.fetch_product_detail)
product_search._catalog_candidates=lambda kw,skus:[prod] if kw==["hoodie"] else []
def _verify_alt(im,cands,prio):
    _seen_alts.append(im.size); return [(0.004,0.95,prod)]
product_search._verify_by_catalog_images=_verify_alt
product_search.fetch_product_detail=lambda code:("found",prod)
_buf=_io.BytesIO(); _shot.save(_buf,"JPEG",quality=85)
_p=product_search.deterministic_pixel_scan(_buf.getvalue(),"image/jpeg")
check("round5 scan claims alternate band",
      _p is not None and _p["sku"]=="SKU-32633" and _seen_alts,_p)
product_search._verify_by_catalog_images=lambda im,cands,prio:[(0.05,0.1,prod)]
_p=product_search.deterministic_pixel_scan(_buf.getvalue(),"image/jpeg")
check("round5 scan absent not claimed",_p is None,_p)
product_search._catalog_candidates=_orig_cand
product_search._verify_by_catalog_images=_orig_verify
product_search.fetch_product_detail=_orig_detail


# voice + availability context (Manik case)
bot.transcribe_audio=lambda b,m:"ami kaj korte chai"
bot.RECENT_TRIGGERS.clear()
r=send(payload(None,"9001",audio=True)); check("voice understood work links",r and "download" in r[0][1] and "লিখে" not in r[0][1],r)
bot.transcribe_audio=lambda b,m:""
r=send(payload(None,"9002",audio=True)); check("voice fail resend not write",r and "ভয়েসটা" in r[0][1] and "লিখে" not in r[0][1],r)
bot.extract_screenshot_product_info=lambda **k:{}
bot.visual_search_live=lambda b,m:("not_found",None,["jeans"])
bot.deterministic_pixel_scan=lambda *a,**k:None
r1=send(payload("বলছি এ-র কি আছে নি","9003",image=True))
r2=send(payload("এটা আছে নি","9003"))
check("photo availability one reply no pitch",len(r1)==1 and r2==[] and "download" not in r1[0][1] and "register" not in r1[0][1],(r1,r2))

_ctx=[]
bot.get_ai_reply=lambda *a,**k:(_ctx.append(k.get("context","")) or ("ঠিক আছে, দেখে জানাচ্ছি।","mock"))
send(payload("jeans pant ta lagbe","9101")); send(payload("oita ki hobe","9101"))
check("context passed to AI",any("jeans pant ta lagbe" in c for c in _ctx),_ctx)
bot.get_ai_reply=lambda *a,**k:(None,None)


# --- reply quality: understand first, answer exactly that ---
import inspect as _ins
check("prompt silent reasoning no pitch",
      "SILENTLY UNDERSTAND" in ai.SYSTEM_PROMPT
      and "No pitch" in ai.SYSTEM_PROMPT
      and "indirect hint" not in ai.SYSTEM_PROMPT, "")
check("temperature lowered", _ins.signature(ai._ask_gemini).parameters["temperature"].default == 0.25, "")
check("validate pitch rejected unasked",
      not ai.validate_reply("রিসেলিং করে আয় করতে পারবেন।", "order ta ashe nai", ""), "")
check("validate pitch allowed when work raised",
      ai.validate_reply("রিসেলিং করে আয় করতে পারবেন।", "kaj korte chai", ""), "")
check("validate generic nonanswer rejected",
      not ai.validate_reply("দুঃখিত, বুঝতে পারলাম না, লিখে পাঠান।", "eta ki", ""), "")
check("validate ai link rejected",
      not ai.validate_reply("এখানে যান https://tawzoon.ai.studio/download", "kaj chai", ""), "")
check("validate repeat previous rejected",
      not ai.validate_reply("আপনার অর্ডারটা দেখে জানাচ্ছি, একটু অপেক্ষা করুন।",
          "tarpor", "business: আপনার অর্ডারটা দেখে জানাচ্ছি, একটু অপেক্ষা করুন।"), "")
check("word boundary okhane not thanks",
      bot.detect_intent("okhane ki ache") != "thanks"
      and bot.detect_intent("this ta ki") != "greeting", bot.detect_intent("okhane ki ache"))
_ai_calls = []
def _mock_ai(answer):
    def f(msg, *a, **k):
        _ai_calls.append((msg, k.get("context", "")))
        return (answer, "mock")
    return f
bot.RECENT_TRIGGERS.clear()
bot.get_ai_reply = _mock_ai("অর্ডারটা কেন আসে নাই দেখছি, অর্ডার নাম্বারটা দিবেন?")
r = send(payload("hello, amar order ta ekhono ashe nai", "5001"))
check("greeting+question answered not pitch",
      r and "অর্ডার নাম্বার" in r[0][1] and "রিসেলিং কাজ সম্পর্কে" not in r[0][1], r)
r = send(payload("assalamu alaikum, order ta kobe ashbe bolen to", "5002"))
check("salam+question both answered",
      r and r[0][1].startswith("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ")
      and "অর্ডার নাম্বার" in r[0][1], r)
bot.get_ai_reply = _mock_ai("ব্যালেন্স কম দেখানোর কারণটা দেখছি, স্ক্রিনশটটা দিবেন?")
r = send(payload("na bhai kaj na, dashboard e balance kom dekhacche keno", "5003"))
check("correction answered, section link only",
      r and "স্ক্রিনশট" in r[0][1] and "tawzoon.ai.studio/dashboard" in r[0][1]
      and "download" not in r[0][1], r)
bot.get_ai_reply = _mock_ai("বাসায় বসেই শুরু করতে পারবেন, প্রথমে অ্যাকাউন্টটা খুলুন।")
r = send(payload("bashay boshe income korte chai, kivabe shuru korbo", "5004"))
check("work varied phrasing links once",
      r and r[0][1].count("tawzoon.ai.studio/download") == 1
      and r[0][1].count("tawzoon.ai.studio/register") == 1, r)
bot.get_ai_reply = _mock_ai("অ্যাকাউন্ট খোলার ধাপটা সহজ, তথ্যগুলো দিয়ে এগিয়ে যান।")
r = send(payload("account khulte giye atkay gesi, bujhtesi na", "5005"))
check("registration ai + exact links",
      r and "tawzoon.ai.studio/register" in r[0][1]
      and "youtube.com/shorts" in r[0][1], r)
bot.get_ai_reply = _mock_ai("কাস্টমার না নিলে ওই প্রোডাক্টের ডেলিভারি চার্জটা আপনাকেই বহন করতে হবে।")
r = send(payload("customer product na nile ki hobe", "5006"))
check("customer refusal not info form",
      r and "ডেলিভারি চার্জ" in r[0][1] and "মোবাইল নাম্বার:" not in r[0][1], r)
bot.get_ai_reply = _mock_ai("প্রোডাক্টটা কেন পান নাই দেখছি, কোন প্রোডাক্টটা বলবেন?")
r = send(payload("product ta pai nai ekhono", "5007"))
check("pai nai product not link resend",
      r and "আবার পাঠিয়ে দিচ্ছি" not in r[0][1] and "download" not in r[0][1], r)
r = send(payload("malik er sathe kotha bolbo", "5008"))
check("malik talk is handoff not owner name",
      r and "শা আলী" not in r[0][1] and "অপেক্ষা" in r[0][1], r)
bot.get_ai_reply = _mock_ai("কাজটা এখান থেকেই শুরু করতে পারবেন।")
r = send(payload("office e giye kaj korte chai", "5009"))
check("office mention not office-only answer",
      r and "মোহাম্মদপুর" not in r[0][1] and "download" in r[0][1], r)
bot.get_ai_reply = _mock_ai("ঠিক আছে, দেখে জানাচ্ছি।")
_ai_calls.clear()
send(payload("jeans pant tar dam jante chaisilam", "5010"))
send(payload("oita ki hobe", "5010"))
check("context previous only, latest separate",
      _ai_calls and "jeans pant" in _ai_calls[-1][1]
      and "oita ki hobe" not in _ai_calls[-1][1], _ai_calls)
bot.transcribe_audio = lambda b, m: "salam, amar order ta ekhono ashe nai keno"
bot.get_ai_reply = _mock_ai("অর্ডারটা দেরি হওয়ার কারণ দেখছি, নাম্বারটা দিবেন?")
r = send(payload(None, "5011", audio=True))
check("voice question understood and answered",
      r and "ওয়ালাইকুমুস সালাম" in r[0][1] and "নাম্বারটা" in r[0][1]
      and "রিসেলিং কাজ সম্পর্কে" not in r[0][1], r)
bot.get_ai_reply = lambda *a, **k: (None, None)
r = send(payload("ok", "5012"))
check("pure ack short no pitch", r and "রিসেলিং" not in r[0][1] and "download" not in r[0][1], r)
r = send(payload("delivery niye problem, order ta ashe nai", "5013"))
check("problem not emergency handoff fallback",
      r and "টিম থেকে একজন" not in r[0][1], r)

print(f"\n{total[0]} checks, {len(fails)} failures")
sys.exit(1 if fails else 0)
