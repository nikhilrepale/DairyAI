"""Collector fast feed register in isolated Chromium."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_v500_register_browser import FARMERS, PRODUCTS

ROOT=Path(__file__).resolve().parents[1]

def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/tmp/chromium'),args=['--no-sandbox','--single-process'])
        ctx=browser.new_context(viewport={'width':360,'height':800},service_workers='block')
        page=ctx.new_page()
        errors=[];page.on('pageerror',lambda e:errors.append(e.stack))
        def route(r):
            path=urlsplit(r.request.url).path
            if not path.startswith('/api/'):
                f=ROOT/('ecosystem/collector.html' if path=='/collector/' else path.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
            data={}
            if path=='/api/v3/me':data={'role':'COLLECTOR','user_id':2,'dairy_id':1}
            elif path.endswith('/offline/bootstrap'):data={'dairy_id':1,'user_id':2,'center':{'id':1,'name':'Main'},'farmers':FARMERS,'next_cursor':None}
            elif path.endswith('/collector/register'):data={'rows':[],'next_cursor':None}
            elif path.endswith('/shift/progress'):data={'farmers':[],'locked':False}
            elif path.endswith('/collector/feed-products'):data={'products':[dict(id=p['id'],name=p['product_name'],unit=p['unit'],price=p['selling_price'],available='100',sales_count=p['sales_count']) for p in PRODUCTS]}
            elif path.endswith('/collector-history'):data={'rows':[],'next_offset':None}
            elif path.endswith('/today-counts'):data={'feed':0,'milk':0}
            elif path.endswith('/baselines'):data={'rows':[]}
            elif path.endswith('/quantity-warning'):data={'warning':False}
            return r.fulfill(json=data)
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai-install-choice-v463-collector','later');")
        page.goto('http://localhost:8765/collector/')
        page.locator('[data-collector-view=feed]').first.click()
        page.locator('.v509-feed-card[data-v487-feed-tab=quick]').click()
        page.locator('#v487CollectorFeedQuickForm .v500-product-chips').wait_for()
        assert page.locator('#v487CollectorFeedQuickForm .v500-product-chips [data-product]').all_text_contents()==['High','Medium','Common']
        page.locator('#v487CollectorFeedQuickForm [data-field=roll]').fill('10')
        assert 'Farmer Ten' in page.locator('#v487CollectorFeedQuickForm .v487-roll-name').inner_text()
        page.locator('#v487CollectorFeedDay [data-feed-day="-1"]').click()
        page.locator('#v487CollectorFeedQuickForm [data-field=roll]').wait_for()
        page.locator('[data-v487-feed-tab=history]').click()
        page.locator('[data-feed-history-day]').first.wait_for()
        page.locator('[data-feed-history-day]').first.click()
        page.locator('#v487CollectorFeedBatch [data-field=roll]').wait_for()
        page.locator('#v500CollectorFeedBack').click()
        page.locator('[data-v487-feed-mode=farmer]').click()
        page.locator('#v500FeedRoll').fill('10')
        page.locator('#v500FeedRoll').press('Enter')
        page.locator('#v487FeedFarmerRoll').wait_for()
        assert 'Farmer Ten' in page.locator('#v487FeedFarmerName').inner_text()
        assert page.locator('.v500-feed-dates button').count()>0
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
        assert not errors,errors
        browser.close()
    print('v500 collector ranked feed, direct roll lookup, date and farmer register verified')

if __name__=='__main__':main()
