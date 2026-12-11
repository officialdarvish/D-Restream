"""Sanitized actual template before/after, synthetic input, real browser; no live Telegram."""
import json,sys,threading
from datetime import date,timedelta
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def main():
    before,after,out=map(Path,sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for version,folder in (("before",before),("after",after)):
            manifest=json.loads((folder/"audit-manifest.json").read_text())
            site=json.loads((folder/"site-manifest.json").read_text())
            home=next(m["file"] for m in site if m["name"]=="home")
            login=next(m["file"] for m in manifest if m["role"]=="public" and m["lang"]=="fa" and m["route"]=="/login")
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            origin=f"http://127.0.0.1:{server.server_port}"
            for width in (320,390,768,1024,1440):
                for name,file in (("home",home),("login",login),("panel-offline","brand-user-home-fa.html"),("panel-online","brand-user-home-fa.html")):
                    page=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce")
                    def response(r):
                        if not r.request.url.startswith(origin+"/"):return r.abort()
                        if "/api/my-stream/outputs" in r.request.url:
                            is_online=name.endswith("-online")
                            return r.fulfill(json={"input_state":"online" if is_online else "offline","destinations":{"1":{"state":"sending" if is_online else "waiting","kbps":1200,"fps":60},"2":{"state":"retrying" if is_online else "waiting","kbps":None,"fps":None}},"quota":{"total":350000000000,"used":197000000000,"remaining":153000000000}})
                        if "/api/media-usage" in r.request.url:
                            q=parse_qs(urlsplit(r.request.url).query)
                            count=int(q.get("range",["10"])[0])
                            end=date(2026,12,10)
                            days=[{"day":(end-timedelta(days=count-1-i)).isoformat(),"ingress":None if i%5==0 else (i+1)*200000000,"egress":None if i%4==0 else (i+1)*130000000} for i in range(count)]
                            return r.fulfill(json={"today":str(end),"selected":str(end),"coverage":"2026-11-01","updated":1796904000,"last_recorded_day":str(end),"lifetime":{"ingress":47000000000,"egress":30000000000},"days":days})
                        if "/api/nodes" in r.request.url:return r.fulfill(json={"nodes":[],"summary":{"tx":None,"free":None},"recommended":None,"can_allocate":False,"preferred":None})
                        if "/api/" in r.request.url:return r.fulfill(status=503,json={})
                        return r.continue_()
                    page.route("**/*",response)
                    page.goto(origin+"/"+file,wait_until="load")
                    page.evaluate("document.fonts.ready")
                    page.evaluate("Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))")
                    if name.startswith("panel"):
                        page.wait_for_function("document.querySelector('#overview-state').dataset.state === "+json.dumps("online" if name.endswith("-online") else "offline"))
                        page.wait_for_function("document.querySelectorAll('#usage-bars .usage-group').length>0")
                        if version=="after":
                            assert page.locator(".signal-summary>article").count()==4
                            assert page.locator("#signal-quota-total").inner_text()=="350"
                            assert page.locator("#signal-route-map").get_attribute("data-input")==("online" if name.endswith("-online") else "offline")
                            assert page.locator("#usage-bars .usage-group").count()==7
                            page.locator('[data-usage-range="30"]').click()
                            page.wait_for_function("document.querySelectorAll('#usage-bars .usage-group').length===30")
                            assert page.locator('[data-usage-range="30"]').get_attribute("aria-pressed")=="true"
                            page.locator('[data-usage-range="7"]').click()
                            page.wait_for_function("document.querySelectorAll('#usage-bars .usage-group').length===7")
                            page.evaluate("window.scrollTo(0,0)")
                            if name.endswith("-online"):
                                assert page.locator("#overview-count").inner_text()=="1"
                                assert page.locator('[data-signal-output="1"] .dr-status').get_attribute("data-state")=="sending"
                                assert page.locator('[data-signal-output="2"] .dr-status').get_attribute("data-state")=="retrying"
                    if version=="after" and name=="home":
                        assert page.locator(".public-site").evaluate("(el)=>getComputedStyle(el).backgroundColor")=="rgb(8, 17, 36)"
                        assert page.locator(".site-hero .dr-action:not(.secondary)").first.evaluate("(el)=>getComputedStyle(el).backgroundColor")=="rgb(36, 92, 234)"
                    assert page.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")<=1,(version,name,width)
                    if width in (390,1440):
                        page.screenshot(path=str(out/f"{name}-{width}-{version}.png"),full_page=True,animations="disabled")
                    page.close()
            server.shutdown()
        browser.close()
    print("PASS before/after public, login, dashboard online/offline and explicit 7/30 day range at five widths; all account and stream values are disposable fixture data")
if __name__=="__main__":main()
