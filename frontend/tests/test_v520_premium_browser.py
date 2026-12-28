"""Real Chromium acceptance with fixture APIs only, never live dairy data.
Run: CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v520_premium_browser.py
Covers mobile 320/390px and laptop 1280px. Optional DAIRYAI_SCREENSHOTS.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_v514_home_browser import fixture
from register_browser_helpers import fill_register

def exercise(browser, width, height, mobile):
    context = browser.new_context(viewport={"width":width,"height":height}, device_scale_factor=1,
                                  has_touch=mobile, is_mobile=mobile, locale="en-GB",
                                  service_workers="block")
    page = context.new_page()
    payments = []
    page.add_init_script("""window.__navEvents=[];new MutationObserver(records=>{
      for(const record of records)if(record.target.id==='view'){
        const direction=record.target.getAttribute('data-dai-navigation-motion');
        if(direction)window.__navEvents.push(direction);
      }
    }).observe(document,{subtree:true,attributes:true,attributeFilter:['data-dai-navigation-motion']});""")
    dealers = [
        dict(id=1,name="Mundada Traders",purchases="148000",paid="4000",balance="144000",opening_balance="0"),
        dict(id=2,name="Patil Traders",purchases="40000",paid="30000",balance="10000",opening_balance="0"),
    ]
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    def route(r):
        path = urlsplit(r.request.url).path
        if path.endswith("/version"):
            return r.fulfill(json={"release":"521","pwa_release":"521","schema_ready":True})
        if path=="/api/feed/accounts":
            return r.fulfill(json={"purchase_total":"188000","dealer_due":str(sum(int(d["balance"]) for d in dealers)),"dealers":dealers})
        if path=="/api/feed/dashboard":
            return r.fulfill(json={"total_inventory_value":"114800","products":[dict(id=1,product_name="Hira",available_quantity="23",unit="BAG",purchase_price="1600",selling_price="1680",stock_value="36800"),dict(id=2,product_name="Kandi",available_quantity="65",unit="BAG",purchase_price="1200",selling_price="1220",stock_value="78000")],"low_stock_alerts":[]})
        if path.endswith("/purchase-register/calendar"):
            return r.fulfill(json={"count":3,"total":"188000","rows":[]})
        if path=="/api/feed/dealers":
            return r.fulfill(json=[{"id":d["id"],"name":d["name"]} for d in dealers])
        if path.endswith(("/purchase-register/history","/purchase-register/dealer-history")):
            return r.fulfill(json={"receipts":[dict(receipt="fixture-receipt",dealer_id=1,dealer_name=dealers[0]["name"],purchase_date="2026-12-27",count=2,total="8000",due="6000",credit="0")],"total":"8000"})
        if path.endswith("/ledger") and "/feed/dealers/" in path:
            d=dealers[int(path.split("/")[4])-1]
            return r.fulfill(json={"dealer":d,"purchases":[dict(id=1,date="2026-12-27",product="Hira",quantity="5",amount="8000",receipt="fixture-receipt")],"payments":[]})
        if path.endswith("/allocated-payments"):
            payload=r.request.post_data_json
            payments.append(payload)
            d=dealers[int(path.split("/")[4])-1]
            d["paid"]=str(int(d["paid"])+int(payload["amount"]))
            d["balance"]=str(int(d["balance"])-int(payload["amount"]))
            return r.fulfill(json={"id":1})
        return fixture(r)
    def fit(stage):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), stage
        out=os.getenv("DAIRYAI_SCREENSHOTS")
        if out:
            Path(out).mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(Path(out)/f"v520-{stage}-{width}.png"))
    def back():
        if mobile:
            page.locator("#ownerPageBack").click()
        else:
            page.keyboard.press("Escape")
    try:
        page.route("http://localhost:8765/**",route)
        page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');
        localStorage.setItem('dairyai_language','en');
        localStorage.setItem('dairyai-install-choice-v463-owner','later');""")
        page.goto("http://localhost:8765/owner/")
        page.locator('.v451-home-card[data-page=feed]').click()
        page.locator('.v509-feed-card[data-value=purchaseHub]').click()
        cards=page.locator(".v520-hub-card")
        cards.first.wait_for()
        assert cards.count()==4
        assert abs(cards.nth(0).bounding_box()["y"]-cards.nth(1).bounding_box()["y"])<2
        assert cards.nth(1).bounding_box()["x"]>cards.first.bounding_box()["x"]
        page.wait_for_function("document.querySelector('#v520HubTotal')?.textContent.includes('1,88,000')")
        fit("purchase-hub")
        page.wait_for_function("window.__navEvents.includes('forward')")
        if not mobile:
            cards.first.focus()
            page.keyboard.press("ArrowRight")
            assert cards.nth(1).evaluate("e=>e===document.activeElement")
            page.keyboard.press("Enter")
        else:
            cards.nth(1).click()
        page.locator('[data-v519-purchase-mode=dealer]').click()
        filterbox=page.locator("#v519HistoryDealerSelect")
        filterbox.wait_for()
        assert filterbox.evaluate("e=>e===document.activeElement")
        filterbox.select_option("1")
        page.locator(".v519-receipt-card").first.wait_for()
        if not mobile:
            page.locator(".v519-receipt-card").first.focus()
        fit("dealer-history")
        old_back_count=page.evaluate("window.__navEvents.filter(x=>x==='back').length")
        back()
        page.wait_for_function("(n)=>window.__navEvents.filter(x=>x==='back').length>n",arg=old_back_count)
        page.locator(".v520-hub-card[data-value=accounts]").click()
        cardlist=page.locator("[data-v520-dealer]")
        cardlist.first.wait_for()
        assert page.locator("#v519AccountDealer").count()==0 and cardlist.count()==2
        fit("dealer-cards")
        if mobile:
            cardlist.first.click()
        else:
            cardlist.first.focus()
            page.keyboard.press("ArrowRight")
            assert cardlist.nth(1).evaluate("e=>e===document.activeElement")
            page.keyboard.press("ArrowLeft")
            page.keyboard.press("Enter")
        page.locator("#v520DealerTransactions").wait_for()
        assert cardlist.first.get_attribute("aria-expanded")=="true"
        fit("dealer-detail")
        page.locator("#v520DealerPayment").click()
        amount=page.locator("#v513DealerAmount")
        amount.click()
        fill_register(amount,"500")
        if mobile:
            assert page.locator(".v513-entry-keypad:not([hidden])").count()==1
        fit("dealer-payment")
        page.locator("#v513DealerPayForm button[type=submit]").click()
        page.wait_for_function("document.querySelector('[data-v520-dealer=\"1\"]')?.textContent.includes('4,500')")
        assert len(payments)==1 and payments[0]["amount"]=="500" and payments[0]["request_key"]
        back()  # return to the supplier list, not the module landing
        cardlist.first.wait_for(state="visible")
        assert page.locator("#v520DealerDetail").is_hidden()
        back()
        page.locator('.v520-hub-card[data-value=stock]').click()
        page.locator(".v521-stock-card").first.wait_for()
        assert page.locator(".v521-stock-card").count()==2
        fit("stock-cards")
        # Date and morning/evening must really share one physical row.
        page.evaluate("go('milk',{entry:true})")
        line=page.locator("#quickMilkForm .v515-dayline")
        page.locator("#quickRoll").wait_for()
        close_pad=page.locator('.v513-entry-keypad:not([hidden]) [data-v513-key=close]')
        if close_pad.is_visible():
            close_pad.click()
        line.wait_for()
        assert line.evaluate("""e=>{const d=e.querySelector('.v510-day-header input').getBoundingClientRect();
        const b=[...e.querySelectorAll('.entry-shifts button')].map(x=>x.getBoundingClientRect());
        return b.length===2 && Math.abs(b[0].top-b[1].top)<2 && Math.abs(d.top-b[0].top)<8 && b[0].left<b[1].left && d.right<b[0].left;}""")
        fit("milk-date-shift")
        assert not errors, errors
    finally:
        context.close()

if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH","/usr/bin/chromium"),args=["--no-sandbox"])
        try:
            for width,height,mobile in [(320,720,True),(390,844,True),(1280,900,False)]:
                exercise(browser,width,height,mobile)
        finally:
            browser.close()
    print("v520 real mobile and laptop acceptance passed")
