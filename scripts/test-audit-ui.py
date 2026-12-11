"""Browser checks for the audit. No live service or external account is contacted."""
import json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
WIDTHS=(320,390,750,751,768,1024,1440)
def main():
    folder=Path(sys.argv[1])
    manifest=json.loads((folder/"audit-manifest.json").read_text())
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    failures=[]
    count=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(reduced_motion="reduce")
        page.route("**/api/**",lambda r:r.fulfill(status=503,content_type="application/json",body="{}"))
        def find(role,lang,route):
            return next(m["file"] for m in manifest if (m["role"],m["lang"],m["route"])==(role,lang,route))
        for item in manifest:
            for width in WIDTHS:
                page.set_viewport_size({"width":width,"height":900})
                page.goto(origin+"/"+item["file"],wait_until="load")
                page.evaluate("document.fonts.ready")
                page.evaluate("Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))")
                measured=page.evaluate("""()=>({overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth),headings:document.querySelectorAll('h1').length,menu:[...document.querySelectorAll('#menu,#desktop-sidebar-toggle')].filter(e=>e.getClientRects().length).map(e=>[e.getBoundingClientRect().width,e.getBoundingClientRect().height])})""")
                if measured["overflow"]>1 or any(w<43.5 or h<43.5 for w,h in measured["menu"]):
                    failures.append((item["role"],item["lang"],item["route"],width,measured))
                if item["role"]!="public" and measured["headings"]!=1:
                    failures.append((item["role"],item["lang"],item["route"],width,"heading count"))
                count+=1
        assert not failures,failures
        print(f"PASS: {count} route/language/width layouts (including operator role)")
        for lang in ("fa","en"):
            page.set_viewport_size({"width":390,"height":900})
            page.goto(origin+"/"+find("user",lang,"/profile"))
            assert page.locator("#panel-sidebar [aria-current=page]").count()==1
            page.locator(".skip-main").focus()
            page.keyboard.press("Enter")
            assert page.evaluate("document.activeElement.id")== "main-content"
            menu=page.locator("#menu")
            menu.click()
            assert menu.get_attribute("aria-expanded")=="true"
            assert page.evaluate("document.querySelector('main').inert")
            assert page.evaluate("document.querySelector('.sidebar').contains(document.activeElement)")
            for _ in range(25):
                page.keyboard.press("Tab")
                assert page.evaluate("document.querySelector('.sidebar').contains(document.activeElement)")
            page.keyboard.press("Escape")
            assert menu.get_attribute("aria-expanded")=="false"
            assert page.evaluate("document.activeElement.id")=="menu"
            menu.click()
            page.set_viewport_size({"width":1024,"height":900})
            # Resize delivers the matchMedia change on the next browser task.
            page.wait_for_function("!document.querySelector('main').inert && document.querySelector('#menu').getAttribute('aria-expanded') === 'false'")
            toggle=page.locator("#desktop-sidebar-toggle")
            previous=toggle.get_attribute("aria-label")
            toggle.click()
            assert toggle.get_attribute("aria-label")!=previous
            page.set_viewport_size({"width":320,"height":900})
            page.goto(origin+"/"+find("user",lang,"/subscriptions"))
            comparison=page.locator(".comparison-scroll")
            comparison.focus()
            assert comparison.get_attribute("tabindex")=="0"
            assert comparison.locator("caption").count()==1
            assert comparison.evaluate("(e)=>e.scrollWidth>e.clientWidth")
            page.keyboard.press("ArrowRight" if lang=="en" else "ArrowLeft")
            page.wait_for_timeout(250)
            assert comparison.evaluate("(e)=>Math.abs(e.scrollLeft)>0")
            page.goto(origin+"/"+find("public",lang,"/login"))
            password=page.locator("#password")
            assert password.evaluate("(e)=>e.labels.length===1 && !e.labels[0].querySelector('button')")
            page.locator('[data-reveal="password"]').click()
            assert password.get_attribute("type")=="text"
            page.locator('[data-reveal="password"]').click()
            assert password.get_attribute("type")=="password"
            # Empty form: error remains even after toast dismissal.
            page.locator("form button[type=submit],form .auth-submit").first.click()
            assert page.locator(".dr-field-error:visible").count()>=1
            page.goto(origin+"/"+find("user",lang,"/"))
            page.locator("#overview-updated").wait_for()
            page.wait_for_function("document.querySelector('#overview-updated').textContent.includes("+json.dumps("No data has been received" if lang=="en" else "هنوز داده‌ای دریافت نشده است")+")")
            page.goto(origin+"/"+find("admin",lang,"/"))
            assert page.locator("#overview-live .dr-action").evaluate("(e)=>!!(e.compareDocumentPosition(document.querySelector('#overview-preview-details'))&Node.DOCUMENT_POSITION_FOLLOWING)")
            page.goto(origin+f"/brand-user-destinations-{lang}.html")
            button=page.locator("form[data-review] button.delete").first
            button.click()
            dialog=page.locator("#action-review")
            assert dialog.is_visible()
            assert page.evaluate("document.activeElement.id")=="action-review-cancel"
            page.keyboard.press("Escape")
            assert not dialog.is_visible()
            page.wait_for_function("document.activeElement.matches('form[data-review] button.delete')")
            button.click()
            page.keyboard.press("Enter")
            assert not dialog.is_visible()
            calls=[]
            def blocked(route):
                calls.append(1)
                route.fulfill(status=400,content_type="application/json",body='{"error":"qa","message":"Fixture"}')
            page.route("**/my-stream/destinations/*/delete",blocked)
            button.click()
            page.locator("#action-review-confirm").click()
            page.wait_for_function("!document.querySelector('form[data-review][data-notice-busy]')")
            assert len(calls)==1
            page.unroute("**/my-stream/destinations/*/delete",blocked)
        print("PASS: mobile focus, resize, skip link, comparison keyboard, password labels, persistent errors, initial network failure and action review")
        # Use fixture responses, not a live stream. All displayed state derives from the API.
        page.unroute("**/api/**")
        for lang in ("fa","en"):
            page.set_viewport_size({"width":390,"height":844})
            page.route("**/api/**",lambda r:r.fulfill(status=503,json={}))
            for input_state in ("offline","online","unknown","no_server","subscription_required"):
                page.route("**/api/my-stream/outputs",lambda r:r.fulfill(json={"input_state":input_state,"destinations":{},"quota":{"total":0,"used":0,"remaining":0}}))
                page.goto(origin+"/"+find("user",lang,"/"))
                page.wait_for_function("document.querySelector('#overview-state').dataset.state === "+json.dumps(input_state))
                assert page.locator("#dr-next-action").evaluate("(e)=>e.getBoundingClientRect().bottom<=window.innerHeight-64"),(lang,input_state,"CTA below fold")
                assert page.locator("#overview-state").evaluate("(e)=>e.getBoundingClientRect().bottom<=window.innerHeight")
                assert page.locator(".signal-summary>article").count()==4
                assert page.locator("#signal-route-map").get_attribute("data-input")==input_state
                assert page.locator(".dr-mobile-shortcuts").evaluate("(e)=>e.getBoundingClientRect().bottom<=window.innerHeight+1")
                page.unroute("**/api/my-stream/outputs")
            transitions={"input_state":"subscription_required","pending_order":None,"outputs_limit":0,"outputs_configured":3,"destinations":{},"quota":{"total":0,"used":0,"remaining":0}}
            page.route("**/api/my-stream/outputs",lambda r:r.fulfill(json=transitions))
            page.goto(origin+"/"+find("user",lang,"/"))
            for state,order,href in (("subscription_required",None,"/subscriptions"),("online",None,"/my-stream"),("offline",None,"/guide/"),("online",91,"/card/91"),("no_server",None,"/servers"),("unknown",None,"/my-stream"),("subscription_required",None,"/subscriptions"),("online",None,"/my-stream")):
                transitions.update(input_state=state,pending_order=order,outputs_limit=0 if state=="subscription_required" else 4)
                page.wait_for_function("document.querySelector('#dr-next-action').getAttribute('href') === "+json.dumps(href),timeout=20000)
                page.wait_for_function("document.querySelector('#overview-state').dataset.state === "+json.dumps("open_order" if order else state),timeout=20000)
                page.wait_for_function("document.querySelector('#overview-configured').textContent==='3'")
                assert page.locator("#overview-limit").inner_text()==str(transitions["outputs_limit"])
                if state=="unknown":assert page.locator("#overview-count").inner_text()=="—"
            page.unroute("**/api/my-stream/outputs")
            for online,expected in ((False,"offline"),(True,"online"),(None,"unknown")):
                page.route("**/api/status",lambda r:r.fulfill(json={"online":online,"destinations":{},"preview":None,"fps":None,"kbps":None}))
                page.goto(origin+"/"+find("admin",lang,"/manage/stream"))
                page.wait_for_function("document.querySelector('#live-state').dataset.state === "+json.dumps(expected))
                page.wait_for_function("document.querySelector('#dr-studio').firstElementChild.id === "+json.dumps("dr-studio-preview" if online else "dr-studio-connect"))
                assert page.locator("#ingest-key").get_attribute("type")=="password"
                if online:assert page.locator("#dr-preview-details").evaluate("(e)=>e.open")
                assert page.evaluate("!performance.getEntriesByType('resource').some(e=>e.name.includes('hls.min.js'))")
                page.unroute("**/api/status")
            # Mutable fixture: wait for actual poll cycles, not a forced DOM reorder.
            current={"online":False,"destinations":{},"preview":None,"fps":None,"kbps":None}
            page.route("**/api/status",lambda r:r.fulfill(status=503,json={}) if current.get("fail") else r.fulfill(json=current))
            page.goto(origin+"/"+find("admin",lang,"/manage/stream"))
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline'")
            key=page.locator("#ingest-key");key.focus()
            current["online"]=True
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='online'",timeout=20000)
            assert page.evaluate("document.activeElement.id")== "ingest-key"
            assert page.locator("#dr-studio").evaluate("(e)=>e.firstElementChild.id")=="dr-studio-connect"
            page.locator("#main-content").focus()
            page.wait_for_function("document.querySelector('#dr-studio').firstElementChild.id==='dr-studio-preview'")
            assert key.get_attribute("type")=="password"
            current["fail"]=True
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='error'",timeout=20000)
            current["fail"]=False;current["online"]=False
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline'",timeout=25000)
            page.wait_for_function("document.querySelector('#dr-studio').firstElementChild.id==='dr-studio-connect'")
            page.unroute("**/api/status")
            page.route("**/api/status",lambda r:r.fulfill(json={"online":False,"destinations":{},"preview":None,"fps":None,"kbps":None}))
            # Manual preview interaction is a healthy empty-data case, separate from the failure scenario.
            page.route("**/api/nodes",lambda r:r.fulfill(json={"nodes":[],"summary":{"tx":None,"free":None},"recommended":None,"can_allocate":False,"preferred":None}))
            page.route("**/api/media-usage**",lambda r:r.fulfill(json={"today":"2026-12-10","selected":"2026-12-10","coverage":"2026-12-10","updated":1796904000,"lifetime":{"ingress":0,"egress":0},"days":[{"day":f"2026-12-{i:02}","ingress":None if i<10 else 0,"egress":None if i<10 else 0} for i in range(1,11)]}))
            page.goto(origin+"/"+find("admin",lang,"/"))
            page.wait_for_function("document.querySelector('#overview-state').dataset.state==='offline'")
            assert not page.locator("#overview-preview-details").evaluate("(e)=>e.open")
            assert page.locator("#overview-live .dr-action").evaluate("(e)=>e.getBoundingClientRect().bottom<=window.innerHeight")
            assert page.locator(".dr-notice-stack .dr-notice").count()==0
            page.locator("#overview-preview-details summary").click()
            assert page.locator("#overview-preview-details").evaluate("(e)=>e.open")
            page.unroute("**/api/media-usage**")
            page.unroute("**/api/nodes")
            page.unroute("**/api/status")
            page.unroute("**/api/**")
        print("PASS: priority card above fold at 390px, OBS offline/online/unknown, server unavailable, masked key and studio order")
        browser.close()
    server.shutdown()
if __name__=="__main__":main()
