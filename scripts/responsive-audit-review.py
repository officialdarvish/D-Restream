"""Same-size old/new screenshots from disposable production-template fixtures."""
import csv,json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def main():
    before,after,out=map(Path,sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for version,folder in (("before",before),("after",after)):
            manifest=json.loads((folder/"audit-manifest.json").read_text())
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            origin=f"http://127.0.0.1:{server.server_port}"
            data=json.loads((folder/"miniapp-data.json").read_text())
            for lang in ("fa","en"):
                for mode in ("login","register"):
                    file=next(m["file"] for m in manifest if m["role"]=="public" and m["lang"]==lang and m["route"]=="/"+mode)
                    for width in (320,390,768,850,851,1024,1100,1101,1440):
                        pg=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce")
                        pg.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                        pg.goto(origin+"/"+file);pg.evaluate("document.fonts.ready")
                        metrics=pg.evaluate("""()=>{const q=s=>document.querySelector(s),r=e=>e.getBoundingClientRect(),c=e=>getComputedStyle(e),lum=v=>{const a=v.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return a[0]*.2126+a[1]*.7152+a[2]*.0722},ratio=(a,b)=>{const x=lum(a),y=lum(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05)},tab=q('.auth-tabs a.active'),other=q('.auth-tabs a:not(.active)'),nav=q('.auth-tabs'),active=ratio(c(tab).color,c(tab).backgroundColor),inactive=ratio(c(other).color,c(nav).backgroundColor);return {active:active,inactive:inactive,submit_y:Math.round(r(q('.auth-submit')).top+scrollY),reveal:Math.min(...[...document.querySelectorAll('.reveal')].map(e=>Math.min(r(e).height,r(e).width))),language:Math.min(...[...document.querySelectorAll('.language-switch a')].map(e=>Math.min(r(e).height,r(e).width))),overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,hero_top:Math.round(r(q('.auth-hero')).top),form_top:Math.round(r(q('.auth-card')).top)}}""")
                        records.append(dict(version=version,page=mode,lang=lang,width=width,**metrics))
                        if version=="after":
                            assert metrics["active"]>=4.5 and metrics["inactive"]>=4.5,(lang,mode,width,metrics)
                            assert metrics["reveal"]>=44 and metrics["language"]>=44,(lang,mode,width,metrics)
                            assert metrics["overflow"]<=1,(lang,mode,width,metrics)
                            if width>=851:assert abs(metrics["hero_top"]-metrics["form_top"])<=2,(lang,mode,width,metrics)
                        if width in (390,1440):pg.screenshot(path=str(out/f"{mode}-{lang}-{width}-{version}.png"),full_page=True,animations="disabled")
                        if version=="after" and mode=="register":
                            strength=pg.locator("#password-strength-label")
                            assert strength.evaluate("(e)=>getComputedStyle(e).color")== "rgb(67, 86, 120)"
                        pg.close()
                if version=="after":
                    pg=browser.new_page(viewport={"width":390,"height":900})
                    pg.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                    pg.goto(origin+"/audit-plan-register-"+lang+".html")
                    assert pg.locator(".auth-form").get_attribute("action").find("plan=gold")>=0
                    pg.locator(".auth-tabs a:not(.active)").click()
                    assert pg.locator(".auth-form").get_attribute("data-mode")=="login"
                    assert "plan=gold" in pg.locator(".auth-form").get_attribute("action")
                    pg.locator(".auth-tabs a:not(.active)").click()
                    assert pg.locator(".auth-form").get_attribute("data-mode")=="register"
                    assert "plan=gold" in pg.locator(".auth-form").get_attribute("action")
                    pg.close()
            # Identical representative account data; no real OBS or Telegram.
            for width in (390,1440):
                for name,file in (("dashboard","brand-user-home-fa.html"),("islands","miniapp.html")):
                    pg=browser.new_page(viewport={"width":width,"height":844},reduced_motion="reduce")
                    def route(r):
                        if r.request.url=="https://telegram.org/js/telegram-web-app.js":return r.fulfill(body="window.Telegram={WebApp:{initData:'fixture',ready(){},BackButton:{onClick(){},show(){},hide(){}}}}",content_type="application/javascript")
                        if not r.request.url.startswith(origin+"/"):return r.abort()
                        if "/api/telegram/miniapp/overview" in r.request.url:return r.fulfill(json=data)
                        if "/api/my-stream/outputs" in r.request.url:return r.fulfill(json={"input_state":"offline","pending_order":None,"outputs_limit":5,"outputs_configured":5,"destinations":{str(i):{"state":"waiting","fps":None,"kbps":None} for i in range(1,6)},"quota":{"total":350000000000,"used":47000000000,"remaining":303000000000}})
                        if "/api/nodes" in r.request.url:return r.fulfill(json={"nodes":[],"summary":{"tx":None,"free":None},"recommended":None,"can_allocate":False,"preferred":None})
                        if "/api/media-usage" in r.request.url:return r.fulfill(json={"today":"2026-12-11","selected":"2026-12-11","coverage":"2026-12-02","updated":1796990400,"last_recorded_day":"2026-12-11","lifetime":{"ingress":47000000000,"egress":4000000000},"days":[{"day":"2026-12-11","ingress":47000000000,"egress":4000000000}]})
                        if "/api/" in r.request.url:return r.fulfill(status=503,json={})
                        return r.continue_()
                    pg.route("**/*",route);pg.goto(origin+"/"+file);pg.evaluate("document.fonts.ready")
                    if name=="dashboard":pg.wait_for_function("document.querySelector('#overview-state').dataset.state==='offline'")
                    else:
                        pg.locator("#mini-overview").wait_for(state="visible")
                        pg.locator('[data-view="usage"]').click()
                        pg.evaluate("window.scrollTo(0,800)")
                        start=pg.evaluate("scrollY")
                        pg.evaluate("document.querySelector('#mini-retry').click()")
                        pg.wait_for_function("document.querySelector('#mini-status').textContent.includes('اطلاعات حساب دریافت شد')")
                        finish=pg.evaluate("scrollY")
                        if version=="after":assert abs(start-finish)<=2,(width,start,finish)
                        records.append(dict(version=version,page=name,lang="fa",width=width,scroll_before=start,scroll_after=finish))
                    pg.screenshot(path=str(out/f"{name}-{width}-{version}.png"),animations="disabled")
                    pg.close()
            server.shutdown()
        browser.close()
    keys=sorted({k for r in records for k in r})
    with (out/"metrics.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(records)
    for lang in ("fa","en"):
        b,a=[next(r for r in records if r["version"]==v and r["page"]=="register" and r["lang"]==lang and r["width"]==390) for v in ("before","after")]
        print("REGISTER 390",lang,b["submit_y"],"->",a["submit_y"],"contrast",b["active"],"->",a["active"],flush=True)
        assert a["submit_y"]<b["submit_y"],(lang,b,a)
    print("PASS auth contrast and geometry, refresh scroll and matched screenshots; synthetic fixtures only",flush=True)
if __name__=="__main__":main()
