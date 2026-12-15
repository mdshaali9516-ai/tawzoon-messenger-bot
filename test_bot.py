"""Simulated Messenger webhook tests. Send/AI/product mocked.
Run: python3 test_bot.py"""
import os, sys, time
os.environ["VERIFY_TOKEN"]="test-verify"; os.environ["PAGE_ACCESS_TOKEN"]="test-token"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot, product_search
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
for q in ["SKU-32633 product ta ache?","32633 code er product ta den","Premium Stylish North Face Hoodie dam koto","https://tawzoon.ai.studio/?product=SKU-32633"]:
    bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
    r=send(payload(q,"777")); check("exact "+q[:20],r and "800 টাকা" in r[0][1] and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1],r)
bot.RECENT_TRIGGERS.clear(); r=send(payload("SKU-999999 product ta ache?","888"))
check("invalid sku",bool(r) and "SKU-32633" not in r[0][1],r)
bot.visual_search_live=lambda b,m:("found",prod,[])
bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
r=send(payload("ei product ta ache?","999",image=True)); check("picture exact",r and "SKU-32633" in r[0][1] and "800" in r[0][1],r)
r=send(payload("ata ase","999")); check("picture followup no duplicate",r==[],r)
bot.visual_search_live=lambda b,m:("not_found",None,["hoodie"])
bot.RECENT_PRODUCT_REPLIES.clear(); bot.RECENT_TRIGGERS.clear()
r=send(payload(None,"1000",image=True)); check("picture strict not found",r and "SKU-32633" not in r[0][1],r)
r=send(payload("manush er sathe kotha bolbo","2000"))
check("handoff with number",r and "01337176925" in r[0][1] and "অপেক্ষা" in r[0][1],r)
r=send(payload("hello","2000")); check("handoff pause",r==[],r)
r=send(payload("hello","2001")); check("other chat continues",bool(r),r)
bot.RECENT_TRIGGERS.clear()
r=send(payload("product kinbo","3000")); check("buyer number",r and "01337176925" in r[0][1],r)
print(f"\n{total[0]} checks, {len(fails)} failures")
sys.exit(1 if fails else 0)
