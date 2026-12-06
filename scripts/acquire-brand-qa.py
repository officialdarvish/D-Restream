import base64, hashlib, io, json, re, urllib.request, zipfile, struct, xml.etree.ElementTree as ET
from pathlib import PurePosixPath
sources={
"kick":[("svg","https://upload.wikimedia.org/wikipedia/commons/6/69/Kick.com_icon_logo.svg"),("svg","https://static.kick.com/kick-logo.svg")],
"twitch":[("svg","https://upload.wikimedia.org/wikipedia/commons/d/d3/Twitch_Glitch_Logo_Purple.svg")],
"youtube":[("png","https://www.gstatic.com/youtube/img/branding/youtubeicon/1x/youtube_main_icon_1x_79x55.png")],
"aparat":[("zip","https://www.aparat.com/assets/web/ui/img-oVbFOsscTsp6yrCc4bRJTw/logo/aparat-logo--color-white.zip"),("svg","https://www.aparat.com/assets/web/ui/img-oVbFOsscTsp6yrCc4bRJTw/logo/branding/aparat-logo-white.svg")],
"telelive":[("png","https://telelivee.ir/icon/telelive-wordmark-en.png")],
"facebook":[("svg","https://upload.wikimedia.org/wikipedia/commons/b/b9/2023_Facebook_icon.svg")]
}
def fetch(url):
    req=urllib.request.Request(url,headers={"User-Agent":"D-Restream-BrandAssets/1.0 (github.com/officialdarvish/D-Restream)"})
    with urllib.request.urlopen(req,timeout=12) as res: data=res.read(16*1024*1024+1)
    if len(data)>16*1024*1024:raise ValueError("too large")
    return data
def verify(data,ext):
    if ext=="svg":
        root=ET.fromstring(data)
        if root.tag!="{http://www.w3.org/2000/svg}svg":raise ValueError("not SVG")
        for el in root.iter():
            if el.tag.rsplit("}",1)[-1] in ("script","foreignObject","image"):raise ValueError("unexpected svg element")
            for key,val in el.attrib.items():
                if key.rsplit("}",1)[-1].lower().startswith("on") or (key.rsplit("}",1)[-1]=="href" and not val.startswith("#")):raise ValueError("unsafe svg attribute")
        return root.attrib.get("viewBox","")
    if data[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("not PNG")
    w,h=struct.unpack(">II",data[16:24])
    if not (32<=w<=4096 and 32<=h<=4096):raise ValueError("size")
    return [w,h]
for name,opts in sources.items():
    for ext,url in opts:
        try:
            data=fetch(url);member=""
            if ext=="zip":
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    candidates=[i for i in z.infolist() if i.filename.lower().endswith((".png",".svg")) and i.file_size<1024*1024 and "__MACOSX" not in i.filename]
                    print("ARCHIVE",name,[i.filename for i in candidates],flush=True)
                    candidates=[i for i in candidates if re.search(r"icon|symbol|sign|mark",PurePosixPath(i.filename).name,re.I)]
                    if not candidates:raise ValueError("no named icon")
                    candidates.sort(key=lambda i:(not i.filename.lower().endswith(".svg"),-i.file_size))
                    member=candidates[0].filename;data=z.read(candidates[0]);ext=member.rsplit(".",1)[-1].lower()
            size=verify(data,ext)
            if len(data)>1024*1024:raise ValueError("asset too large")
            print("ASSET_META "+json.dumps(dict(name=name,ext=ext,url=url,member=member,size=size,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))),flush=True)
            encoded=base64.b64encode(data).decode()
            for n in range(0,len(encoded),2000):print("ASSET_CHUNK "+name+" "+encoded[n:n+2000],flush=True)
            print("ASSET_END "+name,flush=True)
            break
        except Exception as e:print("ASSET_ERROR",name,type(e).__name__,str(e)[:250],flush=True)
