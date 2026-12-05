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
                            if(quota.querySelector('progress').value!==100000000000||quota.dataset.exhausted!=='0'||!quota.querySelector('[data-quota-warning]').hidden)issues.push('quota live refresh');
                        }
                        return issues;
                    }""",{"lang":lang,"tier":tier})
                    assert not errors,(tier,lang,width,errors)
                    count+=1
        for lang in ("fa","en"):
            for view in ("home","profile","stream"):
                page.set_viewport_size({"width":390,"height":1000})
                page.goto(f"http://127.0.0.1:{server.server_port}/{view}-bronze-{lang}.html",wait_until="load")
                assert page.locator("[data-plan-quota] .quota-metric").count()==3,(view,lang)
                assert page.locator("[data-plan-quota] .quota-metric-icon svg").count()==3,(view,lang)
                count+=1
        browser.close()
    server.shutdown()
    print(f"PASS: {count} Chromium layouts, all plan states and both languages")
if __name__=="__main__":main()
