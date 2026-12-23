"""Real browser layout/navigation check with an isolated, synthetic dairy.
Run: CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v470_compact_navigation_browser.py
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    farmers = [dict(id=n, code=str(n), name=f'Test farmer {n}', center_name='Centre',
                    phone='9876543210', bachat_per_litre=2, difference_per_litre=0.5,
                    term_interest_rate=None, center_id=1, milk_category='COW1') for n in (1, 10, 11, 100, 2, 3, 4, 5, 6, 7, 8, 9)]
    invites = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,
                                     args=['--no-sandbox'])
        context = browser.new_context(viewport={'width': 360, 'height': 800}, service_workers='block')
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda err: errors.append(str(err)))

        def route(r):
            url = urlsplit(r.request.url)
            p, q = url.path, parse_qs(url.query)
            if not p.startswith('/api/'):
                f = ROOT / ('index.html' if p in ('/', '/owner/') else p.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404, body='missing')
            data = {}
            if p == '/api/auth/me':
                data = {'role': 'OWNER', 'user': {'id': 1, 'name': 'Test'},
                        'dairy': {'id': 1, 'name': 'Synthetic dairy'}}
            elif p == '/api/customers':
                data = farmers
            elif p == '/api/feed/products':
                data = []
            elif p.endswith('/centers'):
                data = {'centers': [{'id': 1, 'name': 'Centre'}]}
            elif p.endswith('/farmer-register'):
                search = q.get('q', [''])[0]
                rows = [f for f in farmers if not search or (f['code'] == search if search.isdigit()
                         else search.lower() in f['name'].lower())]
                offset=int(q.get('offset',['0'])[0]); limit=int(q.get('limit',['7'])[0]); data = {'total': len(rows), 'rows': rows[offset:offset+limit], 'next_offset': offset+limit if len(rows)>offset+limit else None}
            elif p.endswith('/invite'):
                invites.append(p)
                data = {'name': 'Test farmer 1', 'phone': '9876543210',
                        'url': 'https://example.invalid/invite'}
            elif p.endswith('/owner-summary'):
                data = {'incoming_litres': 63.5, 'incoming_amount': 2540, 'outgoing_litres': 0,
                        'outgoing_amount': 0, 'milk_margin': -2540, 'advance_outstanding': 0,
                        'month_billed_interest': 0, 'feed_sales_amount': 0, 'feed_sales_quantities': [],
                        'pending_review_count': 0, 'low_stock_count': 0}
            elif p.endswith('/register-recent'):
                data = {'count': 0, 'litres': '0', 'priced_count': 0, 'priced_amount': '0', 'rows': []}
            elif p.endswith('/pending-days'):
                data = {'days': []}
            elif p.endswith('/pending-entries'):
                data = {'rows': [], 'total_pending': 0}
            elif p.endswith('/centers-summary'):
                data = {'centers': []}
            elif p.endswith('/milk-sales/buyers'):
                data = {'buyers': []}
            elif p.endswith('/milk-sales'):
                data = {'rows': []}
            elif p.endswith('/payroll/workers'):
                data = {'workers': []}
            elif p.endswith('/owner/collectors'):
                data = {'collectors': []}
            elif p.endswith('/term-ledger/locked'):
                data={'periods':[]}
            elif p.endswith('/term-ledger/milk'):
                day=q.get('start',['2026-12-23'])[0]
                selected=q.get('farmer_id',[None])[0]
                data={'rows':[dict(id=f['id'],version=1,farmer_id=f['id'],code=f['code'],name=f['name'],center_id=1,date=day,shift='morning',milk_type='cow',litres='8.5',fat='4.2',snf='8.5',rate='40',amount='340',editable=True) for f in farmers if not selected or f['id']==int(selected)],'next_offset':None}
            elif p.endswith('/term-ledger/feed'):
                data = {'rows': [], 'next_offset': None}
            r.fulfill(json=data)

        page.route('http://localhost:8765/**', route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        page.goto('http://localhost:8765/owner/')
        page.locator('.v451-home-grid').wait_for()

        def header(title):
            page.wait_for_function("(title)=>document.querySelector('#pageTitle').textContent===title", arg=title)
            assert page.locator('#ownerPageBack').is_visible(), title
            assert not page.locator('.topbar .dairy-brand').is_visible(), title
            assert not page.locator('#langButton').is_visible(), title
            assert not page.locator('.topbar [data-action=logout]').is_visible(), title
            assert page.locator('.topbar').evaluate("(el)=>getComputedStyle(el).backgroundColor") == 'rgb(18, 59, 43)', title

        def widths():
            for w in (320, 360, 390, 720, 1024, 1440):
                page.set_viewport_size({'width': w, 'height': 800})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), w
            page.set_viewport_size({'width': 360, 'height': 800})

        assert page.locator('.topbar .dairy-brand').is_visible()
        assert not page.locator('#ownerPageBack').is_visible()
        page.locator('#mobileNav [data-action=mobileMenu]').click()
        header('Management')
        page.locator('#view [data-page=customers]').click()
        page.locator('#farmerRegisterBody tr').first.wait_for()
        header('Farmers')
        assert page.locator('#farmerRegisterBody tr').count() == 7
        page.locator('#farmerRegisterMore').click()
        page.wait_for_function("document.querySelectorAll('#farmerRegisterBody tr').length===5")
        page.locator('#farmerRegisterPrev').click()
        page.wait_for_function("document.querySelectorAll('#farmerRegisterBody tr').length===7")
        assert page.locator('#view [data-action=newCustomer]').is_visible()
        assert not page.locator('.topbar [data-action=newCustomer]').count()
        assert not page.locator('#view [data-action*=Excel]').count()
        assert page.locator('.farmer-register-row').first.locator('[data-action=shareAccount]').inner_text() == ''
        assert page.locator('.farmer-register-row').first.locator('[data-action=shareAccount] svg').count() == 1
        widths()
        page.locator('#customerSearch').fill('1')
        page.wait_for_function("document.querySelectorAll('#farmerRegisterBody tr').length===1")
        assert page.locator('#farmerRegisterBody .v469-farmer-roll').inner_text() == '1'
        # Replace only the launch adapter: assert one invite + correct WhatsApp URL, without contacting WhatsApp.
        page.evaluate("""window.DairyAIWhatsApp={reserveShare:()=>null,launchShare:(tab,url)=>{window.testShare=url;return true;},cancelShare:()=>{}}""")
        page.locator('[data-action=shareAccount]').click()
        page.wait_for_function("window.testShare?.startsWith('https://wa.me/919876543210?')")
        assert len(invites) == 1
        page.locator('#ownerPageBack').click()
        header('Management')
        page.locator('#view [data-page=peopleWorkers]').click()
        page.locator('#peopleWorkerSearch').wait_for()
        header('Collectors & staff')
        assert page.locator('#view [data-action=workerAdd]').count() == 1
        widths()
        page.locator('#ownerPageBack').click()
        header('Management')
        page.locator('#ownerPageBack').click()
        page.locator('.v451-home-grid').wait_for()
        assert page.locator('.topbar .dairy-brand').is_visible()
        page.locator('.incoming').click()
        page.locator('#quickRoll').wait_for()
        page.locator('#quickRoll').evaluate('(e)=>e.blur()')
        header('Milk purchase')
        assert page.locator('.milk-work-tabs [role=tab]').count() == 3
        widths()
        page.locator('[data-action=openTermLedger]').click()
        page.locator('#v471HistoryLanding [data-history-day]').first.wait_for()
        assert page.locator('#v471HistoryLanding .v471-history-row').count()<=7
        page.locator('#v471HistoryLanding [data-history-shift=morning]').first.click()
        page.locator('#compactTermRows tr[data-term-key]').first.wait_for()
        assert page.locator('#compactTermRows tr[data-term-key]').count()==len(farmers)
        assert not page.locator('#compactTermSearch').is_visible()
        assert not page.locator('#v471TermPager').is_visible()
        if os.environ.get('V472_SCREENSHOTS'):page.screenshot(path='/tmp/v472-owner-shift.png')
        assert page.locator('#compactTermRows input:visible').count()==0
        assert '40' in page.locator('#compactTermRows').inner_text()
        widths()
        page.locator('#v472OpenRegister').click()
        page.locator('#compactTermSearch').fill('1')
        page.locator('#compactTermSearch').press('Enter')
        page.locator('#compactTermRows input[data-term-field=litres]:visible').wait_for()
        assert page.locator('#compactTermRows tr[data-term-key]').count()==1
        assert page.locator('#compactTermRows input[data-term-field=litres]').evaluate('(e)=>e===document.activeElement')
        page.locator('#compactTermRows input[data-term-field=litres]').press('Enter')
        assert page.locator('#compactTermRows input[data-term-field=fat]').evaluate('(e)=>e===document.activeElement')
        if os.environ.get('V472_SCREENSHOTS'):page.screenshot(path='/tmp/v472-owner-register.png')
        page.locator('#v472BackToList').click()
        page.locator('#v471HistoryBack').click(timeout=5000)
        page.locator('#v471HistoryLanding [data-landing-mode=farmer]').click()
        page.locator('#v471HistorySearch').fill('1')
        assert page.locator('[data-history-farmer]').count()==1
        page.locator('#ownerPageBack').click()
        page.wait_for_function("['milk','home'].includes(document.querySelector('#view').dataset.ownerPage)")
        if page.locator('#view').get_attribute('data-owner-page')=='milk':
            page.locator('#quickRoll').wait_for()
            page.locator('#quickRoll').evaluate('(e)=>e.blur()')
            page.locator('#ownerPageBack').click()
        page.locator('.v451-home-grid').wait_for()
        page.locator('.outgoing').click()
        page.locator('#milkSaleForm').wait_for()
        header('Milk sales')
        assert page.locator('.milk-work-tabs [role=tab]').count() == 2
        widths()
        page.locator('#ownerPageBack').click()
        page.locator('.v451-feed-card').click()
        page.locator('[data-action=feedTab][data-value=sales]').wait_for()
        header('Cattle Feed')
        widths()
        page.locator('#ownerPageBack').click()
        page.locator('.v451-home-grid').wait_for()
        # Marathi is the production default; check the actual localized title and compact register.
        page.locator('#langButton').click()
        page.locator('.v451-home-grid').wait_for()
        page.locator('#mobileNav [data-action=mobileMenu]').click()
        header('व्यवस्थापन')
        page.locator('#view [data-page=customers]').click()
        page.locator('#farmerRegisterBody tr').first.wait_for()
        header('शेतकरी')
        assert 'शेतकरी जोडा' in page.locator('#view [data-action=newCustomer]').inner_text()
        widths()
        assert not errors, errors
        browser.close()
        print('v472 owner directory paging, continuous shift, exact history search, rate/amount, keyboard and layout passed at 320–1440 px.')


if __name__ == '__main__':
    main()
