"""Compare identical local SSR fixtures; NOT live search ranking or field CWV."""
import csv,importlib.util,json,os,subprocess,sys,threading
from functools import partial
from pathlib import Path
from http.server import ThreadingHTTPServer
from PIL import Image,ImageDraw
from xml.etree import ElementTree as ET
spec=importlib.util.spec_from_file_location("public_lab",Path(__file__).with_name("test-public-site.py"))
lab=importlib.util.module_from_spec(spec);spec.loader.exec_module(lab)
def main():
    before,after,out=map(Path,sys.argv[1:4])
    out.mkdir(parents=True,exist_ok=True)
    reports=out/"lighthouse";reports.mkdir(exist_ok=True)
    exe=sys.argv[4]
    rows=[]
    for label,folder in (("before",before),("after",after)):
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(lab.Handler,directory=str(folder)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            for name in ("home","plans","blog","article","guide","features","trust"):
                for device in ("mobile","desktop"):
                    path=reports/f"{label}-{name}-{device}.json"
                    cmd=[exe,f"http://127.0.0.1:{server.server_port}/site-{name}.html","--quiet","--output=json","--output-path="+str(path),"--chrome-flags=--headless --no-sandbox --disable-dev-shm-usage","--only-categories=performance,accessibility,best-practices,seo"]
                    if device=="desktop":cmd+=["--preset=desktop"]
                    subprocess.run(cmd,check=True,timeout=180)
                    r=json.loads(path.read_text())
                    if r.get("runtimeError"):raise RuntimeError(str(r["runtimeError"]))
                    a=r["audits"];c=r["categories"]
                    rows.append(dict(revision=label,page=name,device=device,lighthouse=r["lighthouseVersion"],performance=c["performance"]["score"],accessibility=c["accessibility"]["score"],best_practices=c["best-practices"]["score"],seo_fixture=c["seo"]["score"],lcp_ms=a["largest-contentful-paint"]["numericValue"],cls=a["cumulative-layout-shift"]["numericValue"],tbt_ms=a["total-blocking-time"]["numericValue"]))
        finally:server.shutdown();server.server_close()
    with (out/"lighthouse.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    assets=[]
    for label,folder in (("before",before),("after",after)):
        for path in sorted((folder/"static").rglob("*")):
            if not path.is_file() or path.suffix not in (".svg",".png",".jpg",".jpeg",".webp",".woff",".woff2"):continue
            dimensions=""
            if path.suffix==".svg":
                try:dimensions=ET.parse(path).getroot().get("viewBox","")
                except ET.ParseError:dimensions="invalid SVG"
            elif path.suffix not in (".woff",".woff2"):
                with Image.open(path) as im:dimensions=f"{im.width}x{im.height}"
            assets.append(dict(revision=label,path=str(path.relative_to(folder)),type=path.suffix,bytes=path.stat().st_size,dimensions=dimensions))
    with (out/"assets.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(assets[0]));w.writeheader();w.writerows(assets)
    # Equal-sized viewport crops from real browser fixture captures.
    for name in ("home","plans","article","guide","features","blog","trust"):
        for width in (390,1440):
            paths=[out/"before"/f"{name}-{width}.png",out/"after"/f"{name}-{width}.png"]
            if not all(p.is_file() for p in paths):continue
            height=844 if width==390 else 900
            canvas=Image.new("RGB",(2*width+24,height+40),"#11171b")
            draw=ImageDraw.Draw(canvas)
            for i,(p,title) in enumerate(zip(paths,("BEFORE: main 98d910a","AFTER: draft candidate"))):
                x=i*(width+24)
                draw.text((x+12,12),title,fill="white")
                with Image.open(p) as im:canvas.paste(im.convert("RGB").crop((0,0,width,min(height,im.height))),(x,40))
            canvas.save(out/f"compare-{name}-{width}.png")
    print("Matched local Lighthouse runs:",len(rows),"; fixture SEO is not production SEO, TBT is not INP")
if __name__=="__main__":main()
