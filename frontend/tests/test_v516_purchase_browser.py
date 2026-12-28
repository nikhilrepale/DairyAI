"""Real Chromium acceptance of the owner purchase register (test API fixtures only).

Run with CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v516_purchase_browser.py.
Optional DAIRYAI_SCREENSHOTS directory receives mobile/laptop stage captures.
"""
import copy
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from register_browser_helpers import fill_register
from test_v514_home_browser import fixture

PRODUCTS = [
    dict(id=1, product_name="Kandi", unit="BAG", purchase_price="1200", selling_price="1220", available_quantity="60"),
    dict(id=2, product_name="Hira", unit="BAG", purchase_price="1600", selling_price="1680", available_quantity="20"),
]
DEALERS = [dict(id=1, name="Mundada Traders"), dict(id=2, name="Patil Traders")]


def exercise(browser, mobile):
    context = browser.new_context(viewport={"width": 390 if mobile else 1280, "height": 844 if mobile else 900},
                                  has_touch=mobile, is_mobile=mobile, service_workers="block")
    page = context.new_page()
    receipt = {}
    requests = []

    def totals():
        receipt["total"] = str(sum(float(r["quantity"]) * float(r["purchase_rate"]) for r in receipt["lines"]))
        receipt["paid"] = str(sum(float(p["amount"]) for p in receipt["payments"]))
        receipt["due"] = str(max(0, float(receipt["total"]) - float(receipt["paid"])))
        receipt["credit"] = str(max(0, float(receipt["paid"]) - float(receipt["total"])))

    def route(r):
        path = urlsplit(r.request.url).path
        if path.endswith("/version"):
            return r.fulfill(json={"release": "522", "pwa_release": "522", "schema_ready": True})
        if path == "/api/feed/products":
            return r.fulfill(json=PRODUCTS)
        if path.endswith("/purchase-register/calendar"):
            return r.fulfill(json={"rows": [], "count": 0, "total": "0"})
        if path.endswith(("/purchase-register/day", "/purchase-register/history", "/purchase-register/dealer-history")):
            records = [dict(receipt, count=len(receipt["lines"]), voided=False)] if receipt else []
            return r.fulfill(json={"rows": [], "receipts": records, "count": len(records), "total": receipt.get("total", "0")})
        if path == "/api/feed/dealers":
            return r.fulfill(json=DEALERS)
        if path.endswith("/purchase-register/batches"):
            body = r.request.post_data_json
            requests.append(body)
            lines = [dict(x, id=i+1, editable=True, product_name=next(p["product_name"] for p in PRODUCTS if p["id"] == x["product_id"]), unit="BAG")
                     for i, x in enumerate(body["lines"])]
            receipt.update(receipt="fixture-receipt", dealer_id=1, dealer_name=DEALERS[0]["name"], purchase_date=lines[0]["purchase_date"], lines=lines, payments=[dict(body["payment"], id=1)] if body.get("payment") else [])
            totals()
            return r.fulfill(json={"receipts": [copy.deepcopy(receipt)]})
        if path.endswith("/purchase-register/receipts/fixture-receipt"):
            return r.fulfill(json=receipt)
        if path.endswith("/fixture-receipt/corrections"):
            for c in r.request.post_data_json["changes"]:
                if c["delete"]:
                    receipt["lines"] = [x for x in receipt["lines"] if x["id"] != c["id"]]
                else:
                    next(x for x in receipt["lines"] if x["id"] == c["id"]).update(c["line"])
            totals()
            return r.fulfill(json=receipt)
        if path.endswith("/fixture-receipt/payments"):
            receipt["payments"].append(dict(r.request.post_data_json, id=1))
            totals()
            return r.fulfill(json=receipt)
        return fixture(r)

    def screenshot(stage):
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        output = os.getenv("DAIRYAI_SCREENSHOTS")
        if output:
            Path(output).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(output)/f"v520-{stage}-{'mobile' if mobile else 'laptop'}.png"))

    def key(name):
        if mobile:
            page.locator(f'[data-v513-key="{name}"]').click()
        else:
            page.keyboard.press(dict(next="Enter", down="ArrowDown", right="ArrowRight", up="ArrowUp")[name])

    try:
        page.route("http://localhost:8765/**", route)
        page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');
          localStorage.setItem('dairyai_language','en');
          localStorage.setItem('dairyai-install-choice-v463-owner','later');""")
        page.goto("http://localhost:8765/owner/")
        page.locator('.v451-home-card[data-page="feed"]').click()
        page.locator('[data-action=feedTab][data-value=purchaseHub]').click()
        page.locator('.v520-hero-action[data-value=purchaseSetup]').click()
        page.locator("#v521PurchaseSetup").wait_for()
        assert page.locator(".v517-date-box").count() == 0
        if mobile:
            page.locator("#v521PurchaseDealer").select_option("1")
            page.locator("#v521OpenRegister").click()
        else:
            page.locator("#v521PurchaseDate").focus()
            page.keyboard.press("Enter")
            page.keyboard.press("ArrowDown")
            page.keyboard.press("Enter")
        page.locator("#stockQuickForm").wait_for()
        assert page.locator(".v521-register-identity").is_visible()
        assert page.locator("#stockQuickDealer").is_hidden()
        assert page.locator("#stockQuickDealer").input_value() == "1"
        for index in range(2):
            if index:
                key("down")
            key("next")
            fill_register(page.locator("#stockQuickQty"), "5" if not index else "2")
            key("next"); key("next")
            assert page.locator("#stockQuickPaid").count() == 0
            if mobile:
                assert page.locator(".v513-entry-keypad:not([hidden])").count() == 1
                assert page.locator("#stockQuickSell").get_attribute("inputmode") == "none"
            key("down")
        assert not requests
        screenshot("entry")
        page.locator("#v516Review").click()
        rows = page.locator(".v516-edit-sheet tbody tr")
        assert rows.count() == 2
        assert rows.first.locator("td:first-child [data-v516-remove]").count() == 1
        fill_register(rows.first.locator('input[data-v516-cell=quantity]'), "6")
        rows.nth(1).locator("[data-v516-remove]").click()
        assert rows.count() == 1
        fill_register(page.locator("#v522InitialAmount"), "1000")
        screenshot("review")
        page.locator("#v516Confirm").click()
        page.locator('.v520-hero-action[data-value=purchaseSetup]').wait_for()
        assert receipt["paid"] == "1000.0"
        page.locator('[data-value=purchaseHistory]').click()
        page.locator(".v519-receipt-card").first.click()
        page.locator("#v516PaymentStage").wait_for()
        assert len(requests) == 1 and requests[0]["lines"][0]["quantity"] == "6"
        page.locator('#v516ConfirmedRows input[data-v516-cell=quantity]').fill("5")
        page.locator("#v516SaveCorrections").click()
        page.locator("#v516PaymentForm").wait_for()
        fill_register(page.locator("#stockQuickPaid"), "1000")
        page.locator("#v516PaymentForm button[type=submit]").click()
        page.wait_for_function("document.querySelector('.v516-payment-log')?.textContent.includes('1,000')")
        assert receipt["paid"] == "2000.0" and receipt["due"] == "4000.0"
        screenshot("payment")
        page.locator("#v516Finish").click()
        page.locator(".v519-receipt-card").wait_for()
        assert page.locator(".v519-receipt-card").count() == 1
        screenshot("history")
    finally:
        context.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"), args=["--no-sandbox"])
        for mobile in (True, False):
            exercise(browser, mobile)
        browser.close()
    print("v522 actual mobile and laptop purchase workflows passed")
