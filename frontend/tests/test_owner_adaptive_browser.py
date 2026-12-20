"""Run: python frontend/tests/test_owner_adaptive_browser.py
Requires Python Playwright + Chromium (playwright install chromium), or set CHROMIUM_PATH.
Uses synthetic responses; never writes to a real dairy, and requires no running API.
"""
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    html = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S)
    html = re.sub(r'<link\b[^>]*>', '', html)
    with sync_playwright() as playwright:
        options = {'headless': True}
        if os.environ.get('CHROMIUM_PATH'):
            options['executable_path'] = os.environ['CHROMIUM_PATH']
        browser = playwright.chromium.launch(**options)
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_content(html)
        for filename in ['styles.css', 'owner-mobile-v364.css', 'remembered-login.css',
                         'scan-review-v328.css', 'owner-adaptive.css']:
            page.add_style_tag(content=(ROOT / filename).read_text(encoding='utf-8'))
        page.evaluate('''() => {
          const storage = (initial) => { const values = {...initial}; return {
            getItem:k=>values[k]??null, setItem:(k,v)=>values[k]=String(v), removeItem:k=>delete values[k]
          }; };
          Object.defineProperty(window,'sessionStorage',{value:storage({dairyai_token:'fixture'})});
          Object.defineProperty(window,'localStorage',{value:storage({dairyai_language:'en'})});
          window.confirm=()=>true;
          const day = new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
          const farmer={id:1,code:'1',name:'Test Farmer',center_id:1,center_name:'Centre 1',village:'Test village',advance_outstanding:'100'};
          window.fixtureRequests=[];
          window.fetch=async (url,opts={})=>{
            const path=String(url).split('?')[0];window.fixtureRequests.push({path,method:opts.method||'GET',body:opts.body||null});
            let data={};
            if(path==='/api/auth/me')data={role:'OWNER',user:{name:'Test'},dairy:{name:'Test Dairy'}};
            else if(path==='/api/customers')data=[farmer];
            else if(path.endsWith('/term'))data={total_litres:'25',total_amount:'1000',total_entries:2,farmers:[{farmer_id:1,code:'1',name:'Test Farmer',litres:'25',amount:'1000',days:{[day]:{litres:'25',amount:'1000'}}}]};
            else if(path.endsWith('/centers-summary'))data={centers:[{id:1,name:'Centre 1',check:1,ready:0}],unassigned:{check:0}};
            else if(path.endsWith('/register'))data={rows:[{id:2,farmer_id:1,code:'1',name:'Test Farmer',center_id:1,shift:'morning',litres:'25',fat:'4.2',snf:'8.5',rate:'40',amount:'1000',volume_baseline:10,version:1,date:day,milk_type:'cow'}],history:{},next_cursor:null};
            else if(path.endsWith('/payroll/runs'))data={runs:[]};
            else if(path.endsWith('/centers'))data={centers:[{id:1,name:'Centre 1'}]};
            else if(path.includes('/term/farmer/'))data={farmer,rows:[]};
            else if(path.endsWith('/farmer-register'))data={rows:[farmer],total:1,next_offset:null};
            else if(path==='/api/rate-charts/current')data={chart:{id:1,name:'Test chart',milk_type:'cow',effective_from:day,match_policy:'EXACT_MATCH',chart_type:'FAT_SNF_MATRIX',status:'ACTIVE',entries:[{fat_value:'4',snf_value:'8',rate:'40'},{fat_value:'4.2',snf_value:'8',rate:'42'}]}};
            else if(path.endsWith('/preview'))data={rate_per_litre:'40',amount:'1000'};
            else if(path.endsWith('/manual'))data={created:true};
            else if(path==='/api/feed/products')data=[];
            else if(path==='/api/feed/dashboard')data={products:[],low_stock_alerts:[],total_inventory_value:0};
            else if(path.endsWith('/term-ledger/feed'))data={rows:[{item_id:1,sale_id:1,date:day,code:'1',name:'Test Farmer',product:'Feed',unit:'BAG',quantity:1,price:100,line_total:100,editable:true}],next_offset:null};
            else if(path==='/api/v2/advances')data=[{customer_id:1,principal:'200',outstanding:'100',installment:'10',term_interest_rate:null}];
            return {ok:true,status:200,headers:new Headers(),json:async()=>data};
          };
        }''')
        page.add_script_tag(content=(ROOT / 'app.js').read_text(encoding='utf-8'))
        page.locator('.owner-term-mobile').wait_for()
        for width in [360, 390, 430, 720, 768, 1024, 1366, 1920]:
            page.set_viewport_size({'width': width, 'height': 844})
            assert page.locator('.owner-term-mobile').is_visible() == (width <= 720), width
            assert page.locator('.owner-term-desktop').is_visible() == (width > 720), width
            assert page.locator('#mobileNav').is_visible() == (width <= 720), width
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), ('home overflow', width, page.evaluate('document.documentElement.scrollWidth'))
        page.set_viewport_size({'width': 390, 'height': 844})
        assert page.locator('#mobileNav button').count() == 3
        page.locator('#ownerTermMobile summary').click()
        assert page.locator('.owner-term-card').is_visible()
        page.locator('#sentTermSearch').fill('missing')
        assert not page.locator('.owner-term-card').is_visible()
        page.locator('#sentTermSearch').fill('Test')
        page.locator('.owner-term-card').click()
        page.locator('#dialog').wait_for()
        page.locator('#dialog [data-action=close]').click()
        page.locator('#ownerMoreTop').click()
        page.locator('[data-category=business]').click()
        assert page.locator('#mobileMoreItems [data-page=feed]').is_visible()
        page.locator('[data-action=mobileMenuClose]').click()
        page.locator('.home-action[data-action=openCheck]').click()
        row = page.locator('[data-workflow-row]')
        row.wait_for()
        assert row.evaluate('(e)=>getComputedStyle(e).display') == 'table-row'
        assert row.locator('[data-cell=litres]').input_value() == '25'
        row.locator('[data-cell=fat]').fill('4.5')
        page.set_viewport_size({'width': 1366, 'height': 844})
        assert row.evaluate('(e)=>getComputedStyle(e).display') == 'table-row'
        assert row.locator('[data-cell=fat]').input_value() == '4.5'
        page.set_viewport_size({'width': 390, 'height': 844})
        assert row.locator('[data-cell=fat]').input_value() == '4.5'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), ('review overflow', page.evaluate('document.documentElement.scrollWidth'))
        page.locator('#mobileNav [data-page=milk]').click()
        page.locator('#quickRoll').wait_for()
        assert page.locator('#quickCenter').input_value() == '1'
        page.locator('#quickRoll').fill('1')
        page.locator('#quickLitres').fill('12.5')
        page.locator('#quickFat').fill('4.2')
        page.locator('#quickSnf').fill('8.5')
        page.locator('#quickMilkForm [type=submit]').click()
        page.locator('#milkLocalReceipt').wait_for()
        assert page.evaluate("fixtureRequests.some(r=>r.path.endsWith('/manual')&&r.method==='POST'&&JSON.parse(r.body).quantity_litres==='12.5')")
        page.locator('#ownerMoreTop').click()
        page.locator('[data-category=people]').click()
        page.locator('#mobileMoreItems [data-page=customers]').click()
        page.locator('#ownerFarmerCards .record-card').wait_for()
        assert not page.locator('.farmer-register-scroll').is_visible()
        assert page.locator('#ownerFarmerCards').is_visible()
        page.locator('#ownerMoreTop').click()
        page.locator('[data-category=business]').click()
        page.locator('#mobileMoreItems [data-page=feed]').click()
        page.locator('[data-feed-id]').wait_for()
        assert page.locator('[data-feed-id]').evaluate('(e)=>getComputedStyle(e).display') == 'grid'
        page.locator('#ownerMoreTop').click()
        page.locator('[data-category=business]').click()
        page.locator('#mobileMoreItems [data-page=advances]').click()
        page.locator('.owner-advance-card').wait_for()
        page.locator('#ownerMoreTop').click()
        page.locator('[data-category=business]').click()
        page.locator('#mobileMoreItems [data-page=rates]').click()
        page.locator('#ownerRateValue').wait_for()
        assert not page.locator('#studioScroll').is_visible()
        page.locator('#ownerRateFat').select_option('4.2')
        assert page.locator('#ownerRateValue').input_value() == '42'
        page.locator('#ownerRateValue').fill('45')
        page.locator('#ownerRateMatrixToggle').click()
        assert page.locator('#studioScroll').is_visible()
        assert page.locator('[data-studio-rate][data-fat="4.2"][data-snf="8"]').input_value() == '45'
        page.set_viewport_size({'width':1366,'height':844})
        assert page.locator('[data-studio-rate][data-fat="4.2"][data-snf="8"]').input_value() == '45'
        page.locator('[data-studio-rate][data-fat="4.2"][data-snf="8"]').fill('46')
        page.set_viewport_size({'width':390,'height':844})
        assert page.locator('#ownerRateValue').input_value() == '46'
        assert not errors, errors
        browser.close()
    print('PASS adaptive owner shell, eight widths, farmer search/details, mobile navigation, review resize, manual save payload, farmer/feed/advance cards and shared rate draft (mock API).')


if __name__ == '__main__':
    main()
