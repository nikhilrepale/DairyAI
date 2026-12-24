"""Real mobile owner shell, isolated sample API. Run with CHROMIUM_PATH."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def main():
    calls=[];errors=[];rules=[]
    config=dict(rules=rules,groups=[dict(id=1,name='गाय २')],farmers=[dict(id=1,code='1',name='Sample Farmer',center_id=1)],
        centers=[dict(id=1,name='Centre')],charts=[],open_start='2026-12-21',term_end='2026-12-31',
        today='2026-12-24',basic_rules={'anamat':'अनामत','quantity':'लिटर घट'},ui={'basic':['anamat'],'mobile':['anamat']},standard_labels={'anamat':'अनामत'},presentation={},support_until=None)
    def route(r):
        path=urlsplit(r.request.url).path
        if not path.startswith('/api/'):
            f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
            return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
        data={}
        if path=='/api/auth/me':data={'role':'OWNER','user':{'id':1,'name':'Test'},'dairy':{'id':1,'name':'Synthetic Dairy'}}
        elif path in ('/api/customers','/api/feed/products') or path.endswith('/billing/history'):data=[]
        elif path.endswith('/centers'):data={'centers':[]}
        elif path.endswith('/owner-summary'):data={'incoming_litres':100,'incoming_amount':4200,'outgoing_litres':0,'outgoing_amount':0,'milk_margin':None,'advance_outstanding':0,'month_billed_interest':0,'pending_review_count':0,'feed_sales_quantities':[]}
        elif path=='/api/v2/rules':data=config
        elif path=='/api/v2/rules/draft':
            body=r.request.post_data_json;calls.append(('draft',body))
            data=dict(id=1,rule_key='test-rule',revision=1,status='DRAFT',**{k:body[k] for k in ('effective_from','definition')})
            rules.append(data)
        elif path=='/api/v2/rules/preview':
            body=r.request.post_data_json;calls.append(('preview',body))
            selected=bool(body['version_ids']);amount=4158 if selected else 4200
            detail=dict(credits=[['दूध रक्कम','4200']],finance_deductions=[dict(label='लिटर घट (1 लि.)',due='42',recovered='42',outstanding='0')] if selected else [],
                total_earnings='4200',total_deductions='42' if selected else '0',total_outstanding='0',payable=str(amount))
            lines=[dict(date=f'2026-12-{i}',session=shift,litres=5,rate=42,fat=3.5,snf=8.5,amount=210,milk_type='cow') for i in range(22,32) for shift in ('morning','evening')]
            data=dict(bill=dict(start='2026-12-22',end='2026-12-31',litres=100,billable_litres=99 if selected else 100,payable=amount,milk_lines=lines,bill_breakdown=detail),chart_name='नमुना ₹42',original_amount=4200,owner_reserve=0,activation_digests={'1':'fixture-digest'} if selected and rules[0]['status']=='DRAFT' else {})
        elif path=='/api/v2/rules/activate/1':
            calls.append(('activate',r.request.post_data_json));rules[0]['status']='ACTIVE';data=rules[0]
        elif r.request.method!='GET':raise AssertionError('Unexpected write: '+path)
        return r.fulfill(json=data)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or '/usr/bin/chromium',args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':360,'height':800},service_workers='block')
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        page.goto('http://localhost:8765/owner/')
        page.locator('.v451-home-grid').wait_for(timeout=15000)
        page.evaluate("go('rules')")
        page.locator('[data-br=new]').click()
        page.locator('[name=name]').fill('लिटर घट')
        page.locator('[data-br=step-next]').click()
        page.locator('[name=kind]').select_option('QUANTITY')
        assert page.locator('[name=operator]').input_value()=='RATIO'
        page.locator('[name=amount]').fill('1')
        page.locator('[data-br-form=rule] button[type=submit]').click()
        page.locator('[data-br="activate:1"]').wait_for()
        assert calls[0][1]['definition']['base_litres']=='100'
        assert page.locator('.br-receipt table').first.locator('tbody').count()==10
        for w in (320,360,390,720,1440):
            page.set_viewport_size({'width':w,'height':800})
            assert page.locator('.br-workspace').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'),w
        page.set_viewport_size({'width':360,'height':800})
        page.locator('[name=version_ids]').uncheck()
        page.locator('.br-receipt').wait_for()
        assert not page.locator('[data-br="activate:1"]').count()
        page.locator('[name=version_ids]').check()
        page.locator('[data-br="activate:1"]').click()
        page.locator('.br-tag').get_by_text('सक्रिय',exact=True).wait_for()
        assert calls[-1]==('activate',{'digest':'fixture-digest'})
        assert not errors,errors
        browser.close()
    print('v488 mobile rules: draft, live 10-day bill, selection, approval, responsive screen passed')

if __name__=='__main__':main()
