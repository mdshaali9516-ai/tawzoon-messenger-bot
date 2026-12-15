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
client=bot.app.test_client(); n=[0]; fails=[]; total=[0]
def payload(text=None,sender="111",image=False):
    n[0]+=1; msg={"mid":f"m{n[0]}"}
    if text: msg["text"]=text
    if image: msg["attachments"]=[{"type":"image","payload":{"url":"https://example.com/p.jpg"}}]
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

print(f"\n{total[0]} checks, {len(fails)} failures")
sys.exit(1 if fails else 0)
