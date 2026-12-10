"""Synthetic local HLS fixture; no real OBS, accounts or network endpoints."""
import sys,json,threading,re,os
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
        # Current Chrome advertises native HLS even with BuiltInHlsPlayer disabled.
        # Use a pinned pre-native desktop Chrome for Testing for the MSE path.
        # Both binaries must really decode AVC. No browser APIs are mocked.
        for mode,launch_options,expected_library in (
            ("native",{"channel":"chrome"},0),
            ("mse",{"executable_path":os.environ["QA_MSE_CHROME"]},1),
        ):
            browser=pw.chromium.launch(**launch_options,args=["--autoplay-policy=no-user-gesture-required","--disable-features=BuiltInHlsPlayer"] if mode=="mse" else ["--autoplay-policy=no-user-gesture-required"])
            probe=browser.new_page()
            capabilities=probe.evaluate("""()=>({avc:MediaSource.isTypeSupported('video/mp4; codecs="avc1.42c00c"'),baseline:MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"'),native:document.createElement('video').canPlayType('application/vnd.apple.mpegurl')})""")
            print("CHROME",browser.version,mode,"MSE CAPABILITIES",capabilities,flush=True)
            assert capabilities["avc"] and capabilities["baseline"],"Chrome must support the fixture AVC codec in MediaSource"
            assert bool(capabilities["native"])==(mode=="native"),"Browser feature setting did not select the intended real playback path"
            probe.close()
            for lang in ("fa","en"):
                page=browser.new_page(viewport={"width":390,"height":844})
                media_responses=[]
                player_errors=[]
                def response_log(r):
                    path=urlsplit(r.url).path
                    if path.startswith("/qa-media/") or path=="/static/hls.min.js":
                        media_responses.append((path,r.status))
                        print("RESPONSE",path,r.status,r.headers.get("content-type"),r.headers.get("content-length"),flush=True)
                page.on("response",response_log)
                page.on("requestfailed",lambda r:print("REQUEST FAILED",urlsplit(r.url).path,r.failure,flush=True) if urlsplit(r.url).path.startswith("/qa-media/") or urlsplit(r.url).path=="/static/hls.min.js" else None)
                def player_log(m):
                    if not m.text.startswith("QA-HLS "):return
                    print("PLAYER",m.text,flush=True)
                    if m.text.startswith("QA-HLS ERROR "):
                        player_errors.append(json.loads(m.text.removeprefix("QA-HLS ERROR ")))
                page.on("console",player_log)
                page.on("pageerror",lambda e:print("PAGE ERROR",str(e).splitlines()[0][:240],flush=True))
                page.add_init_script("""(() => {
                  // Log only scalar fields. HLS LevelDetails/Fragment objects can contain cycles.
                  const scalar=v=>['string','number','boolean'].includes(typeof v)?v:undefined;
                  const log=(kind,data)=>console.log('QA-HLS '+kind+' '+JSON.stringify(data));
                  let ctor;
                  Object.defineProperty(window,'Hls',{configurable:true,get(){return ctor},set(value){
                    if(typeof value!=='function'){ctor=value;return}
                    log('capabilities',{supported:value.isSupported(),native:document.createElement('video').canPlayType('application/vnd.apple.mpegurl'),avc:MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"')});
                    ctor=new Proxy(value,{construct(target,args){const h=Reflect.construct(target,args);
                      for(const k of ['MEDIA_ATTACHED','MANIFEST_PARSED','LEVEL_LOADED','FRAG_LOADED','ERROR'])h.on(target.Events[k],(_,d)=>log(k,{
                        type:scalar(d?.type),details:scalar(d?.details),fatal:scalar(d?.fatal),reason:scalar(d?.reason),
                        code:scalar(d?.error?.code),message:scalar(d?.error?.message),
                        tracks:Array.isArray(d?.levels)?d.levels.map(l=>({codec:scalar(l.videoCodec)})):undefined,
                        seq:scalar(d?.frag?.sn),status:scalar(d?.response?.code),
                        segmentCount:scalar(d?.details?.fragments?.length),startSN:scalar(d?.details?.startSN),endSN:scalar(d?.details?.endSN)
                      }));
                      return h;}});
                  }});
                  const play=HTMLMediaElement.prototype.play;
                  HTMLMediaElement.prototype.play=function(){const p=play.call(this);p?.catch(e=>log('play rejected',{name:e.name,message:e.message}));return p};
                  for(const name of ['loadstart','loadedmetadata','loadeddata','playing','waiting','error','emptied'])document.addEventListener(name,e=>{if(e.target.id==='preview')log(name,{ready:e.target.readyState,network:e.target.networkState,time:e.target.currentTime,error:e.target.error?.code,message:e.target.error?.message})},true);
                })()""")
                filename=next(x["file"] for x in items if x["role"]=="admin" and x["lang"]==lang and x["route"]=="/manage/stream")
                state={"online":False,"preview":None,"destinations":{},"fps":None,"kbps":None}
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                page.route("**/api/status",lambda r:r.fulfill(json=state))
                page.goto(origin+"/"+filename)
                page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline'")
                assert not page.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('hls.min.js'))")
                state.update(online=True,preview="/qa-media/test.m3u8")
                try:
                    page.wait_for_function("document.querySelector('#preview').readyState>=2 && document.querySelector('#preview').currentTime>0.15",timeout=30000)
                finally:
                    print("PLAYER SNAPSHOT",page.evaluate("""()=>{const v=document.querySelector('#preview');return {state:document.querySelector('#live-state').dataset.state,open:document.querySelector('#dr-preview-details').open,ready:v.readyState,network:v.networkState,time:v.currentTime,paused:v.paused,error:v.error?.code,message:v.error?.message,native:v.canPlayType('application/vnd.apple.mpegurl'),hls:typeof window.Hls,supported:window.Hls?.isSupported(),status:document.querySelector('#preview-state').textContent}}"""),flush=True)
                assert page.evaluate("performance.getEntriesByType('resource').filter(e=>e.name.includes('hls.min.js')).length")==expected_library
                assert page.evaluate("(document.querySelector('#preview').videoWidth===320 && document.querySelector('#preview').videoHeight===180)")
                assert ("/qa-media/test.m3u8",200) in media_responses
                assert any(path.endswith(".ts") and status==200 for path,status in media_responses)
                assert not any(e.get("fatal") or e.get("details")=="internalException" for e in player_errors),player_errors
                print("PASS HLS START",mode,lang,flush=True)
                state.update(online=False,preview=None)
                page.wait_for_function("document.querySelector('#live-state').dataset.state==='offline' && !document.querySelector('#preview').getAttribute('src') && document.querySelector('#preview').readyState===0 && document.querySelector('#preview').currentTime===0 && document.querySelector('#preview').paused",timeout=20000)
                before_reconnect=len(media_responses)
                state.update(online=True,preview="/qa-media/test.m3u8")
                try:
                    page.wait_for_function("document.querySelector('#preview').readyState>=2 && document.querySelector('#preview').currentTime>0.15 && !document.querySelector('#preview').paused",timeout=30000)
                finally:
                    print("RECONNECT SNAPSHOT",page.evaluate("""()=>{const v=document.querySelector('#preview');return {ready:v.readyState,time:v.currentTime,paused:v.paused,error:v.error?.code}}"""),flush=True)
                assert ("/qa-media/test.m3u8",200) in media_responses[before_reconnect:]
                assert any(path.endswith(".ts") and status==200 for path,status in media_responses[before_reconnect:])
                assert not any(e.get("fatal") or e.get("details")=="internalException" for e in player_errors),player_errors
                print("PASS HLS RECONNECT",mode,lang,flush=True)
                assert page.evaluate("performance.getEntriesByType('resource').filter(e=>e.name.includes('hls.min.js')).length")==expected_library
                assert page.locator("#ingest-key").get_attribute("type")=="password"
                page.close()
            browser.close()
    server.shutdown()
    print("PASS: actual Chrome H.264 native and HLS.js/MSE playback and reconnect, both languages; no native simulation, not Safari")
if __name__=="__main__":main()
