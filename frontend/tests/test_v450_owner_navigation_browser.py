"""Run with CHROMIUM_PATH=/usr/bin/chromium python frontend/tests/test_v450_owner_navigation_browser.py.
Uses the real UI and a synthetic, isolated API. Never contacts a dairy.
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,
                                    args=['--no-sandbox'])
        context = browser.new_context(viewport={'width': 360, 'height': 800},
                                      service_workers='block')
        page = context.new_page()
        errors, writes, requests = [], [], []
        sales = [{'id': 10, 'dispatch_date': '2026-01-01', 'buyer': 'Previous buyer', 'shift': 'evening', 'milk_type': 'cow', 'litres': '25', 'fat': '3.5', 'snf': '8.5', 'rate_per_litre': '43.5', 'amount': '1087.50', 'version': 1, 'chart_id': 2}]
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('dialog', lambda d: d.accept())

        def route(r):
            url = urlsplit(r.request.url)
            p, q = url.path, parse_qs(url.query)
            method = r.request.method
            if p.startswith('/api/'):
                requests.append((p, q, method))
                data = {}
                if p == '/api/auth/me':
                    data = {'role': 'OWNER', 'user': {'id': 1, 'name': 'Test'}, 'dairy': {'id': 1, 'name': 'Dairy'}}
                elif p in ('/api/customers', '/api/feed/products'):
                    data = []
                elif p.endswith('/centers'):
                    data = {'centers': [{'id': 1, 'name': 'Centre'}]}
                elif p.endswith('/owner-summary'):
                    day = q['day'][0]
                    rows = [x for x in sales if x['dispatch_date'] == day]
                    data = {'incoming_litres':'63.5', 'incoming_amount':'2540',
                            'outgoing_litres':sum(float(x['litres']) for x in rows),
                            'outgoing_amount':sum(float(x['amount']) for x in rows),
                            'milk_margin':sum(float(x['amount']) for x in rows)-2540,
                            'advance_outstanding':'10000', 'month_billed_interest':'125',
                            'feed_sales_amount':'2820', 'feed_sales_quantities':[
                                {'unit':'BAG', 'quantity':'2'}, {'unit':'KG','quantity':'5.5'}],
                            'pending_review_count':1, 'low_stock_count':1}
                elif p == '/api/feed/dashboard':
                    data = {'total_inventory_value':'100', 'products':[], 'low_stock_alerts':[{}]}
                elif p.endswith('/term-ledger/feed'):
                    data = {'rows':[], 'next_offset':None}
                elif p == '/api/v2/milk-sales/buyers':
                    data = {'buyers': list(dict.fromkeys(x['buyer'] for x in sales))}
                elif p == '/api/v2/milk-sales' and method == 'GET':
                    start, end = q.get('start', q['day'])[0], q.get('end', q['day'])[0]
                    data = {'rows':[x for x in sales if start <= x['dispatch_date'] <= end]}
                elif p.startswith('/api/v2/milk-sales/') and method == 'DELETE':
                    idx = int(p.rsplit('/', 1)[-1])
                    target = next(x for x in sales if x['id'] == idx)
                    assert q['expected_version'][0] == str(target['version'])
                    sales.remove(target)
                    writes.append((p, {'delete':idx}))
                    data = {'deleted':True}
                elif p == '/api/v2/milk-sales/preview':
                    data = {'chart_id':2, 'rate_per_litre':'43.5',
                            'amount':str(float(r.request.post_data_json['litres'])*43.5)}
                elif p.startswith('/api/v2/milk-sales') and method in ('POST', 'PUT'):
                    body = r.request.post_data_json
                    writes.append((p, body))
                    idx = int(p.rsplit('/', 1)[-1]) if method == 'PUT' else max((x['id'] for x in sales), default=0)+1
                    row = {**body, 'id':idx, 'chart_id':2, 'version':2 if method=='PUT' else 1,
                           'rate_per_litre':'43.5', 'amount':str(float(body['litres'])*43.5)}
                    if method=='PUT': sales[sales.index(next(x for x in sales if x['id']==idx))] = row
                    else: sales.append(row)
                    data = row
                elif p == '/api/rate-charts/current':
                    purpose = q.get('purpose',['PURCHASE'])[0]
                    if method == 'PUT':
                        writes.append((p, r.request.post_data_json))
                        data = {'id':3}
                    else:
                        data = {'chart':{'id':1 if purpose=='PURCHASE' else 2, 'purpose':purpose,
                                          'name':purpose, 'status':'ACTIVE', 'effective_from':'2026-12-04',
                                          'match_policy':'EXACT_MATCH', 'chart_type':'FAT_SNF_MATRIX',
                                          'milk_type':q.get('milk_type',['cow'])[0], 'version':1,
                                          'entries':[{'fat_value':f/10, 'snf_value':s/10,
                                                      'rate':40 if purpose=='PURCHASE' else 43.5}
                                                     for f in range(25,61) for s in range(70,91)]}}
                elif p.endswith('/register-recent'):
                    data = {'count':2,'litres':'12.5','priced_count':0,'priced_amount':'0',
                            'rows':[{'id':2,'request_id':'two','code':'2','name':'Farmer 2','litres':'5','fat':'3.5','snf':'8.5','rate':None,'amount':None},
                                    {'id':1,'request_id':'one','code':'1','name':'Farmer 1','litres':'7.5','fat':'3.6','snf':'8.5','rate':None,'amount':None}]}
                elif p.endswith('/pending-days'):
                    data = {'days':[]}
                elif p.endswith('/pending-entries'):
                    data = {'rows':[], 'total_pending':0}
                elif p.endswith('/centers-summary'):
                    data = {'centers':[]}
                r.fulfill(json=data)
                return
            f = ROOT / ('index.html' if p in ('/','/owner/') else p.lstrip('/'))
            if f.is_file(): r.fulfill(path=str(f))
            else: r.fulfill(status=404, body='missing')

        page.route('http://localhost:8765/**', route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        page.goto('http://localhost:8765/owner/')
        page.wait_for_function("document.querySelector('.incoming strong')?.textContent.includes('63.5')")
        assert page.locator('.incoming').get_attribute('title') == 'Milk entries'
        assert page.locator('.outgoing').get_attribute('title') == 'Sales records'
        assert '10,000' in page.locator('.v449-advance-box').inner_text()
        assert not any(p.endswith('/daily-summary') for p,_,_ in requests)

        def width_check():
            for width in (320,360,390,720,1024):
                page.set_viewport_size({'width':width,'height':800})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), width
            page.set_viewport_size({'width':360,'height':800})
        assert page.locator('.v451-home-card').count() == 4
        assert '2,820' in page.locator('.v451-feed-card').inner_text()
        assert '2 bags · 5.5 kg' in page.locator('.v451-feed-card').inner_text()
        assert page.locator('.v451-home-alert').count() == 2
        width_check()
        assert page.locator('.v450-home-route').count() == 0
        cards = page.locator('.dai-metric-card')
        for width, columns in ((320, 2), (360, 2), (390, 2), (768, 2), (1024, 2), (1280, 4), (1440, 4)):
            page.set_viewport_size({'width': width, 'height': 800})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), width
            grid = page.locator('.v451-home-grid')
            assert len(grid.evaluate('(e)=>getComputedStyle(e).gridTemplateColumns.split(" ")')) == columns
            assert cards.count() == 4
            for card in cards.all():
                assert card.bounding_box()['height'] >= 48
                assert card.evaluate('(e)=>e.scrollWidth <= e.clientWidth+1'), width
                assert card.locator('.dai-metric-value').evaluate('(e)=>e.scrollWidth <= e.clientWidth+1'), width
            assert grid.bounding_box()['height'] < 400, width
        page.set_viewport_size({'width': 360, 'height': 800})
        cards.first.focus()
        assert cards.first.evaluate('(e)=>getComputedStyle(e).outlineStyle') != 'none'
        page.locator('.v451-feed-card').click()
        page.locator('[data-action=feedTab][data-value=sales][aria-selected=true]').wait_for()
        page.locator('#mobileNav [data-page=home]').click()
        page.locator('[data-action=homeFeedStock]').click()
        page.locator('[data-action=feedTab][data-value=stock][aria-selected=true]').wait_for()
        page.locator('#mobileNav [data-page=home]').click()
        page.locator('.incoming').click()
        page.locator('#quickRoll').wait_for()
        assert page.locator('.milk-work-tabs [role=tab]').count()==3
        assert not page.locator('.milk-work-tabs [data-page=milkSales]').count()
        page.locator('#quickRegister [data-rank="0"]').wait_for()
        assert page.locator('#quickRegister [data-rank="1"]').is_visible()
        page.locator('#quickRoll').focus()
        page.set_viewport_size({'width':360,'height':390})
        page.wait_for_function("document.querySelector('#shell').classList.contains('owner-register-tight')")
        assert page.locator('#quickRegister [data-rank="0"]').is_visible()
        assert not page.locator('#quickRegister [data-rank="1"]').is_visible()
        page.wait_for_function("document.activeElement.getBoundingClientRect().bottom <= innerHeight")
        page.set_viewport_size({'width':360,'height':800})
        page.wait_for_function("!document.querySelector('#shell').classList.contains('owner-register-tight')")
        assert page.locator('#quickRegister [data-rank="1"]').is_visible()
        page.locator('#ownerPageBack').click()
        page.locator('.outgoing').click()
        page.locator('#milkSaleForm').wait_for()
        assert page.locator('.milk-work-tabs [role=tab]').count() == 2
        page.locator('#milkSaleBuyerPick option[value="Previous buyer"]').wait_for(state='attached')
        assert page.locator('#milkSaleBuyerPick').is_visible()
        width_check()
        page.locator('#milkSaleBuyerPick').select_option('Previous buyer')
        assert page.locator('#milkSaleBuyer').input_value()=='Previous buyer'
        assert not page.locator('#milkSaleBuyer').is_visible()
        page.locator('#milkSaleBuyerPick').select_option('')
        page.locator('#milkSaleBuyer').fill('Buyer A')
        page.locator('[data-action=milkSaleFormShift][data-value=morning]').click()
        page.locator('#milkSaleLitres').fill('30')
        page.locator('#milkSaleFat').fill('3.5')
        page.locator('#milkSaleSnf').fill('8.5')
        page.wait_for_function("document.querySelector('#milkSalePrice')?.textContent.includes('1,305')")
        page.locator('#milkSaleForm button[type=submit]').click()
        page.locator('#milkSaleHistory [data-rank="0"]').wait_for()
        page.wait_for_function("document.querySelector('#milkSaleLitres')?.value === ''")
        assert page.locator('#milkSaleBuyerPick').input_value()=='Buyer A'
        page.locator('[data-action=milkSaleAll]').click()
        page.locator('.v466-sale-card').first.wait_for()
        assert not page.locator('.v464-sale-table').is_visible()
        page.set_viewport_size({'width':1024,'height':800})
        assert page.locator('.v464-sale-table').is_visible()
        assert page.locator('.v464-sale-table th').all_inner_texts()==['Date','Shift','Buyer','Type','Litres','FAT','SNF','Rate ₹/L','Amount ₹','Actions']
        page.set_viewport_size({'width':360,'height':800})
        assert '1,305' in page.locator('#saleAllRows').inner_text()
        width_check()
        page.locator('#saleAllQuery').fill('missing')
        assert 'No records' in page.locator('#saleAllRows').inner_text()
        page.locator('#saleAllQuery').fill('Buyer A')
        page.locator('[data-action=milkSaleEdit]:visible').click()
        assert page.locator('#milkSaleLitres').input_value()=='30'
        page.locator('#milkSaleLitres').fill('31')
        page.locator('#milkSaleForm button[type=submit]').click()
        page.locator('.v466-sale-card').first.wait_for()
        assert '1,348.50' in page.locator('#saleAllRows').inner_text()
        assert page.locator('#saleAllQuery').input_value()=='Buyer A'
        page.locator('[data-action=milkSaleDeleteRow]:visible').click()
        page.wait_for_function("document.querySelector('#saleAllRows')?.textContent.includes('No records')")
        assert len(writes)==3
        page.locator('#ownerPageBack').click()
        page.wait_for_function("document.querySelector('.v464-margin strong')?.textContent.includes('2,540')")
        assert page.locator('.v464-margin-negative').count()==1

        page.locator('#mobileNav [data-action=mobileMenu]').click()
        page.locator('#view [data-page=rates]').click()
        page.locator('#studioScroll').wait_for()
        assert page.locator('[data-action=studioPurpose][data-value=PURCHASE]').get_attribute('aria-pressed')=='true'
        assert page.locator('#ownerRateValue').input_value()=='40'
        assert not page.locator('[data-action=chartScan],[data-action=studioFullScreen]').count()
        width_check()
        page.locator('[data-action=studioPurpose][data-value=SALE]').click()
        page.locator('#studioScroll').wait_for()
        assert page.locator('#ownerRateValue').input_value()=='43.5'
        page.locator('[data-action=studioGenerate]').click()
        assert page.locator('#generatorRate').input_value()=='43.5'
        assert page.locator('#studioRuleApply').is_disabled()
        assert not page.locator('#studioScroll').count()
        for field in page.locator('#studioRangeFat [data-range=step]').all(): field.fill('0.3')
        for field in page.locator('#studioRangeSnf [data-range=step]').all(): field.fill('0.2')
        assert page.locator('#studioRuleApply').is_enabled()
        assert '43.80' in page.locator('#studioRulePreview').inner_text()
        width_check()
        assert not any(p=='/api/rate-charts/current' for p,_ in writes)
        page.locator('[data-action=studioGenerateApply]').click()
        page.locator('#studioScroll').wait_for()
        assert page.locator('[data-studio-rate][data-fat="3.6"][data-snf="8.5"]').input_value()=='43.8000'
        assert len(writes)==3
        width_check()
        assert not errors, errors
        browser.close()
        print('v450 owner homepage, sale create/edit, chart isolation and non-publishing rate rules passed')


if __name__ == '__main__':
    main()
