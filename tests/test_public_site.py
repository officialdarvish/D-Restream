import unittest
from test_portal import app,init_db,connect
class PublicSiteTests(unittest.TestCase):
    def setUp(self):
        init_db()
        with connect() as db:db.execute("DELETE FROM auth_limits")
        self.client=app.test_client()
        self.base="https://servicegaming.ir"
    def test_public_and_private_root(self):
        r=self.client.get("/",base_url=self.base)
        self.assertEqual(r.status_code,200)
        html=r.get_data(as_text=True)
        self.assertIn("یک‌بار در ",html)
        self.assertIn("هم‌زمان در چند مقصد.",html)
        self.assertIn("پخش هم‌زمان با OBS",html)
        self.assertIn("/static/signal-public.css?v=signal-final1",html)
        self.assertIn("/static/fonts/vazirmatn-variable-v33.003.woff2",html)
        self.assertNotIn("/static/typography.css",html)
        self.assertNotIn("noto-sans",html)
        for mark in ("obs","aparat","kick","youtube","twitch","telelive"):
            self.assertIn("/static/platforms/public/png/"+mark+".png",html)
        self.assertIn("مقایسهٔ پلن‌ها",html)
        self.assertNotIn("/static/signal-ui.css",html)
        for key in ("bronze","silver","gold","platinum"):
            self.assertIn("/purchase/"+key+"/",html)
        self.assertIn('rel="canonical" href="https://servicegaming.ir/"',html)
        self.assertNotIn("X-Robots-Tag",r.headers)
        for script in ("dashboard.js","overview.js","hls.min.js","notices.js","portal.css"):
            self.assertNotIn(script,html)
        self.assertEqual(self.client.get("/dashboard",base_url=self.base).status_code,302)
        self.assertEqual(self.client.get("/",base_url="https://stream.botgiftshop.ir").status_code,302)
        self.assertEqual(self.client.get("/api/status",base_url=self.base).status_code,401)
        self.assertEqual(self.client.get("/login",base_url=self.base).headers["X-Robots-Tag"],"noindex, nofollow")
    def test_public_routes_and_canonical(self):
        for path in ("/features/","/guide/"):
            r=self.client.get(path,base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn('rel="canonical" href="'+self.base+path+'"',r.get_data(as_text=True))
            self.assertEqual(self.client.get(path,base_url="https://stream.botgiftshop.ir").location,self.base+path)
        self.assertEqual(self.client.get("/missing-public-page",base_url=self.base).status_code,404)
        self.assertEqual(self.client.get("/",base_url="https://www.servicegaming.ir").location,self.base+"/")
        for path in ("/","/features/","/guide/","/plans/","/blog/"):
            r=self.client.get(path,base_url=self.base)
            self.assertEqual(r.status_code,200)
            html=r.get_data(as_text=True)
            self.assertIn("application/ld+json",html)
            self.assertIn("og:title",html)
            self.assertNotIn("noindex",html)
    def test_public_slash_redirect_behind_http_proxy(self):
        for method in ("GET","HEAD"):
            for host in ("http://servicegaming.ir","http://www.servicegaming.ir","https://servicegaming.ir","https://www.servicegaming.ir"):
                for path in ("/plans","/guide","/features","/blog","/legal/contact"):
                    r=self.client.open(path+"?ref=obs%2Fstart&x=1&x=2",method=method,base_url=host,headers={"X-Forwarded-Proto":"https","X-Forwarded-Host":"untrusted.example.invalid"})
                    self.assertEqual(r.status_code,301,(host,path,method))
                    self.assertEqual(r.location,self.base+path+"/?ref=obs%2Fstart&x=1&x=2")
                    self.assertEqual(self.client.open(r.location,method=method).status_code,200)
            for path in ("/missing-public-page","/legal/unknown/","/blog/not-published/"):
                r=self.client.open(path,method=method,base_url=self.base)
                self.assertEqual(r.status_code,404)
                self.assertIn("noindex",r.headers["X-Robots-Tag"])
                if method=="GET":self.assertIn("بازگشت به صفحهٔ اصلی",r.get_data(as_text=True))
            for host in (self.base,"https://stream.botgiftshop.ir"):
                if method=="GET":self.assertEqual(self.client.get("/login",base_url=host).status_code,200)
                self.assertEqual(self.client.open("/chat-dock",method=method,base_url=host).status_code,200)
        for path in ("/api/status","/admin/unknown","/purchase/bad/","/login/"):
            r=self.client.get(path,base_url=self.base)
            self.assertNotIn("بازگشت به صفحهٔ اصلی",r.get_data(as_text=True))
        # Public GET/HEAD normalization must never redirect or execute a POST.
        r=self.client.post("/plans",base_url=self.base)
        self.assertIn(r.status_code,(404,405))
        self.assertNotIn("Location",r.headers)

    def test_sitemap_search_console_contract(self):
        from xml.etree import ElementTree as ET
        ns={"s":"http://www.sitemaps.org/schemas/sitemap/0.9"}
        sitemap=self.client.get("/sitemap.xml",base_url=self.base)
        self.assertEqual(sitemap.status_code,200)
        self.assertEqual(sitemap.mimetype,"application/xml")
        self.assertNotIn("X-Robots-Tag",sitemap.headers)
        root=ET.fromstring(sitemap.data)
        self.assertEqual(root.tag,"{"+ns["s"]+"}urlset")
        urls=[loc.text for loc in root.findall("s:url/s:loc",ns)]
        self.assertEqual(len(urls),len(set(urls)))
        self.assertTrue({self.base+p for p in ("/","/features/","/guide/","/plans/","/blog/")}.issubset(urls))
        for url in urls:
            self.assertTrue(url.startswith(self.base+"/"))
            page=self.client.get(url)
            self.assertEqual(page.status_code,200,url)
            self.assertNotIn("X-Robots-Tag",page.headers)
            self.assertIn('rel="canonical" href="'+url+'"',page.get_data(as_text=True))
        robots=self.client.get("/robots.txt",base_url=self.base)
        self.assertEqual(robots.status_code,200)
        self.assertEqual(robots.mimetype,"text/plain")
        self.assertNotIn("X-Robots-Tag",robots.headers)
        self.assertEqual([line for line in robots.get_data(as_text=True).splitlines() if line.startswith("Sitemap:")],["Sitemap: "+self.base+"/sitemap.xml"])
        for path in ("/sitemap.xml","/robots.txt"):
            for method in ("GET","HEAD"):
                self.assertEqual(self.client.open(path,method=method,base_url=self.base).status_code,200)
                for host,alias in ((self.base,path+"/"),("https://www.servicegaming.ir",path),("https://www.servicegaming.ir",path+"/")):
                    response=self.client.open(alias,method=method,base_url=host)
                    self.assertEqual(response.status_code,301,(host,alias,method))
                    self.assertEqual(response.location,self.base+path)

    def test_plans_and_unapproved_trust(self):
        r=self.client.get("/plans/",base_url=self.base)
        self.assertEqual(r.status_code,200)
        with connect() as db:
            from billing import catalog
            for key,plan in catalog(db)[0].items():
                self.assertIn(format(plan["price"],","),r.get_data(as_text=True))
                self.assertIn("/purchase/"+key+"/",r.get_data(as_text=True))
        for kind in ("about","contact","terms","privacy","refund","complaints"):
            r=self.client.get("/legal/"+kind+"/",base_url=self.base)
            self.assertEqual(r.status_code,200)
            self.assertIn("noindex",r.headers["X-Robots-Tag"])
            self.assertIn("<h2>",r.get_data(as_text=True))
            self.assertNotIn("mailto:",r.get_data(as_text=True))
            self.assertNotIn("tel:",r.get_data(as_text=True))
        with connect() as db:before=db.execute("SELECT COUNT(*) FROM payment_orders").fetchone()[0]
        for key in ("bronze","silver","gold","platinum"):
            detail=self.client.get("/purchase/"+key+"/",base_url=self.base)
            self.assertEqual(detail.status_code,200)
            self.assertIn("noindex",detail.headers["X-Robots-Tag"])
            self.assertIn("plan="+key,detail.get_data(as_text=True))
            self.assertIn("ورود برای ادامه",detail.get_data(as_text=True))
        with connect() as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM payment_orders").fetchone()[0],before)
        self.assertEqual(self.client.get("/purchase/bad/",base_url=self.base).status_code,404)
    def test_eight_page_full_copy(self):
        from html.parser import HTMLParser
        from xml.etree import ElementTree as ET
        class Page(HTMLParser):
            def __init__(self):
                super().__init__();self.h1=0;self.h2=0;self.title=False;self.titles=[];self.desc=[];self.canonical=[];self.links=[];self.robots=[]
            def handle_starttag(self,tag,attrs):
                a=dict(attrs)
                if tag=="h1":self.h1+=1
                if tag=="h2":self.h2+=1
                if tag=="title":self.title=True
                if tag=="meta" and a.get("name")=="description":self.desc.append(a.get("content",""))
                if tag=="meta" and a.get("name")=="robots":self.robots.append(a.get("content",""))
                if tag=="link" and a.get("rel")=="canonical":self.canonical.append(a.get("href",""))
                if tag=="a":self.links.append(a.get("href",""))
            def handle_endtag(self,tag):
                if tag=="title":self.title=False
            def handle_data(self,data):
                if self.title:self.titles.append(data)
        routes={"/guide/":("Server URL","Stream Key","Start Streaming","YouTube"),"/features/":("ورودی اختصاصی","مقصد تنظیم‌شده","سهمیه","داک خواندنی"),"/legal/about/":("فرایند کار","معرفی محصول"),"/legal/contact/":("مخاطب رسمی","کد ورود","ثبت درخواست محسوب نمی‌شود"),"/legal/terms/":("مبلغی نمی‌گیرد","تومان","تمدید","تنزل"),"/legal/privacy/":("Argon2","Fernet","کوکی","آمار","سرویس‌های ثالث"),"/legal/refund/":("در انتظار ارسال رسید","پرداخت ناموفق","بازپرداخت"),"/legal/complaints/":("پیگیری وضعیت","شماره شکایت مستقل","مرجع ارجاع")}
        descriptions=set();titles=set()
        for path,words in routes.items():
            r=self.client.get(path,base_url=self.base)
            self.assertEqual(r.status_code,200,path)
            html=r.get_data(as_text=True);m=Page();m.feed(html)
            self.assertEqual(m.h1,1,path)
            self.assertGreaterEqual(m.h2,3,path)
            self.assertEqual(len(m.desc),1,path)
            self.assertGreater(len(m.desc[0]),50,path)
            descriptions.add(m.desc[0]);titles.add("".join(m.titles))
            for word in words:self.assertIn(word,html,(path,word))
            self.assertTrue(any(l.startswith(("/guide/","/features/","/plans/","/legal/")) for l in m.links))
            self.assertNotIn("TODO",html)
            if path.startswith("/legal/"):
                self.assertIn("noindex",r.headers["X-Robots-Tag"])
                self.assertIn("noindex,nofollow",m.robots)
                self.assertNotIn("mailto:",html);self.assertNotIn("tel:",html)
            else:
                self.assertNotIn("X-Robots-Tag",r.headers)
                self.assertEqual(m.canonical,[self.base+path])
        self.assertEqual(len(descriptions),8);self.assertEqual(len(titles),8)
        sitemap=ET.fromstring(self.client.get("/sitemap.xml",base_url=self.base).data)
        urls=[e.text for e in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertTrue(all(not any(s in url for s in ("/legal/","/login","/register","/purchase/","/dashboard")) for url in urls))
        self.assertIn(self.base+"/guide/",urls);self.assertIn(self.base+"/features/",urls)

    def test_public_telegram_contact_and_clear_guides(self):
        contact=self.client.get("/legal/contact/",base_url=self.base).get_data(as_text=True)
        self.assertIn('href="https://t.me/itsme_Darvish"',contact)
        self.assertIn('به‌خودی‌خود تیکت',contact)
        guide=self.client.get("/guide/",base_url=self.base).get_data(as_text=True)
        features=self.client.get("/features/",base_url=self.base).get_data(as_text=True)
        for key in ("dock","obs","destinations"):
            self.assertIn('data-setup-diagram="'+key+'"',guide)
        self.assertIn('data-setup-diagram="dock"',features)
        for page in (guide,features):
            self.assertNotIn('/static/site-guide/chat.webp',page)
        for mark in ("aparat","kick","youtube","twitch","telelive"):
            self.assertIn("/static/platforms/public/png/"+mark+".png",features)
        self.assertIn("TeleLive",features)
        self.assertNotIn("/static/platforms/twitch.svg",features)

    def test_selected_plan_login(self):
        import secrets,time
        from portal import PH
        user="pub"+secrets.token_hex(4)
        password="test-public-password"
        with connect() as db:
            db.execute("INSERT INTO users(username,first_name,last_name,birth_date,email,password_hash,created,role) VALUES (?,?,?,?,?,?,?,'user')",(user,"QA","Fixture","2000-01-01",user+"@example.invalid",PH.hash(password),int(time.time())))
            count=db.execute("SELECT count(*) FROM payment_orders").fetchone()[0]
        self.client.get("/login?plan=gold",base_url=self.base)
        token=self.client.get_cookie("dr_guest",domain="servicegaming.ir").value
        response=self.client.post("/login?plan=gold",base_url=self.base,data={"username":user,"password":password,"csrf":token})
        self.assertEqual(response.location,"/purchase/gold/")
        r=self.client.get(response.location,base_url=self.base)
        self.assertEqual(r.status_code,200)
        self.assertIn("noindex",r.headers["X-Robots-Tag"])
        self.assertEqual(self.client.get("/",base_url=self.base).status_code,200)
        self.assertEqual(self.client.get("/dashboard",base_url=self.base).status_code,200)
        self.assertIn('href="/subscriptions"',r.get_data(as_text=True))
        with connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM payment_orders").fetchone()[0],count)
    def test_registration_preserves_plan(self):
        import secrets
        username="reg"+secrets.token_hex(4)
        password="test-public-register-password"
        r=self.client.get("/register?lang=en&plan=silver",base_url=self.base)
        self.assertIn("plan=silver",r.get_data(as_text=True))
        token=self.client.get_cookie("dr_guest",domain="servicegaming.ir").value
        data={"csrf":token,"first_name":"QA","last_name":"Fixture","username":username,"email":username+"@example.invalid","birth_year":"2000","birth_month":"1","birth_day":"1","password":password,"confirm":password,"consent":"yes"}
        r=self.client.post("/register?lang=en&plan=silver",base_url=self.base,data=data)
        self.assertEqual(r.status_code,303)
        self.assertIn("plan=silver",r.location)
        self.client.get(r.location,base_url=self.base)
        token=self.client.get_cookie("dr_guest",domain="servicegaming.ir").value
        r=self.client.post("/login?plan=silver",base_url=self.base,data={"username":username,"password":password,"csrf":token})
        self.assertEqual(r.location,"/purchase/silver/")
        self.assertEqual(self.client.get("/admin/site/articles",base_url=self.base).status_code,403)
        self.assertEqual(self.client.get("/login?plan=invalid",base_url=self.base).location,"/dashboard")
    def test_article_workflow(self):
        import secrets
        from portal import digest
        from site_content import open_content
        with open_content(app.config["PUBLIC_CONTENT_DB"]) as db:
            seed=db.execute("SELECT * FROM articles WHERE slug='obs-multistream'").fetchone()
            self.assertIsNotNone(seed)
        self.assertEqual(self.client.get("/blog/obs-multistream/",base_url=self.base).status_code,404)
        self.assertNotIn("obs-multistream",self.client.get("/sitemap.xml",base_url=self.base).get_data(as_text=True))
        self.client.get("/login",base_url=self.base)
        token=self.client.get_cookie("dr_guest",domain="servicegaming.ir").value
        self.assertEqual(self.client.post("/login",base_url=self.base,data={"username":"Darvish","password":"test-admin-secret","csrf":token}).status_code,303)
        with connect() as db:
            csrf=db.execute("SELECT csrf FROM web_sessions WHERE token_hash=?",(digest(self.client.get_cookie("dr_session",domain="servicegaming.ir").value),)).fetchone()[0]
        slug="qa-obs-"+secrets.token_hex(4)
        payload=dict(csrf=csrf,slug=slug,title=seed["title"],seo_title=seed["seo_title"],description=seed["description"],body=seed["body"]+"\n\n<script>alert(1)</script>",author="QA fixture",image="",alt="",state="draft")
        self.assertEqual(self.client.post("/admin/site/articles/0",base_url=self.base,data={**payload,"csrf":"wrong"}).status_code,403)
        import io
        from PIL import Image
        bad=self.client.post("/admin/site/articles/0",base_url=self.base,data={**payload,"alt":"QA","image_upload":(io.BytesIO(b"not an image"),"bad.png")})
        self.assertEqual(bad.status_code,400)
        cover=io.BytesIO()
        Image.new("RGB",(900,600),(32,64,96)).save(cover,format="PNG")
        cover.seek(0)
        response=self.client.post("/admin/site/articles/0",base_url=self.base,data={**payload,"alt":"تصویر آزمایشی","image_upload":(cover,"fixture.png")})
        self.assertEqual(response.status_code,303)
        aid=int(response.location.rsplit("/",1)[1])
        with open_content(app.config["PUBLIC_CONTENT_DB"]) as db:payload.update(image=db.execute("SELECT image FROM articles WHERE id=?",(aid,)).fetchone()[0],alt="تصویر آزمایشی")
        media="/blog/media/"+payload["image"]+"/full.webp"
        self.assertEqual(self.client.get(media,base_url=self.base).status_code,200)
        self.assertEqual(app.test_client().get(media,base_url=self.base).status_code,404)
        preview=self.client.get(response.location+"/preview",base_url=self.base)
        self.assertEqual(preview.status_code,200)
        self.assertIn("noindex",preview.headers["X-Robots-Tag"])
        self.assertIn("&lt;script&gt;",preview.get_data(as_text=True))
        guest=app.test_client()
        self.assertEqual(guest.get("/blog/"+slug+"/",base_url=self.base).status_code,404)
        self.assertNotEqual(guest.get(response.location+"/preview",base_url=self.base).status_code,200)
        self.assertEqual(self.client.post(response.location,base_url=self.base,data={**payload,"revision":"1","state":"published"}).status_code,303)
        article=guest.get("/blog/"+slug+"/",base_url=self.base)
        self.assertEqual(article.status_code,200)
        self.assertIn("application/ld+json",article.get_data(as_text=True))
        self.assertIn("srcset=",article.get_data(as_text=True))
        public_media=guest.get(media,base_url=self.base)
        self.assertEqual(public_media.status_code,200)
        self.assertEqual(public_media.mimetype,"image/webp")
        with Image.open(io.BytesIO(public_media.data)) as img:self.assertEqual(img.size,(900,600))
        self.assertIn("/blog/"+slug+"/",guest.get("/sitemap.xml",base_url=self.base).get_data(as_text=True))
        self.assertEqual(self.client.post(response.location,base_url=self.base,data={**payload,"revision":"2","state":"published","slug":slug+"-new"}).status_code,303)
        self.assertEqual(guest.get("/blog/"+slug+"/",base_url=self.base).location,self.base+"/blog/"+slug+"-new/")
        self.assertNotIn("/blog/"+slug+"/",guest.get("/sitemap.xml",base_url=self.base).get_data(as_text=True))
        self.assertEqual(self.client.post(response.location,base_url=self.base,data={**payload,"revision":"3","state":"draft","slug":slug+"-new"}).status_code,303)
        self.assertEqual(guest.get("/blog/"+slug+"-new/",base_url=self.base).status_code,404)
        self.assertEqual(guest.get(media,base_url=self.base).status_code,404)
    def test_approved_obs_publication_isolated(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from site_content import init_content,open_content,publish_approved_obs,APPROVED_OBS_TITLE
        from xml.etree import ElementTree as ET
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"content.db")
            init_content(path)
            with patch.dict(app.config,{"PUBLIC_CONTENT_DB":path}):
                self.assertEqual(self.client.get("/blog/obs-multistream/",base_url=self.base).status_code,404)
                self.assertEqual(publish_approved_obs(path),"published")
                self.assertEqual(publish_approved_obs(path),"already published")
                with open_content(path) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM articles").fetchone()[0],3)
                    self.assertEqual(db.execute("SELECT count(*) FROM articles WHERE state='published'").fetchone()[0],1)
                    self.assertEqual(db.execute("SELECT author FROM articles WHERE slug='obs-multistream'").fetchone()[0],"")
                for route in ("/blog/","/blog/obs-multistream/","/guide/"):
                    r=self.client.get(route,base_url=self.base)
                    self.assertEqual(r.status_code,200)
                    self.assertIn(APPROVED_OBS_TITLE,r.get_data(as_text=True))
                html=self.client.get("/blog/obs-multistream/",base_url=self.base).get_data(as_text=True)
                self.assertEqual(html.count("<h1>"),1)
                self.assertIn('rel="canonical" href="'+self.base+'/blog/obs-multistream/"',html)
                self.assertIn('application/ld+json',html)
                self.assertNotIn('"author":',html)
                self.assertIn('href="/guide/"',html)
                self.assertIn('href="/features/"',html)
                self.assertEqual(self.client.get("/blog/obs-multistream?ref=guide",base_url=self.base).location,self.base+"/blog/obs-multistream/?ref=guide")
                sitemap=self.client.get("/sitemap.xml",base_url=self.base)
                urls=[e.text for e in ET.fromstring(sitemap.data).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
                self.assertEqual(set(urls),{self.base+p for p in ("/","/features/","/guide/","/plans/","/blog/","/blog/obs-multistream/")})
                for url in urls:
                    r=self.client.get(url)
                    self.assertEqual(r.status_code,200)
                    self.assertNotIn("X-Robots-Tag",r.headers)
                with open_content(path) as db:
                    db.execute("UPDATE articles SET state='draft',revision=3 WHERE slug='obs-multistream'")
                with self.assertRaises(ValueError):publish_approved_obs(path)

    def test_obs_crlf_legacy_render_and_save_normalization(self):
        import tempfile,json,re
        from pathlib import Path
        from unittest.mock import patch
        from site_content import init_content,open_content,publish_approved_obs,APPROVED_OBS_BODY,save_article,article_blocks
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"content.db")
            init_content(path)
            publish_approved_obs(path)
            legacy=APPROVED_OBS_BODY.replace("\n","\r\n")+"\r\n\r\n<script>fixture()</script>"
            with open_content(path) as db:
                db.execute("UPDATE articles SET body=?,author=?,published=1700000000,updated=1700000001 WHERE slug='obs-multistream'",(legacy,"QA author"))
                original=dict(db.execute("SELECT * FROM articles WHERE slug='obs-multistream'").fetchone())
            with patch.dict(app.config,{"PUBLIC_CONTENT_DB":path}):
                url=self.base+"/blog/obs-multistream/"
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                html=response.get_data(as_text=True)
                body=html.split('<div class="site-article-body">',1)[1].split('</div>',1)[0]
                self.assertEqual(body.count("<h2>"),8)
                self.assertEqual(body.count('<p class="site-paragraph">'),sum(k=="p" for k,v in article_blocks(legacy,True)))
                self.assertNotIn("## ",body)
                self.assertIn("&lt;script&gt;fixture()&lt;/script&gt;",body)
                self.assertEqual(html.count("<time datetime="),1)
                self.assertIn('rel="canonical" href="'+url+'"',html)
                schema=[obj for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>',html,re.S) for obj in (lambda x:x if isinstance(x,list) else [x])(json.loads(raw))]
                article=next(obj for obj in schema if obj.get("@type")=="Article")
                self.assertEqual(article["author"]["name"],"QA author")
                self.assertEqual(article["headline"],original["title"])
                self.assertEqual(article["mainEntityOfPage"],url)
                self.assertNotEqual(article["datePublished"],article["dateModified"])
                self.assertIn(url,self.client.get("/sitemap.xml",base_url=self.base).get_data(as_text=True))
                with open_content(path) as db:
                    self.assertEqual(dict(db.execute("SELECT * FROM articles WHERE id=?",(original["id"],)).fetchone()),original)
                    save_article(db,original["id"],{**original,"revision":str(original["revision"]),"body":"## Heading\r\nParagraph\r\rSecond"})
                    stored=db.execute("SELECT body FROM articles WHERE id=?",(original["id"],)).fetchone()[0]
                    self.assertEqual(stored,"## Heading\nParagraph\n\nSecond")
                self.assertEqual(article_blocks(stored,True),[("h2","Heading"),("p","Paragraph"),("p","Second")])
                self.assertEqual(article_blocks(stored,False),[("p","## Heading\nParagraph"),("p","Second")])

    def test_guide_assets_and_content_failure_isolation(self):
        import sqlite3
        from unittest.mock import patch
        guide=self.client.get("/guide/",base_url=self.base)
        self.assertEqual(guide.status_code,200)
        for name in ("obs","destinations","chat"):
            path="/static/site-guide/"+name+".webp"
            self.assertNotIn(path,guide.get_data(as_text=True))
            self.assertEqual(self.client.get(path,base_url=self.base).mimetype,"image/webp")
        with patch("app.init_content",side_effect=sqlite3.OperationalError("fixture")):
            init_db()
        self.assertEqual(self.client.get("/login",base_url=self.base).status_code,200)
if __name__=="__main__":unittest.main()
