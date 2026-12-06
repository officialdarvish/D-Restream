import base64,hashlib,io,json,re,urllib.request,zipfile,xml.etree.ElementTree as ET
url="https://telegram.org/file/464001088/1/bI7AJLo7oX4.287931.zip/374fe3b0a59dc60005"
req=urllib.request.Request(url,headers={"User-Agent":"D-Restream-BrandAssets/1.0"})
with urllib.request.urlopen(req,timeout=15) as res:raw=res.read(16*1024*1024+1)
if len(raw)>16*1024*1024:raise ValueError("too large")
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    names=[i.filename for i in z.infolist() if i.filename.lower().endswith(".svg") and i.file_size<1024*1024 and "__MACOSX" not in i.filename]
    print("ARCHIVE",names)
    choices=sorted(names,key=lambda n:(not any(word in n.lower() for word in ("blue","color","colour","circle")), "white" in n.lower() or "black" in n.lower(),len(n)))
    for member in choices:
        data=z.read(member);root=ET.fromstring(data)
        if root.tag!="{http://www.w3.org/2000/svg}svg":continue
        if any(el.tag.rsplit("}",1)[-1] in ("script","foreignObject","image") or any(k.rsplit("}",1)[-1].lower().startswith("on") or (k.rsplit("}",1)[-1]=="href" and not v.startswith("#")) for k,v in el.attrib.items()) for el in root.iter()):continue
        print("ASSET_META "+json.dumps(dict(name="telegram",ext="svg",url=url,member=member,size=root.attrib.get("viewBox",""),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),brand_page="https://telegram.org/tour/screenshots")),flush=True)
        b64=base64.b64encode(data).decode()
        for i in range(0,len(b64),2000):print("ASSET_CHUNK telegram "+b64[i:i+2000],flush=True)
        print("ASSET_END telegram",flush=True)
        break
    else:raise ValueError("no SVG found")
