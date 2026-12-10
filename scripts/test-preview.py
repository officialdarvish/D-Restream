"""Synthetic local HLS fixture; no real OBS, accounts or network endpoints."""
import sys,json,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
    extensions_map={**SimpleHTTPRequestHandler.extensions_map,".m3u8":"application/vnd.apple.mpegurl",".ts":"video/mp2t"}
def main():
    folder=Path(sys.argv[1])
    items=json.loads((folder/"audit-manifest.json").read_text())
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for lang in ("fa","en"):
            page=browser.new_page(viewport={"width":390,"height":844})
            filename=next(x["file"] for x in items if x["role"]=="admin" and x["lang"]==lang and x["route"]=="/manage/stream")
            state={"online":False,"preview":None,"destinations":{},"fps":None,"kbps":None}
            page.route("**/api/status",lambda r:r.fulfill(json=state))
            page.goto(origin+"/"+filename)
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline'")
            assert not page.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('hls.min.js'))")
            state.update(online=True,preview="/qa-media/test.m3u8")
            page.wait_for_function("document.querySelector('#preview').readyState>=2 && document.querySelector('#preview').currentTime>0.15",timeout=30000)
            assert page.evaluate("performance.getEntriesByType('resource').filter(e=>e.name.includes('hls.min.js')).length===1")
            state.update(online=False,preview=None)
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline' && !document.querySelector('#preview').getAttribute('src')",timeout=20000)
            state.update(online=True,preview="/qa-media/test.m3u8")
            page.wait_for_function("document.querySelector('#preview').readyState>=2 && document.querySelector('#preview').currentTime>0.15",timeout=30000)
            assert page.evaluate("performance.getEntriesByType('resource').filter(e=>e.name.includes('hls.min.js')).length===1")
            assert page.locator("#ingest-key").get_attribute("type")=="password"
            page.close()
            # Simulate the native capability branch, not an actual Safari browser.
            native=browser.new_page()
            native.add_init_script("""Object.defineProperty(HTMLMediaElement.prototype,'canPlayType',{value:function(t){return t==='application/vnd.apple.mpegurl'?'probably':''}});HTMLMediaElement.prototype.play=function(){return Promise.resolve()};""")
            native.route("**/api/status",lambda r:r.fulfill(json=state))
            native.route("**/qa-media/**",lambda r:r.fulfill(status=200,body="#EXTM3U"))
            native.goto(origin+"/"+filename)
            native.wait_for_function("document.querySelector('#preview').getAttribute('src')==='/qa-media/test.m3u8'")
            assert not native.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('hls.min.js'))")
            native.close()
        browser.close()
    server.shutdown()
    print("PASS: actual local Chromium HLS playback, reconnect, single deferred library request; native HLS capability branch simulated (not real Safari)")
if __name__=="__main__":main()
