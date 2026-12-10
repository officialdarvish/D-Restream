"""Synthetic local HLS fixture; no real OBS, accounts or network endpoints."""
import sys,json,threading,re
from urllib.parse import urlsplit
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,fmt,*args):
        path=urlsplit(self.path).path
        if path.startswith("/qa-media/") or path=="/static/hls.min.js":
            print("HTTP",path,fmt%args,flush=True)
    extensions_map={**SimpleHTTPRequestHandler.extensions_map,".m3u8":"application/vnd.apple.mpegurl",".ts":"video/mp2t"}
def main():
    folder=Path(sys.argv[1])
    items=json.loads((folder/"audit-manifest.json").read_text())
    playlist=(folder/"qa-media/test.m3u8").read_text()
    print("FIXTURE PLAYLIST:\n"+playlist,flush=True)
    for name in playlist.splitlines():
        if not name or name.startswith("#"):continue
        assert re.fullmatch(r"seg\d+\.ts",name), "unexpected fixture segment path"
        segment=folder/"qa-media"/name
        print("FIXTURE SEGMENT",name,segment.stat().st_size,flush=True)
        assert segment.stat().st_size>0
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(folder)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for lang in ("fa","en"):
            page=browser.new_page(viewport={"width":390,"height":844})
            page.on("response",lambda r:print("RESPONSE",urlsplit(r.url).path,r.status,r.headers.get("content-type"),r.headers.get("content-length"),flush=True) if urlsplit(r.url).path.startswith("/qa-media/") or urlsplit(r.url).path=="/static/hls.min.js" else None)
            page.on("requestfailed",lambda r:print("REQUEST FAILED",urlsplit(r.url).path,r.failure,flush=True) if urlsplit(r.url).path.startswith("/qa-media/") or urlsplit(r.url).path=="/static/hls.min.js" else None)
            page.on("console",lambda m:print("PLAYER",m.text,flush=True) if m.text.startswith("QA-HLS ") else None)
            page.on("pageerror",lambda e:print("PAGE ERROR",str(e).splitlines()[0][:240],flush=True))
            page.add_init_script("""(() => {
              const log=(kind,data)=>console.log('QA-HLS '+kind+' '+JSON.stringify(data));
              let ctor;
              Object.defineProperty(window,'Hls',{configurable:true,get(){return ctor},set(value){
                if(typeof value!=='function'){ctor=value;return}
                log('capabilities',{supported:value.isSupported(),native:document.createElement('video').canPlayType('application/vnd.apple.mpegurl'),avc:MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"')});
                ctor=new Proxy(value,{construct(target,args){const h=Reflect.construct(target,args);
                  for(const k of ['MEDIA_ATTACHED','MANIFEST_PARSED','LEVEL_LOADED','FRAG_LOADED','ERROR'])h.on(target.Events[k],(_,d)=>log(k,{type:d?.type,details:d?.details,fatal:d?.fatal,reason:d?.reason,code:d?.error?.code,message:d?.error?.message,tracks:d?.levels?.map(l=>({codec:l.videoCodec})),seq:d?.frag?.sn,status:d?.response?.code}));
                  return h;}});
              }});
              const play=HTMLMediaElement.prototype.play;
              HTMLMediaElement.prototype.play=function(){const p=play.call(this);p?.catch(e=>log('play rejected',{name:e.name,message:e.message}));return p};
              for(const name of ['loadstart','loadedmetadata','loadeddata','playing','waiting','error','emptied'])document.addEventListener(name,e=>{if(e.target.id==='preview')log(name,{ready:e.target.readyState,network:e.target.networkState,time:e.target.currentTime,error:e.target.error?.code,message:e.target.error?.message})},true);
            })()""")
            filename=next(x["file"] for x in items if x["role"]=="admin" and x["lang"]==lang and x["route"]=="/manage/stream")
            state={"online":False,"preview":None,"destinations":{},"fps":None,"kbps":None}
            page.route("**/api/status",lambda r:r.fulfill(json=state))
            page.goto(origin+"/"+filename)
            page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline'")
            assert not page.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('hls.min.js'))")
            state.update(online=True,preview="/qa-media/test.m3u8")
            try:
                page.wait_for_function("document.querySelector('#preview').readyState>=2 && document.querySelector('#preview').currentTime>0.15",timeout=30000)
            finally:
                print("PLAYER SNAPSHOT",page.evaluate("""()=>{const v=document.querySelector('#preview');return {state:document.querySelector('#live-state').dataset.state,open:document.querySelector('#dr-preview-details').open,ready:v.readyState,network:v.networkState,time:v.currentTime,paused:v.paused,error:v.error?.code,message:v.error?.message,native:v.canPlayType('application/vnd.apple.mpegurl'),hls:typeof window.Hls,supported:window.Hls?.isSupported(),status:document.querySelector('#preview-state').textContent}}"""),flush=True)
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
