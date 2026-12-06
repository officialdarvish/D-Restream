import base64,hashlib,io,json,struct,urllib.request
from PIL import Image,ImageChops
urls={
"telelive":"https://telelivee.ir/icon/teleliveicon.png",
"facebook":"https://scontent-fra5-1.xx.fbcdn.net/v/t39.8562-6/422083590_1312812522712666_5569536549360094726_n.png?_nc_cat=111&_nc_gid=GBc8U2QjtuYc9g3WV4hZqQ&_nc_ht=scontent-fra5-1.xx&_nc_map=urlgen_bucketless&_nc_oc=AdoWJrxW9RvOF_HDp5aHjndmNLPztHuADVooUuXwIAPj-eBSL3_ONQO4JLOm3FEGiZY&_nc_ohc=8BQBwu6CSYoQ7kNvwGBYvrt&_nc_sid=f537c7&_nc_ss=7830f&_nc_zt=14&ccb=1-7&oe=6B1AD2BC&oh=00_AQUfO-cFbF2--NbS1uinmnyTderD9q-qGwKQGx_qjCrtAg",
"youtube":"https://www.gstatic.com/youtube/img/branding/youtubeicon/2x/youtube_main_icon_2x_79x55.png"}
for name,url in urls.items():
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"D-Restream-BrandAssets/1.0"})
        with urllib.request.urlopen(req,timeout=12) as res:raw=res.read(5*1024*1024+1)
        if len(raw)>5*1024*1024:raise ValueError("too large")
        im=Image.open(io.BytesIO(raw));im.load()
        if im.format!="PNG" or min(im.size)<48 or max(im.size)>4096:raise ValueError("not suitable PNG")
        data=raw;transform="none"
        if name=="facebook":
            # Remove only empty margins from the actual brand resource image.
            rgb=im.convert("RGB")
            background=rgb.getpixel((0,0))
            diff=ImageChops.difference(rgb,Image.new("RGB",rgb.size,background))
            box=diff.convert("L").point(lambda x:255 if x>35 else 0).getbbox()
            if not box:raise ValueError("empty")
            x0,y0,x1,y1=box
            if not .90<(x1-x0)/(y1-y0)<1.10:raise ValueError("unexpected logo proportions")
            side=max(x1-x0,y1-y0)+16
            cx=(x0+x1)//2;cy=(y0+y1)//2
            bounds=(cx-side//2,cy-side//2,cx-side//2+side,cy-side//2+side)
            if bounds[0]<0 or bounds[1]<0 or bounds[2]>im.width or bounds[3]>im.height:raise ValueError("crop out of bounds")
            im=im.crop(bounds)
            buf=io.BytesIO();im.save(buf,format="PNG",optimize=True);data=buf.getvalue();transform="cropped surrounding blank margin only"
        print("ASSET_META "+json.dumps(dict(name=name,ext="png",url=url,member="",size=list(im.size),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),transform=transform,source_sha256=hashlib.sha256(raw).hexdigest())),flush=True)
        b64=base64.b64encode(data).decode()
        for i in range(0,len(b64),2000):print("ASSET_CHUNK "+name+" "+b64[i:i+2000],flush=True)
        print("ASSET_END "+name,flush=True)
    except Exception as e: print("ASSET_ERROR",name,type(e).__name__,str(e)[:250],flush=True)
