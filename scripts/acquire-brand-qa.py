import urllib.request, re, json, base64, hashlib, struct
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from io import BytesIO
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"D-Restream-BrandAssets/1.0"}),timeout=10) as r:
        return r.read(5*1024*1024+1)
class Links(HTMLParser):
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="link" and any(x in a.get("rel","").lower() for x in ("icon","manifest")):print("TELE_CANDIDATE",a.get("href"),a.get("rel"),a.get("sizes"),flush=True)
        if tag=="img" and ("telelive" in a.get("alt","").lower() or "logo" in a.get("src","").lower()):print("TELE_CANDIDATE",a.get("src"),a.get("alt"),flush=True)
try:
    Links().feed(get("https://telelivee.ir/").decode(errors="replace"))
except Exception as e: print("TELE_ERROR",str(e))
