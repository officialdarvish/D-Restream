"""Chromium geometry assertions for rendered production templates."""
import sys,threading
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def main():
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=sys.argv[1]))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    count=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page()
        for tier in ("none","bronze","silver","gold","platinum"):
            for lang in ("fa","en"):
                for width in (320,390,768,1280,1600):
                    page.set_viewport_size({"width":width,"height":1000})
                    page.goto(f"http://127.0.0.1:{server.server_port}/store-{tier}-{lang}.html",wait_until="load")
                    page.evaluate("document.fonts.ready")
                    page.evaluate("Promise.all([...document.querySelectorAll('.membership-art img')].map(img=>img.decode()))")
                    errors=page.evaluate("""({lang,tier})=>{
                        const issues=[],q=s=>document.querySelector(s),rect=e=>e.getBoundingClientRect(),css=e=>getComputedStyle(e);
                        const header=q('.premium-store-header'),active=q('.plan-current'),heading=q('.store-heading');
                        if(css(header).textAlign!=='start'||css(heading).textAlign!=='start'||css(active).textAlign!=='center')issues.push('header alignment');
                        for(const el of heading.querySelectorAll('h2,p,.plan-intro-kicker')){
                            if(css(el).textAlign!=='start')issues.push('heading text alignment');
                        }
                        for(const el of active.querySelectorAll('small,strong')){
                            if(css(el).textAlign!=='center')issues.push('active text alignment');
                        }
                        if(/[\u0660-\u0669\u06f0-\u06f9]/.test(document.querySelector('main').innerText))issues.push('non-Latin digits at initial render');
                        if(document.documentElement.dir!==(lang==='fa'?'rtl':'ltr'))issues.push('direction');
                        const cards=[...document.querySelectorAll('.premium-plans .membership-card')];
                        if(cards.length!==4)issues.push('card count');
                        if(document.querySelectorAll('.current-plan').length!==(tier==='none'?0:1))issues.push('active count');
                        for(const card of cards){
                            const r=rect(card);
                            for(const el of card.querySelectorAll('.membership-art,.plan-top,.rank-quota,.rank-bitrate,.plan-output,.plan-buy')){
                                const b=rect(el);if(b.left<r.left-1||b.right>r.right+1||b.top<r.top-1||b.bottom>r.bottom+1)issues.push('clipped '+el.className);
                            }
                        }
                        for(const a of cards)for(const b of cards){
                            if(a===b||Math.abs(rect(a).top-rect(b).top)>1)continue;
                            for(const sel of ['.membership-art','h2','.rank-quota','.plan-buy']){
                                if(Math.abs(rect(a.querySelector(sel)).top-rect(b.querySelector(sel)).top)>2)issues.push('misaligned '+sel);
                            }
                            if(Math.abs(rect(a).height-rect(b).height)>2)issues.push('unequal card height');
                        }
                        const quota=q('[data-plan-quota]');
                        if(Boolean(quota)!==(tier!=='none'))issues.push('quota visibility');
                        if(quota){
                            if(quota.querySelectorAll('.quota-metric').length!==3||quota.querySelectorAll('.quota-metric-icon svg').length!==3)issues.push('quota metrics');
                            const qr=rect(quota);
                            for(const el of quota.querySelectorAll('.quota-metric,.quota-metric-icon,.quota-metric-content,.quota-progress-wrap,.quota-buy')){
                                const b=rect(el);if(b.left<qr.left-1||b.right>qr.right+1||b.top<qr.top-1||b.bottom>qr.bottom+1)issues.push('quota clipping '+el.className);
                            }
                            if(quota.querySelector('progress').max<=0)issues.push('invalid progress');
                            if(quota.querySelector('[data-quota-warning]').hidden!==(tier!=='gold'))issues.push('quota warning');
                            window.DRestreamQuota({total:200000000000,used:100000000000,remaining:100000000000});
                            if(quota.querySelector('[data-quota-remaining]').textContent!=='100.000'||quota.querySelector('[data-quota-used]').textContent!=='100.000'||quota.querySelector('[data-quota-percent]').textContent!=='50.0'||quota.querySelector('[data-quota-total]').textContent!=='200')issues.push('quota Latin digits after live refresh');
                            if(quota.querySelector('progress').value!==100000000000||quota.dataset.exhausted!=='0'||!quota.querySelector('[data-quota-warning]').hidden)issues.push('quota live refresh');
                        }
                        return issues;
                    }""",{"lang":lang,"tier":tier})
                    assert not errors,(tier,lang,width,errors)
                    count+=1
        # Exercise the actual live renderers with representative API data.
        page.route("**/api/media-usage**",lambda route:route.fulfill(json={
            "today":"2026-12-05","selected":"2026-12-05","coverage":"2026-11-26","updated":1796464800,
            "lifetime":{"ingress":1234500000,"egress":2000000000},
            "days":[{"day":"2026-11-26","ingress":1000000000,"egress":2000000000},{"day":"2026-12-05","ingress":1234500000,"egress":2000000000}]
        }))
        page.route("**/api/my-stream/outputs",lambda route:route.fulfill(json={
            "destinations":{"1":{"state":"sending","kbps":1234.5,"fps":60}},
            "quota":{"total":200000000000,"used":100000000000,"remaining":100000000000}
        }))
        for lang in ("fa","en"):
            for view in ("home","profile","stream"):
                page.set_viewport_size({"width":390,"height":1000})
                page.goto(f"http://127.0.0.1:{server.server_port}/{view}-bronze-{lang}.html",wait_until="load")
                assert page.locator("[data-plan-quota] .quota-metric").count()==3,(view,lang)
                assert page.locator("[data-plan-quota] .quota-metric-icon svg").count()==3,(view,lang)
                if view=="home":
                    page.wait_for_function("document.querySelector('#usage-life-in').textContent.includes('1.23')")
                    page.wait_for_function("document.querySelector('#overview-count').textContent==='1'")
                    assert page.locator("#usage-life-in").inner_text()=="1.23 GB",(lang,view)
                    assert page.locator("#overview-bitrate").inner_text()=="1,234.5 kbps",(lang,view)
                    assert page.locator("#usage-selected").inner_text()!="—"
                assert not any(0x660<=ord(c)<=0x669 or 0x6f0<=ord(c)<=0x6f9 for c in page.locator("main").inner_text()),(view,lang)
                count+=1
        # Actual auth failures, dynamic form validation and JSON failure rendering.
        for lang in ("fa","en"):
            page.goto(f"http://127.0.0.1:{server.server_port}/auth-error-{lang}.html",wait_until="load")
            assert page.locator(".dr-notice-stack .dr-notice").count()==1
            assert not page.locator(".auth-card .auth-alert-error").is_visible()
            page.locator(".dr-notice-close").click()
            assert page.locator(".dr-notice-stack .dr-notice").count()==0
            page.goto(f"http://127.0.0.1:{server.server_port}/store-none-{lang}.html",wait_until="load")
            page.evaluate("""() => {
                const f=document.createElement('form'); f.id='qa-notice-form'; f.method='post'; f.action='/admin/prices';
                const i=document.createElement('input');i.name='test';i.required=true;f.append(i);
                const b=document.createElement('button');b.textContent='Submit';f.append(b);document.querySelector('main').append(f);
            }""")
            page.wait_for_function("document.querySelector('#qa-notice-form').noValidate")
            page.locator("#qa-notice-form button").click()
            assert page.locator(".dr-notice-stack .dr-notice").count()==1
            assert page.locator("#qa-notice-form input").evaluate("(el)=>document.activeElement===el")
            page.locator(".dr-notice-close").click()
            page.route("**/admin/prices",lambda route:route.fulfill(status=400,json={"error":"qa_error","message":"QA validation error","action":"/profile"}))
            page.locator("#qa-notice-form input").fill("valid")
            previous=page.url
            page.locator("#qa-notice-form button").click()
            page.locator(".dr-notice-stack .dr-notice-text p").filter(has_text="QA validation error").wait_for()
            assert page.url==previous
            assert page.locator(".dr-notice-action").get_attribute("href")=="/profile"
            page.locator(".dr-notice-close").click()
            page.unroute("**/admin/prices")
            page.evaluate("window.DRestreamIncident('qa-incident','QA incident')")
            page.locator(".dr-notice-close").click()
            page.evaluate("window.DRestreamIncident('qa-incident','QA incident')")
            assert page.locator(".dr-notice-stack .dr-notice").count()==0
            page.evaluate("window.DRestreamRecovered('qa-incident');window.DRestreamIncident('qa-incident','QA incident')")
            assert page.locator(".dr-notice-stack .dr-notice").count()==1
        print("PASS: localized auth, form validation, AJAX error, dismissal and incident deduplication")
        for lang in ("fa","en"):
            for width in (320,390,768,1280,1600):
                page.set_viewport_size({"width":width,"height":1000})
                page.goto(f"http://127.0.0.1:{server.server_port}/traffic-admin-{lang}.html",wait_until="load")
                page.evaluate("document.fonts.ready")
                assert page.locator(".tm-card").count()==4
                assert page.locator(".tm-card .tm-status.tm-on").count()==3
                assert page.locator(".tm-card .tm-status.tm-off").count()==1
                assert page.locator(".tm-card[data-gb='50']").locator(".tm-card-actions form button").is_disabled()
                assert page.locator(".tm-kpi").count()==4
                assert page.locator(".tm-card[data-gb='100'] [data-edit-trigger]").is_visible()
                for tone in ("green","blue","gold","purple"):
                    assert page.locator(".tm-card[data-tone="+tone+"]").count()==1
                assert page.locator(".tm-create form").is_visible()
                assert page.locator(".tm-card .tm-art-icon").count()==4
                trigger=page.locator(".tm-card[data-gb='100'] [data-edit-trigger]")
                trigger.click()
                editor=page.locator("[data-edit-host] form")
                editor.locator("[data-node-picker] summary").click()
                assert editor.locator("[name=gb]").input_value()=="100"
                assert editor.locator("[name=price]").input_value()=="150000"
                assert editor.locator("[data-selected-count]").inner_text()=="3"
                editor.locator("[data-select=none]").click()
                assert editor.locator("[data-selected-count]").inner_text()=="0"
                editor.locator("[data-select=all]").click()
                assert editor.locator("[data-selected-count]").inner_text()=="3"
                editor.locator("input[name=nodes]").first.uncheck()
                assert editor.locator("[data-selected-count]").inner_text()=="2"
                assert editor.locator("[data-selected-chips] > span").count()==2
                errors=page.evaluate("""() => {
                    const problems=[],root=document.querySelector('.tm-admin'),r=root.getBoundingClientRect();
                    for(const e of root.querySelectorAll('.tm-kpi,.tm-card,.tm-record,.tm-card-head,.tm-facts,.tm-scope,.tm-card-actions,.tm-editor,.tm-fields,.tm-node,.tm-input,.tm-status,.tm-node-toolbar,.tm-form-footer')){
                        if(!e.getClientRects().length)continue;
                        const b=e.getBoundingClientRect();
                        if(b.left<r.left-1||b.right>r.right+1||e.scrollWidth>e.clientWidth+2)problems.push(e.className);
                    }
                    if(root.scrollWidth>root.clientWidth+2)problems.push('root overflow');
                    return problems;
                }""")
                assert not errors,(lang,width,errors)
                assert page.locator("[data-edit-host]").is_visible()
                assert page.locator(".tm-list").evaluate("(e)=>{const cards=[...e.children];return cards.every(a=>cards.every(b=>Math.abs(a.offsetTop-b.offsetTop)>2||Math.abs(a.offsetHeight-b.offsetHeight)<=2));}")
                assert editor.locator("[name=gb]").evaluate("(e)=>getComputedStyle(e).backgroundImage==='none'")
                editor.locator("[name=price]").fill("987654")
                editor.locator("[data-cancel-edit]").click()
                assert not editor.is_visible()
                trigger.click()
                editor.locator("[data-node-picker] summary").click()
                assert editor.locator("[name=price]").input_value()=="150000"
                assert editor.locator("[data-selected-count]").inner_text()=="3"
                editor.locator("[data-select=none]").click()
                editor.locator("button[type=submit]").click()
                assert page.locator(".dr-notice-stack .dr-notice").count()==1
                page.locator(".dr-notice-close").click()
                assert not any(0x660<=ord(c)<=0x669 or 0x6f0<=ord(c)<=0x6f9 for c in page.locator(".tm-admin").inner_text()),(lang,width)
                count+=1
        print("PASS: traffic administration in both languages and five viewport sizes")
        # Exercise the real chat-only UI without upstream network or a login cookie.
        from pathlib import Path
        import time
        token="K"*43
        messages_path="/api/obs/dock/"+token+"/messages"
        for lang in ("fa","en"):
            for width in (320,768):
                test=browser.new_page(viewport={"width":width,"height":620})
                errors=[];requests=[];revoked=[False]
                test.on("pageerror",lambda e:errors.append(str(e)))
                test.on("request",lambda r:requests.append(r.url))
                def api(route):
                    if route.request.url.endswith(messages_path):
                        if revoked[0]:route.fulfill(status=404,json={"error":"dock_link_invalid"})
                        else:route.fulfill(json={"messages":[{"event_id":"one","sender":"viewer","content":"<script>safe text</script>","received":int(time.time())}]})
                    else:route.fulfill(json={"state":"live","viewers":12})
                test.route("**/api/**",api)
                def frame_route(route):
                    route.fulfill(status=200,content_type="text/html; charset=utf-8",body=(Path(sys.argv[1])/("kick-chat-"+lang+".html")).read_text(encoding="utf-8"))
                test.route("**/obs/dock/"+token+"/chat?*",frame_route)
                test.goto(f"http://127.0.0.1:{server.server_port}/audience-{lang}.html",wait_until="load")
                toggle=test.locator("[data-private-chat]")
                toggle.click()
                frame=test.frame_locator(".audience-chat iframe")
                frame.locator(".dock-message p").wait_for()
                assert frame.locator(".dock-message p").inner_text()=="<script>safe text</script>"
                assert frame.locator("#dock-count").count()==0
                assert not any(u.endswith("/api/obs/dock/"+token) for u in requests)
                assert frame.locator("body").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                toggle.click()
                assert test.locator(".audience-chat iframe").count()==0
                test.goto(f"http://127.0.0.1:{server.server_port}/kick-chat-{lang}.html",wait_until="load")
                test.locator(".dock-message").wait_for()
                test.goto(f"http://127.0.0.1:{server.server_port}/kick-combined-{lang}.html",wait_until="load")
                test.locator(".dock-message").wait_for()
                test.wait_for_function("document.querySelector('#dock-count').textContent==='12'")
                assert test.locator("iframe").count()==0
                assert not any("kick.com" in u for u in requests)
                assert test.locator("body").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                count+=1
                revoked[0]=True
                test.wait_for_function("document.querySelector('#dock-chat').children.length===0",timeout=10000)
                assert not errors,errors
                assert test.locator("#dock-chat-state").inner_text()==("لینک جدید را از پنل بگیرید" if lang=="fa" else "Get a new link from the panel")
                test.close();count+=1
        print("PASS: Kick chat-only and embedded panel chat, both languages, revocation and safe text")
        # Both account roles expose the exact direct developer URL without an external login.
        for lang in ("fa","en"):
            for name,expected in (("audience",1),("audience-owner",2)):
                for width in (320,1280):
                    page.set_viewport_size({"width":width,"height":900})
                    page.route("**/api/**",lambda route:route.fulfill(json={"state":"offline","viewers":0}))
                    page.goto(f"http://127.0.0.1:{server.server_port}/{name}-{lang}.html",wait_until="load")
                    links=page.locator("[data-kick-create]")
                    assert links.count()==expected
                    for link in links.all():
                        assert link.is_visible()
                        assert link.get_attribute("href")=="https://kick.com/settings/developer"
                        assert link.get_attribute("target")=="_blank"
                        assert "noopener" in link.get_attribute("rel")
                        assert link.evaluate("(e)=>e.scrollWidth<=e.clientWidth+2")
                    count+=1
        print("PASS: direct Kick developer setup links in both roles and languages")
        browser.close()
    server.shutdown()
    print(f"PASS: {count} Chromium layouts, all plan states and both languages")
if __name__=="__main__":main()
