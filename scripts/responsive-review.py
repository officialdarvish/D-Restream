"""Real rendered before/after fixtures, no live customer or Telegram traffic."""
import json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
CONTRAST="""e=>{const lum=s=>{const v=s.match(/[\\d.]+/g).slice(0,3).map(Number).map(x=>x/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return v[0]*.2126+v[1]*.7152+v[2]*.0722};const c=getComputedStyle(e),x=lum(c.color),y=lum(c.backgroundColor);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)}"""
def main():
    before,after,out=map(Path,sys.argv[1:]);out.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for version,folder in (("before",before),("after",after)):
            manifest=json.loads((folder/"audit-manifest.json").read_text())
            site=json.loads((folder/"site-manifest.json").read_text())
            data=json.loads((folder/"miniapp-data.json").read_text())
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            origin=f"http://127.0.0.1:{server.server_port}"
            def file(role,lang,route):
                return next(m["file"] for m in manifest if (m["role"],m["lang"],m["route"])==(role,lang,route))
            for width in (320,390,768,1024,1440):
                for lang in ("fa","en"):
                    page=browser.new_page(viewport={"width":width,"height":844 if width<768 else 900},reduced_motion="reduce")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                    page.goto(origin+"/"+file("public",lang,"/register"),wait_until="load")
                    page.evaluate("document.fonts.ready")
                    tab=page.locator(".auth-tabs a.active")
                    ratio=round(tab.evaluate(CONTRAST),3)
                    submit=page.locator(".auth-card .auth-submit").evaluate("(e)=>Math.round(e.getBoundingClientRect().top+scrollY)")
                    reveal=page.locator(".auth-card .reveal").first.evaluate("(e)=>e.getBoundingClientRect().height")
                    language=page.locator(".language-switch a").first.evaluate("(e)=>e.getBoundingClientRect().height")
                    row=dict(version=version,view="register",lang=lang,width=width,contrast=ratio,submit_y=submit,reveal=reveal,language=language)
                    records.append(row);print("MEASURE",json.dumps(row),flush=True)
                    if version=="after":assert ratio>=4.5 and reveal>=43.5 and language>=43.5,row
                    if width in (390,1440):page.screenshot(path=str(out/f"register-{lang}-{width}-{version}.png"),full_page=True,animations="disabled")
                    if width==390 and version=="after":
                        old=next(r for r in records if r["version"]=="before" and r["view"]=="register" and r["lang"]==lang and r["width"]==width)
                        assert submit<old["submit_y"],(old,row)
                    page.close()
                for name,filename in (("home",next(x["file"] for x in site if x["name"]=="home")),("dashboard",file("user","fa","/"))):
                    page=browser.new_page(viewport={"width":width,"height":844 if width<768 else 900},reduced_motion="reduce")
                    def route(r):
                        if not r.request.url.startswith(origin+"/"):return r.abort()
                        if "/api/my-stream/outputs" in r.request.url:return r.fulfill(json={"input_state":"offline","destinations":{},"quota":{"total":200000000000,"used":47000000000,"remaining":153000000000},"overview":{"pending_order":None,"outputs_limit":4,"outputs_saved":3}})
                        if "/api/" in r.request.url:return r.fulfill(status=503,json={})
                        return r.continue_()
                    page.route("**/*",route);page.goto(origin+"/"+filename);page.evaluate("document.fonts.ready")
                    if name=="dashboard":
                        page.wait_for_function("document.querySelector('#overview-state').dataset.state==='offline'")
                        href=page.locator("#dr-next-action").get_attribute("href")
                        records.append(dict(version=version,view=name,width=width,href=href))
                        if version=="after":assert href=="/guide/"
                    if width in (390,1440):page.screenshot(path=str(out/f"{name}-{width}-{version}.png"),full_page=True,animations="disabled")
                    page.close()
                page=browser.new_page(viewport={"width":width,"height":844},reduced_motion="reduce")
                def telegram(r):
                    if r.request.url=="https://telegram.org/js/telegram-web-app.js":return r.fulfill(content_type="application/javascript",body="window.Telegram={WebApp:{initData:'fixture',contentSafeAreaInset:{bottom:28},ready(){},BackButton:{onClick(){},show(){},hide(){}}}}")
                    if "/api/telegram/miniapp/overview" in r.request.url:return r.fulfill(json=data)
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    return r.abort()
                page.route("**/*",telegram);page.goto(origin+"/miniapp.html")
                page.locator("#mini-overview").wait_for(state="visible")
                page.locator('[data-view="usage"]').click();page.evaluate("window.scrollTo(0,800)")
                initial=page.evaluate("window.scrollY")
                if width in (390,1440):page.screenshot(path=str(out/f"islands-scrolled-{width}-{version}.png"),animations="disabled")
                page.evaluate("document.querySelector('#mini-retry').click()")
                page.wait_for_function("document.querySelector('#mini-status').textContent.includes('دریافت شد')")
                final=page.evaluate("window.scrollY")
                row=dict(version=version,view="islands",width=width,initial_y=initial,final_y=final)
                records.append(row);print("MEASURE",json.dumps(row),flush=True)
                if version=="after":assert abs(initial-final)<=2 and initial>0,row
                if width in (390,1440):page.screenshot(path=str(out/f"islands-refreshed-{width}-{version}.png"),animations="disabled")
                page.close()
            server.shutdown()
        browser.close()
    (out/"measurements.json").write_text(json.dumps(records,ensure_ascii=False,indent=2))
    print("PASS responsive before/after contrast, registration CTA position, dashboard and Islands refresh")
if __name__=="__main__":main()
