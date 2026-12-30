import os
# Run directly with CHROMIUM_PATH and optional DAIRYAI_SCREENSHOTS.
from test_v514_home_browser import fixture
from playwright.sync_api import sync_playwright
from urllib.parse import urlsplit
from pathlib import Path
OUT=Path(os.getenv('DAIRYAI_SCREENSHOTS','/tmp/dairyai-v533-screens'));OUT.mkdir(parents=True,exist_ok=True)
PRODUCTS=[dict(id=1,product_name='Kandi',name='Kandi',unit='BAG',purchase_price='1200.00',selling_price='1220',available_quantity='115'),dict(id=2,product_name='हिरा',name='हिरा',unit='BAG',purchase_price='1795.00',selling_price='1680',available_quantity='50')]
FARMERS=[dict(id=12,code='1',name='सरिता पाटील',center_id=1,center_name='कनदगाव',milk_category='COW1',active=True),dict(id=13,code='5',name='गणेश जाधव',center_id=1,center_name='कनदगाव',milk_category='COW1',active=True)]
DAY='2026-12-29'
ROWS=[dict(id=1,item_id=1,sale_id=1,farmer_id=12,code='1',name='सरिता पाटील',center_id=1,date=DAY,product='हिरा',product_id=2,quantity='1',price='1680.00',line_total='1680.00',payment_mode='BILL',line_received_amount='0',line_bill_amount='1680',received_amount='0',bill_amount='1680',unit='BAG',editable=True,notice_state='SENT'),dict(id=2,item_id=2,sale_id=2,farmer_id=13,code='5',name='गणेश जाधव',center_id=1,date=DAY,product='Kandi',product_id=1,quantity='1',price='1220.00',line_total='1220.00',payment_mode='CASH',line_received_amount='500',line_bill_amount='720',received_amount='500',bill_amount='720',unit='BAG',editable=True,notice_state='SENT')]
def route(r):
 path=urlsplit(r.request.url).path
 if path.endswith('/version'):return r.fulfill(json={'release':'537','pwa_release':'537','schema_ready':True})
 if path=='/api/customers':return r.fulfill(json=FARMERS)
 if path=='/api/feed/products':return r.fulfill(json=PRODUCTS)
 if path=='/api/feed/dealers':return r.fulfill(json=[dict(id=1,name='समृद्धी ट्रेडर्स'),dict(id=2,name='पाटील ट्रेडर्स')])
 if path.endswith('/purchase-register/day'):return r.fulfill(json={'rows':[],'receipts':[],'total':0})
 if path.endswith('/term-ledger/feed'):return r.fulfill(json={'rows':ROWS,'count':2,'total':'2900','next_offset':None,'pending_count':0})
 if 'warning' in path:return r.fulfill(json={'rows':[]})
 return fixture(r)

def capture(page,name):
 page.wait_for_timeout(300)
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2'),page.evaluate('({scroll:document.documentElement.scrollWidth,width:innerWidth})')
 page.screenshot(path=str(OUT / (name+'.png')))
 print('Captured',name,flush=True)
if __name__=='__main__':
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
  for mobile in [False,True]:
   context=b.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,locale='en-GB',service_workers='block')
   page=context.new_page();errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
   page.route('http://localhost:8765/**',route)
   page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v463-owner','later');""")
   page.goto('http://localhost:8765/owner/')
   page.locator('.v451-home-card[data-page="feed"]').click()
   page.locator('[data-action=feedTab][data-value=saleHub]').click()
   page.locator('[data-action=feedTab][data-value=sales]').click()
   page.locator('#feedQuickForm').wait_for()
   name='mobile' if mobile else 'laptop'
   assert page.locator('#v529FeedEdit,#v517OpenSale').count()==0
   capture(page,'DairyAI_register_toolbar_'+name)
   if not mobile:
    page.locator('#feedQuickRoll').focus()
    page.keyboard.press('ArrowLeft')
    assert page.evaluate("document.activeElement.id==='feedQuickCentre'||document.activeElement._v513Select?.id==='feedQuickCentre'")
    page.keyboard.press('ArrowRight')
    assert page.locator('#feedQuickRoll').evaluate('(e)=>e===document.activeElement')
   # Circular product selection must wrap to its initial choice.
   first=page.locator('#feedQuickProduct').input_value()
   page.evaluate("document.querySelector('#feedQuickProduct')._v513Step(1);document.querySelector('#feedQuickProduct')._v513Step(1)")
   assert page.locator('#feedQuickProduct').input_value()==first
   def feed_field(id,txt):
    el=page.locator('#'+id)
    if mobile:
     el.focus();page.locator('[data-v513-key=clear]').click()
     for ch in txt:page.locator('[data-v513-key="'+ch+'"]').click()
    else:el.fill(txt)
   feed_field('feedQuickRoll','1')
   assert 'सरिता' in page.locator('#feedQuickName').inner_text()
   page.evaluate("document.querySelector('#feedQuickProduct').value='1'; document.querySelector('#feedQuickProduct').dispatchEvent(new Event('change',{bubbles:true}))")
   feed_field('feedQuickQty','1')
   assert page.locator('.v533-payment-modes').count()==0
   assert '₹1220' in page.locator('[data-v533-payment-result]').inner_text()
   feed_field('feedQuickPaymentAmount','500')
   assert page.locator('#feedQuickPaymentAmount').input_value()=='500'
   assert page.locator('[data-v533-payment-result]').inner_text().find('₹720')>=0
   if mobile:page.locator('[data-v513-key=close]').click()
   capture(page,'DairyAI_feed_split_'+name)
   # Only preview values; no real payment or notification.
   page.evaluate("state.feedTab='purchaseSetup';go('feed')")
   page.locator('#v521PurchaseSetup').wait_for()
   page.locator('#v521PurchaseDealer').select_option('1')
   capture(page,'DairyAI_purchase_setup_'+name)
   page.locator('#v521OpenRegister').click()
   page.locator('#stockQuickForm').wait_for()
   # Set draft via actual controls, using the shared keypad abstraction for mobile.
   def fill(el,txt):
    if mobile:
     el.focus();page.locator('[data-v513-key=clear]').click()
     for ch in txt:page.locator('[data-v513-key="'+ch+'"]').click()
    else:el.fill(txt)
   # Product selected by default; explicit product selection through canonical change for fixture.
   page.evaluate("document.querySelector('#stockQuickProduct').value='2'; document.querySelector('#stockQuickProduct').dispatchEvent(new Event('change',{bubbles:true}))")
   fill(page.locator('#stockQuickQty'),'50')
   if mobile:page.locator('[data-v513-key=next]').click();page.locator('[data-v513-key=next]').click()
   else:page.locator('#stockQuickForm button[type=submit]').click()
   page.wait_for_timeout(200)
   page.evaluate("document.querySelector('#stockQuickProduct').value='1'; document.querySelector('#stockQuickProduct').dispatchEvent(new Event('change',{bubbles:true}))")
   fill(page.locator('#stockQuickQty'),'40')
   if mobile:page.locator('[data-v513-key=next]').click();page.locator('[data-v513-key=next]').click()
   else:page.locator('#stockQuickForm button[type=submit]').click()
   page.wait_for_timeout(300)
   if mobile and page.locator('.v513-entry-keypad:not([hidden])').count():page.locator('[data-v513-key=close]').click()
   capture(page,'DairyAI_purchase_entry_'+name)
   page.locator('#v516Review').click()
   rows=page.locator('.v516-edit-sheet tbody tr')
   assert rows.count()==2,rows.count()
   q=rows.nth(0).locator('[data-v516-cell=quantity]');q.focus()
   if mobile:
    page.locator('[data-v513-key=right]').click()
    assert page.evaluate("document.activeElement.dataset.v516Cell==='purchase_rate'")
    page.locator('[data-v513-key=down]').click()
    assert page.evaluate("document.activeElement.closest('tr')===document.querySelectorAll('.v516-edit-sheet tbody tr')[1]")
    page.locator('[data-v513-key=left]').click()
    assert page.evaluate("document.activeElement.dataset.v516Cell==='quantity'")
    page.locator('[data-v513-key=up]').click()
    capture(page,'DairyAI_purchase_grid_keypad_mobile')
    page.locator('[data-v513-key=close]').click()
   else:
    page.keyboard.press('ArrowRight')
    assert page.evaluate("document.activeElement.dataset.v516Cell==='purchase_rate'")
    page.keyboard.press('ArrowDown')
    assert page.evaluate("document.activeElement.closest('tr')===document.querySelectorAll('.v516-edit-sheet tbody tr')[1]")
    page.keyboard.press('ArrowLeft');page.keyboard.press('ArrowUp')
    assert page.evaluate("document.activeElement.dataset.v516Cell==='quantity' && document.activeElement.closest('tr')===document.querySelector('.v516-edit-sheet tbody tr')")
   capture(page,'DairyAI_purchase_review_'+name)
   assert not errors,errors
   print('PASS',name,'grid left/right/up/down',flush=True)
   context.close()
  b.close()
