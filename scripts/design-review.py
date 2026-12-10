"""Comparable local fixture screenshots and actual gzip payload bytes delivered to Chromium.
No external requests, production session, credentials or payment actions.
"""
import csv,gzip,io,json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_head(self):
        path=Path(self.translate_path(self.path))
        if path.is_file() and path.suffix in (".css",".js"):
            payload=gzip.compress(path.read_bytes(),compresslevel=9,mtime=0)
            self.send_response(200)
            self.send_header("Content-Type","text/css" if path.suffix==".css" else "application/javascript")
            self.send_header("Content-Encoding","gzip")
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            return io.BytesIO(payload)
        return super().send_head()
def main():
    before,after,out=map(Path,sys.argv[1:])
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    views=[("user","/","dashboard"),("admin","/manage/stream","studio"),("owner","/","admin-dashboard"),("user","/subscriptions","plans"),("user","/my-destinations","destinations"),("public","/login","login"),("owner","/admin/traffic","traffic-admin"),("user","/transactions","transactions")]
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for label,folder in (("before",before),("after",after)):
            manifest=json.loads((folder/"audit-manifest.json").read_text())
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            origin=f"http://127.0.0.1:{server.server_port}"
            for role,route,name in views:
                for lang in ("fa","en"):
                    item=next(m for m in manifest if (m["role"],m["lang"],m["route"])==(role,lang,route))
                    for width,height in ((390,844),(1440,900)):
                        context=browser.new_context(viewport={"width":width,"height":height},reduced_motion="reduce")
                        page=context.new_page()
                        def response(r):
                            if not r.request.url.startswith(origin+"/"):return r.abort()
                            if "/api/status" in r.request.url:return r.fulfill(json={"online":False,"destinations":{},"preview":None,"fps":None,"kbps":None})
                            if "/api/my-stream/outputs" in r.request.url:return r.fulfill(json={"input_state":"subscription_required","destinations":{},"quota":{"total":0,"used":0,"remaining":0}})
                            if "/api/nodes" in r.request.url:return r.fulfill(json={"nodes":[],"summary":{"tx":None,"free":None},"recommended":None,"can_allocate":False,"preferred":None})
                            if "/api/media-usage" in r.request.url:return r.fulfill(json={"today":"2026-12-10","selected":"2026-12-10","coverage":"2026-12-10","updated":1796904000,"lifetime":{"ingress":0,"egress":0},"days":[{"day":f"2026-12-{i:02}","ingress":None if i<10 else 0,"egress":None if i<10 else 0} for i in range(1,11)]})
                            if "/api/" in r.request.url:return r.fulfill(status=503,json={})
                            return r.continue_()
                        page.route("**/*",response)
                        page.goto(origin+"/"+item["file"],wait_until="load")
                        page.evaluate("document.fonts.ready")
                        page.evaluate("Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))")
                        page.wait_for_timeout(500)
                        # Scrubbed connection inputs remain empty; neutral placeholders denote redacted fixture values.
                        page.evaluate("""()=>{for(const id of [\'ingest-url\',\'cluster-url\']){const e=document.getElementById(id);if(e)e.placeholder=\'rtmps://…\'}for(const id of [\'ingest-key\',\'cluster-key\']){const e=document.getElementById(id);if(e)e.placeholder=\'••••••••\'}}""")
                        assert page.locator(".dr-notice-stack .dr-notice").count()==0,(label,name,lang,width,"unexpected error in healthy fixture")
                        # No raw HTML, account values or URL lists are published.
                        metrics=page.evaluate("""()=>{const out={css:0,js:0,css_requests:0,js_requests:0};for(const e of performance.getEntriesByType('resource')){const p=new URL(e.name).pathname;const type=p.endsWith('.css')?'css':p.endsWith('.js')?'js':null;if(type){out[type]+=e.encodedBodySize;out[type+'_requests']++;}}return out}""")
                        records.append(dict(version=label,page=name,language=lang,width=width,**metrics))
                        if name in ("dashboard","studio","admin-dashboard","plans"):
                            page.screenshot(path=str(out/f"{name}-{lang}-{width}-{label}.png"),animations="disabled")
                        context.close()
            server.shutdown()
        browser.close()
    with (out/"transfer.csv").open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
    pairs={}
    for row in records:
        key=(row["page"],row["language"],row["width"])
        pairs.setdefault(key,{})[row["version"]]=row
    for (name,lang,width),pair in pairs.items():
        b,a=pair["before"],pair["after"]
        print(f"TRANSFER {name} {lang} {width}: CSS {b['css']} -> {a['css']} bytes; JS {b['js']} -> {a['js']} bytes; CSS requests {b['css_requests']} -> {a['css_requests']}; JS requests {b['js_requests']} -> {a['js_requests']}")
if __name__=="__main__":main()
