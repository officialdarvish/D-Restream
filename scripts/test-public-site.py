"""Responsive SSR fixtures, lab-only LCP/CLS/resource payloads and screenshots."""
import csv,gzip,io,json,sys,threading
from PIL import Image
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_head(self):
        path=Path(self.translate_path(self.path))
        if path.is_file() and path.suffix in (".css",".js",".html",".svg"):
            data=gzip.compress(path.read_bytes(),compresslevel=9,mtime=0)
            self.send_response(200)
            self.send_header("Content-Type",{".css":"text/css",".js":"application/javascript",".html":"text/html; charset=utf-8",".svg":"image/svg+xml"}[path.suffix])
            self.send_header("Content-Encoding","gzip")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.end_headers();return io.BytesIO(data)
        return super().send_head()
def main():
    folder,out=map(Path,sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    items=json.loads((folder/"site-manifest.json").read_text())
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    rows=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for item in items:
            for width in (320,390,768,1024,1440):
                context=browser.new_context(viewport={"width":width,"height":844 if width<768 else 900},reduced_motion="reduce")
                page=context.new_page()
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                page.add_init_script("""window.qaMetrics={lcp:null,cls:0,shifts:[]};new PerformanceObserver(l=>{for(const e of l.getEntries())window.qaMetrics.lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput){window.qaMetrics.cls+=e.value;window.qaMetrics.shifts.push({value:e.value,sources:e.sources.map(s=>({tag:s.node?.tagName,cls:typeof s.node?.className==='string'?s.node.className.slice(0,100):'',from:s.previousRect.y,to:s.currentRect.y}))})}}).observe({type:'layout-shift',buffered:true});""")
                page.goto(origin+"/"+item["file"],wait_until="load")
                page.evaluate("document.fonts.ready")
                page.evaluate("Promise.all([...document.images].filter(i=>i.loading!=='lazy').map(i=>i.decode().catch(()=>{})))")
                page.wait_for_timeout(600)
                measured=page.evaluate("""()=>{const nav=performance.getEntriesByType('navigation')[0],r=performance.getEntriesByType('resource');return {overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,h1:document.querySelectorAll('h1').length,requests:r.length+1,encoded_bytes:nav.encodedBodySize+r.reduce((s,x)=>s+x.encodedBodySize,0),js_requests:r.filter(x=>new URL(x.name).pathname.endsWith('.js')).length,lcp_ms:window.qaMetrics.lcp,cls:window.qaMetrics.cls}}""")
                assert measured["overflow"]<=1 and measured["h1"]==1,(item,width,measured)
                levels=page.locator("main :is(h1,h2,h3,h4,h5,h6)").evaluate_all("els=>els.map(e=>Number(e.tagName.slice(1)))")
                assert levels and levels[0]==1 and all(b<=a+1 for a,b in zip(levels,levels[1:])),(item,width,levels)
                assert measured["js_requests"]==(0 if item["name"]=="not-found" else 1),(item,width,measured)
                assert page.evaluate("performance.getEntriesByType('resource').filter(e=>new URL(e.name).pathname.endsWith('.js')).every(e=>new URL(e.name).pathname==='/static/site-nav.js')")
                assert measured["lcp_ms"] is not None,(item,width,measured)
                assert measured["cls"]<=0.1,(item,width,measured,page.evaluate("window.qaMetrics.shifts"))
                assert page.evaluate("""()=>{const lum=s=>{const x=s.trim().replace('#','');const v=[0,2,4].map(i=>parseInt(x.slice(i,i+2),16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return v[0]*.2126+v[1]*.7152+v[2]*.0722};const c=getComputedStyle(document.documentElement);return [['--dr-text','--dr-bg'],['--dr-muted','--dr-surface'],['--dr-on-primary','--dr-primary'],['--dr-link','--dr-raised']].every(([a,b])=>{const x=lum(c.getPropertyValue(a)),y=lum(c.getPropertyValue(b));return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)>=4.5})}"""),"token contrast"
                rows.append(dict(page=item["name"],width=width,**measured))
                if width in (390,1440):
                    page.screenshot(path=str(out/f'{item["name"]}-{width}.png'),full_page=True,animations="disabled")
                if item["name"]!="not-found":
                    page.locator(".site-skip").focus()
                    assert page.locator(".site-skip").evaluate("(e)=>getComputedStyle(e).outlineStyle!=='none'")
                    page.keyboard.press("Enter")
                    assert page.evaluate("document.activeElement.id")== "site-main"
                else:
                    page.locator("main a[href='/']").focus()
                    assert page.locator("main a[href='/']").evaluate("(e)=>getComputedStyle(e).outlineStyle!=='none'")
                if item["name"] in ("home","plans"):
                    if width<=1024:
                        menu=page.locator(".site-mobile-nav summary")
                        assert page.evaluate("""()=>{const r=s=>document.querySelector(s).getBoundingClientRect();return Math.abs(r(".site-brand").top+r(".site-brand").height/2-r(".site-header .dr-action").top-r(".site-header .dr-action").height/2)<=2 && Math.abs(r(".site-header .dr-action").top-r(".site-mobile-nav summary").top)<=2}"""),(width,"single-row header")
                        menu.focus();page.keyboard.press("Enter")
                        assert menu.evaluate("(e)=>e.parentElement.open")
                        page.keyboard.press("Tab")
                        assert page.evaluate("document.activeElement.closest(\".site-mobile-nav\") !== null")
                        page.keyboard.press("Escape")
                        assert not menu.evaluate("(e)=>e.parentElement.open")
                        assert menu.evaluate("(e)=>document.activeElement===e")
                        assert page.locator("#site-mobile-links a:visible").count()==0
                        page.keyboard.press("Tab")
                        assert not page.evaluate("document.activeElement.closest('#site-mobile-links') !== null")
                        menu.focus();page.keyboard.press("Space")
                        assert menu.evaluate("(e)=>e.parentElement.open")
                        page.keyboard.press("Escape")
                        assert not menu.evaluate("(e)=>e.parentElement.open")
                    if item["name"]=="home":
                        assert page.locator(".site-plan .dr-action").count()==4
                        assert "پخش هم‌زمان" in page.locator("h1").inner_text()
                        assert page.locator(".signal-destinations li").count()==5
                        assert page.locator(".signal-route img").count()==6
                        assert page.locator(".signal-route img").evaluate_all("""els=>els.every(e=>e.complete && e.naturalWidth>0 && e.naturalHeight>0 && e.src.endsWith(".png") && e.getBoundingClientRect().width<=e.naturalWidth && e.getBoundingClientRect().height<=e.naturalHeight)""")
                        assert page.evaluate("""()=>getComputedStyle(document.body).fontFamily.includes("Vazirmatn") && document.fonts.check("700 20px Vazirmatn", "پخش") && document.documentElement.dir==="rtl" """)
                        assert page.locator(".site-hero .dr-action").evaluate_all("els=>els.every(e=>e.getBoundingClientRect().height>=44)")
                        assert page.locator(".signal-steps li").count()==3
                        summary=page.locator(".site-faq summary").first
                        summary.focus();page.keyboard.press("Enter")
                        assert summary.evaluate("(e)=>e.parentElement.open")
                if item["name"]=="not-found":
                    assert page.locator("main a[href='/']").count()>=1
                    assert page.locator("meta[name=robots]").get_attribute("content")=="noindex,nofollow"
                if item["name"]=="guest-plan":
                    assert page.locator("main a[href*='plan=gold']").count()==1
                    assert page.locator("meta[name=robots]").get_attribute("content")=="noindex,nofollow"
                if item["name"]=="article":
                    assert page.locator(".site-article-body h2").count()==8
                    assert page.locator(".site-article-body p").count()>=8
                    assert "## " not in page.locator(".site-article-body").inner_text()
                    dates=page.locator(".site-article-meta time")
                    assert dates.count()==1
                    assert dates.evaluate_all("(els)=>els.every(e=>{const r=document.createRange();r.selectNodeContents(e);return r.getClientRects().length>0 && new Set([...r.getClientRects()].map(x=>Math.round(x.top))).size<=2 && getComputedStyle(e).whiteSpace==='nowrap' && e.scrollWidth<=e.clientWidth+1})")
                    print("PASS OBS legacy CRLF headings and dates",width,flush=True)
                if item["name"]=="editor":
                    assert page.locator("form.site-form :is(input:not([type=hidden]),textarea,select)").evaluate_all("(els)=>els.every(e=>e.labels.length>0)")
                if item["name"]=="plans":
                    assert page.locator(".site-plan .dr-action").count()==4
                    gap=page.evaluate("document.querySelector('.site-plan').getBoundingClientRect().top-document.querySelector('.site-plans-intro .site-notice').getBoundingClientRect().bottom")
                    assert 24<=gap<=32,(width,gap)
                    assert page.locator(".site-plan .dr-action").evaluate_all("(els)=>els.every(e=>e.getBoundingClientRect().height>=44)")
                    print("PLANS GAP",width,round(gap,2),flush=True)
                if item["name"]=="guide":
                    for link in page.locator(".site-toc a").all():
                        assert page.locator(link.get_attribute("href")).count()==1
                if item["name"] in ("guide","features"):
                    assert page.locator(".site-setup-diagram").count()==(3 if item["name"]=="guide" else 1)
                    for diagram in page.locator(".site-setup-diagram").all():
                        assert diagram.locator("li").count()==3
                        assert diagram.evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                        assert diagram.locator("li p").evaluate_all("(els)=>els.every(e=>parseFloat(getComputedStyle(e).fontSize)>=14)")
                        if width<=390:assert diagram.locator("ol").evaluate("(e)=>getComputedStyle(e).gridTemplateColumns.split(' ').length===1")
                    for img in page.locator(".site-guide-shot img").all():
                        img.scroll_into_view_if_needed()
                        img.evaluate("(e)=>e.decode()")
                        assert img.evaluate("(e)=>e.complete && e.naturalWidth>0 && e.getBoundingClientRect().width<=innerWidth && e.alt.length>0")
                if item["name"] in ("guide","features","trust") or item["name"].startswith("trust-"):
                    assert page.locator(".site-reading h2").count()>=3
                    assert page.locator(".site-reading p,.site-reading h2").evaluate_all("(els)=>els.every(e=>e.scrollWidth<=e.clientWidth+1)")
                    assert page.locator("html").get_attribute("dir")=="rtl"
                    print("EIGHT PAGE COPY",item["name"],width,"PASS",flush=True)
                context.close()
        # Actual rendered panel crops; fixture-only inputs and no account header.
        for name,selector in (("obs",".restream-panel"),("destinations",".destination-add-surface"),("chat",".pc-add")):
            ctx=browser.new_context(viewport={"width":1100,"height":900},reduced_motion="reduce")
            pg=ctx.new_page()
            pg.route("**/*",lambda r:r.abort() if not r.request.url.startswith(origin+"/") else r.fulfill(json={"input_state":"offline","destinations":{},"quota":{"total":200000000000,"used":0,"remaining":200000000000}}) if "/api/" in r.request.url else r.continue_())
            pg.goto(origin+"/guide-source-"+name+".html",wait_until="load")
            pg.evaluate("document.fonts.ready")
            pg.evaluate("""()=>{for(const e of document.querySelectorAll('input')){e.value='';if(e.id==='cluster-url')e.placeholder='rtmps://example.invalid/live';if(e.id==='cluster-key')e.placeholder='••••••••'} }""")
            crop=pg.locator(selector).first.screenshot(animations="disabled")
            with Image.open(io.BytesIO(crop)) as original:
                image=original.convert("RGB")
                image.thumbnail((760,1000),Image.Resampling.LANCZOS)
                file=out/("guide-"+name+".webp")
                image.save(file,format="WEBP",quality=82,method=4)
                print('GUIDE_ASSET',name,image.size,flush=True)
            ctx.close()
        for name in ("domain-normal","domain-preview"):
            file=folder/(name+".html")
            if not file.exists():continue
            for width in (320,390,768,1024,1440):
                ctx=browser.new_context(viewport={"width":width,"height":900},reduced_motion="reduce")
                pg=ctx.new_page()
                pg.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                pg.goto(origin+"/"+file.name,wait_until="load")
                pg.evaluate("document.fonts.ready")
                assert pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")<=1,(name,width)
                assert pg.locator(".domain-review input:not([type=hidden]),.domain-review select").evaluate_all("(els)=>els.every(e=>e.labels.length>0)")
                if width in (390,1440):pg.screenshot(path=str(out/f"{name}-{width}.png"),full_page=True,animations="disabled")
                ctx.close()
        if (folder/"miniapp.html").exists():
            data=json.loads((folder/"miniapp-data.json").read_text())
            sdk="window.Telegram={WebApp:{initData:'synthetic-fixture-not-real',contentSafeAreaInset:{bottom:28},ready(){},close(){},BackButton:{onClick(fn){window.fixtureBack=fn},show(){},hide(){}}}};"
            for width in (320,390,768,1024,1440):
                ctx=browser.new_context(viewport={"width":width,"height":844},reduced_motion="reduce")
                pg=ctx.new_page()
                def route(r):
                    if r.request.url=="https://telegram.org/js/telegram-web-app.js":r.fulfill(body=sdk,content_type="application/javascript")
                    elif r.request.url.endswith("/api/telegram/miniapp/overview"):r.fulfill(json=data)
                    elif r.request.url.startswith(origin+"/"):r.continue_()
                    else:r.abort()
                pg.route("**/*",route)
                pg.goto(origin+"/miniapp.html",wait_until="load")
                pg.locator("#mini-overview").wait_for(state="visible")
                assert pg.locator(".mini-islands>[data-view]").count()==5
                assert pg.evaluate("parseFloat(getComputedStyle(document.documentElement).scrollPaddingBlockEnd)")>=106
                assert pg.locator(".mini-island-circle").evaluate_all("(els)=>els.every(e=>Math.abs(e.clientWidth-e.clientHeight)<=1&&e.clientWidth>=42&&getComputedStyle(e).borderRadius==='50%')")
                for view in ("home","plans","usage","orders","support"):
                    pg.locator('[data-view="'+view+'"]').click()
                    assert pg.locator('[data-panel="'+view+'"]').is_visible()
                    assert pg.locator(".mini-island[aria-current=page]").count()==1
                    assert pg.locator("[data-panel]:visible").count()==1
                    if view=="usage":
                        assert "حجم مصرف‌شده سهمیه پایه" in pg.locator("#mini-quota").inner_text()
                        assert "47 GB" in pg.locator("#mini-quota").inner_text()
                        assert "داده موجود نیست" in pg.locator("#mini-days").inner_text()
                        pg.locator('[data-volume="packages"]').click()
                        assert pg.locator('[data-volume-panel="packages"]').is_visible()
                        assert pg.locator('[data-volume-panel="usage"]').is_hidden()
                        if width in (390,1440):pg.screenshot(path=str(out/f"miniapp-packages-{width}.png"),full_page=True,animations="disabled")
                        pg.locator('[data-volume="usage"]').click()
                    if view=="orders":
                        assert "ثبت شده؛ تأیید جداگانه است" in pg.locator("#mini-orders").inner_text()
                        assert "در انتظار بررسی" in pg.locator("#mini-orders").inner_text()
                    assert pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")<=1,(view,width)
                    assert pg.locator(".mini-islands").evaluate("(e)=>innerHeight-e.getBoundingClientRect().bottom>=28")
                    assert pg.locator(".mini-island-label").evaluate_all("(els)=>els.every(e=>e.scrollWidth<=e.clientWidth+1&&e.getBoundingClientRect().width<=e.parentElement.getBoundingClientRect().width+1)")
                    pg.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
                    assert pg.locator(".mini-footer").evaluate("(e)=>e.getBoundingClientRect().bottom<=document.querySelector('.mini-islands').getBoundingClientRect().top+1")
                    pg.evaluate("window.scrollTo(0,0)")
                    if width in (390,1440):pg.screenshot(path=str(out/f"miniapp-{view}-{width}.png"),full_page=True,animations="disabled")
                assert pg.locator(".mini-link").get_attribute("href")=="https://t.me/itsme_Darvish"
                pg.evaluate("window.fixtureBack()")
                assert pg.locator('[data-panel="home"]').is_visible()
                assert pg.locator("#mini-plan dd bdi").last.inner_text()=="0 / 2"
                # Keep the actual long usage view, scroll, and focused control
                # while a refresh is pending, on network failure and recovery.
                pg.locator('[data-go="usage"]').click()
                assert pg.evaluate("document.activeElement.closest('[data-volume-panel=usage]') !== null")
                pg.evaluate("window.scrollTo(0,800)")
                y=pg.evaluate("window.scrollY")
                assert y>0
                pg.locator('[data-view="usage"]').focus()
                pg.evaluate("document.getElementById('mini-retry').click()")
                pg.wait_for_function("document.querySelector('#mini-retry').getAttribute('aria-disabled')===null")
                assert pg.locator('[data-panel="usage"]').is_visible()
                assert abs(pg.evaluate("window.scrollY")-y)<=2,(width,y,pg.evaluate("window.scrollY"))
                assert pg.evaluate("document.activeElement.dataset.view")== "usage"
                pg.route("**/api/telegram/miniapp/overview",lambda r:r.fulfill(status=503,json={"error":"unavailable"}))
                pg.evaluate("document.getElementById('mini-retry').click()")
                pg.wait_for_function("document.querySelector('#mini-status').textContent.includes('به‌روز نیست')")
                assert pg.locator("#mini-overview").is_visible()
                assert pg.locator("#mini-last-received").inner_text()
                assert pg.locator(".mini-islands").is_visible()
                assert abs(pg.evaluate("window.scrollY")-y)<=2
                pg.locator('[data-volume="packages"]').click()
                pg.evaluate("document.getElementById('mini-retry').click()")
                pg.wait_for_function("document.querySelector('#mini-retry').getAttribute('aria-disabled')===null")
                assert pg.locator('[data-volume-panel="packages"]').is_visible()
                pg.evaluate("window.fixtureBack()")
                assert pg.locator('[data-volume-panel="usage"]').is_visible()
                pg.evaluate("window.fixtureBack()")
                assert pg.locator('[data-panel="home"]').is_visible()
                empty=dict(data,orders=[],tickets=[],packages=[],scoped=[])
                pg.route("**/api/telegram/miniapp/overview",lambda r:r.fulfill(json=empty))
                pg.locator("#mini-retry").click()
                pg.wait_for_function("document.querySelector('#mini-retry').getAttribute('aria-disabled')===null && document.querySelector('#mini-status').textContent.includes('دریافت شد')")
                pg.locator('[data-view="orders"]').click()
                assert "سفارشی ثبت نشده" in pg.locator("#mini-orders").inner_text()
                pg.locator('[data-view="support"]').click()
                assert "تیکتی ثبت نشده" in pg.locator("#mini-tickets").inner_text()
                pg.route("**/api/telegram/miniapp/overview",lambda r:r.fulfill(status=403,json={"error":"account_not_linked"}))
                pg.locator("#mini-retry").click()
                pg.wait_for_function("document.querySelector('#mini-status').textContent.includes('متصل نیست')")
                assert pg.locator("#mini-overview").is_hidden()
                assert pg.locator("#mini-orders").inner_text()==""
                pg.route("**/api/telegram/miniapp/overview",lambda r:r.fulfill(status=401,json={"error":"invalid_session"}))
                pg.reload()
                pg.wait_for_function("document.querySelector('#mini-status').textContent.includes('منقضی')")
                assert pg.locator("#mini-overview").is_hidden()
                ctx.close()
 
            print("PASS Mini App five Islands tabs and nested packages, five widths, synthetic SDK and real fixture snapshot; not native Telegram",flush=True)
        browser.close()
    with (out/"lab-metrics.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.DictWriter(file,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print("PASS public-site layouts",len(rows),"screenshots and cold-context local lab measurements; not Lighthouse or RUM",flush=True)
    for row in rows:
        if row["page"] in ("home","plans","blog","article") and row["width"] in (390,1440):print("SITE LAB",json.dumps(row),flush=True)
    server.shutdown()
if __name__=="__main__":main()
