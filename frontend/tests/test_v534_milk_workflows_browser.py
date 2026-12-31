"""Run the shipped owner milk UI in Chromium with isolated, stateful API fixtures.

CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v534_milk_workflows_browser.py
No real dairy records or messages are touched. Backend persistence is tested separately.
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

from register_browser_helpers import fill_register
from test_v514_home_browser import fixture


class MilkAPI:
    def __init__(self):
        self.purchases = []
        self.sales = []
        self.buyers = ["Demo buyer", "Other buyer"]
        self.messages = []

    def route(self, route):
        req = route.request
        path = urlsplit(req.url).path
        query = parse_qs(urlsplit(req.url).query)
        method = req.method
        if path.endswith("/version"):
            data = {"release": "537", "pwa_release": "537", "schema_ready": True}
        elif path.endswith("/workflow/manual/batch") and method == "POST":
            results = []
            for body in req.post_data_json["entries"]:
                key = body["client_request_id"]
                assert body["submission_mode"] == "REVIEW"
                row = next((r for r in self.purchases if r["client_request_id"] == key), None)
                if row is None:
                    row = {**body, "id": 101 + len(self.purchases), "version": 1,
                           "farmer_id": 12, "customer_id": 12, "code": "12",
                           "name": "दिलीप रेपाळे", "farmer_name": "दिलीप रेपाळे",
                           "date": body["collection_date"], "litres": body["quantity_litres"],
                           "stage": "CHECK", "state": "RECEIVED", "editable": True,
                           "quality_approved": False, "rate": "40", "amount": "400"}
                    self.purchases.append(row)
                results.append({"client_request_id": key, "state": "confirmed", "record": row})
            data = {"results": results}
        elif path.endswith("/register-recent"):
            data = {"rows": self.purchases, "count": len(self.purchases),
                    "litres": "10" if self.purchases else "0",
                    "priced_count": len(self.purchases), "priced_amount": "400" if self.purchases else "0"}
        elif path.endswith("/workflow/farmers/12/entry"):
            data = {"entry": next((r for r in self.purchases
                                   if r["collection_date"] == query.get("collection_date", [""])[0]
                                   and r["shift"] == query.get("shift", [""])[0]), None)}
        elif path.endswith("/milk-sales/buyers"):
            if method == "POST":
                name = req.post_data_json["name"]
                self.buyers.append(name)
                data = {"name": name}
            else:
                data = {"buyers": self.buyers}
        elif path.endswith("/milk-sales/preview"):
            data = {"rate_per_litre": "44.5", "amount": str(float(req.post_data_json["litres"]) * 44.5),
                    "chart_id": 1}
        elif path.endswith("/milk-sales/201") and method == "PUT":
            body = req.post_data_json
            row = self.sales[0]
            assert body["expected_version"] == row["version"]
            assert body["quality_policy"] == 515 and body["expected_chart_id"] == 1
            row.update(body, version=row["version"] + 1,
                       amount=str(float(body["litres"]) * 44.5))
            data = row
        elif path.endswith("/milk-sales"):
            if method == "POST":
                body = req.post_data_json
                row = {**body, "id": 201 + len(self.sales), "version": 1,
                       "rate_per_litre": "44.5", "rate_chart_id": 1,
                       "amount": str(float(body["litres"]) * 44.5), "approval_status": "PENDING",
                       "term_locked": False}
                self.sales.append(row)
                data = row
            else:
                start = query.get("start", query.get("day", ["0000-00-00"]))[0]
                end = query.get("end", query.get("day", ["9999-99-99"]))[0]
                data = {"rows": [row for row in self.sales if start <= row["dispatch_date"] <= end]}
        elif path.endswith("/term-ledger/locked"):
            data = {"periods": []}
        elif path.endswith("/term-ledger/milk"):
            data = {"rows": self.purchases, "next_offset": None}
        elif path.endswith("/today-counts"):
            data = {"sales": len(self.sales), "sales_pending": len(self.sales)}
        elif path.endswith("/confirm-send") or path.endswith("/send-all"):
            self.messages.append(req.post_data_json)
            data = {}
        elif "warning" in path:
            data = {"rows": []}
        else:
            return fixture(route)
        route.fulfill(json=data)


def check_fit(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), page.evaluate(
        "({width:innerWidth,scroll:document.documentElement.scrollWidth})")


def check_date_controls(page, form):
    geometry = page.locator(form + " .v515-dayline").evaluate("""line => {
        const r = el => el.getBoundingClientRect();
        const [prev, dateLabel, next] = line.querySelector(".v510-day-header").children;
        const date = r(dateLabel.querySelector("input"));
        const a = r(prev), b = r(next), shift = r(line.querySelector(".entry-shifts"));
        return {previous: a.width, next: b.width, noOverlap: a.right <= date.left + 1 &&
          date.right <= b.left + 1 && b.right <= shift.left + 1};
    }""")
    assert geometry["noOverlap"] and geometry["previous"] >= 43.9 and geometry["next"] >= 43.9, geometry


def snap(page, label):
    check_fit(page)
    output = os.getenv("DAIRYAI_SCREENSHOTS")
    if output:
        Path(output).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(output) / (label + ".png")))


def keypad_next(page, locator, mobile):
    if mobile:
        page.locator('[data-v513-key="next"]').click()
    else:
        locator.press("Enter")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"),
                                     args=["--no-sandbox", "--disable-dev-shm-usage"])
        for mobile, size in [(False, {"width": 1440, "height": 900}), (True, {"width": 390, "height": 844})]:
            api = MilkAPI()
            name = "mobile" if mobile else "laptop"
            context = browser.new_context(viewport=size, has_touch=mobile, is_mobile=mobile,
                                          locale="en-GB", service_workers="block")
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http://localhost:8765/**", api.route)
            page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');
                localStorage.setItem('dairyai_language','mr');
                localStorage.setItem('dairyai-install-choice-v463-owner','later');""")
            page.goto("http://localhost:8765/owner/")
            page.locator('.v451-home-card[data-page="milk"]').click()
            assert page.locator(".v514-milk-menu button").count() == 3
            snap(page, name + "-purchase-menu")
            page.locator("[data-action=milkEntryOpen]").click()
            roll = page.locator("#quickRoll")
            roll.wait_for()
            check_date_controls(page, "#quickMilkForm")
            if mobile:
                page.set_viewport_size({"width": 320, "height": 844})
                check_date_controls(page, "#quickMilkForm")
                check_fit(page)
                page.set_viewport_size(size)
            day = page.locator("#quickDate").input_value()
            page.locator('[data-v510-date="quickDate"][data-step="-1"]').click()
            assert page.locator("#quickDate").input_value() < day
            page.locator('[data-v510-date="quickDate"][data-step="1"]').click()
            assert page.locator("#quickDate").input_value() == day
            fill_register(roll, "12")
            keypad_next(page, roll, mobile)
            assert "दिलीप" in page.locator("#quickName").inner_text()
            for id_, reading in [("quickLitres", "10"), ("quickFat", "3.5"), ("quickSnf", "8.5")]:
                field = page.locator("#" + id_)
                fill_register(field, reading)
                if id_ != "quickSnf":
                    keypad_next(page, field, mobile)
            snap(page, name + "-purchase-register")
            keypad_next(page, page.locator("#quickSnf"), mobile)
            page.wait_for_function("document.querySelector('#quickRoll').value === ''")
            # The durable record must be sent once, not once per input.
            for _ in range(40):
                if api.purchases:
                    break
                page.wait_for_timeout(250)
            assert len(api.purchases) == 1, api.purchases
            assert api.purchases[0]["expected_farmer_id"] == 12
            assert float(api.purchases[0]["quantity_litres"]) == 10
            assert float(api.purchases[0]["fat"]) == 3.5 and float(api.purchases[0]["snf"]) == 8.5
            assert not api.messages
            if mobile and page.locator(".v513-entry-keypad:not([hidden])").count():
                page.locator('[data-v513-key="close"]').click()
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator("[data-action=openTermLedger]").wait_for()
            page.locator("[data-action=openTermLedger]").click()
            page.locator("#v471HistoryLanding").wait_for()
            snap(page, name + "-purchase-history")
            entry = api.purchases[0]
            page.locator(f'[data-history-day="{entry["date"]}"][data-history-shift="{entry["shift"]}"]').click()
            page.locator("#compactTermRows").get_by_text("दिलीप", exact=False).first.wait_for()
            snap(page, name + "-purchase-history-detail")
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator('[data-landing-mode="farmer"]').click()
            page.locator('[data-history-farmer="12"]').click()
            page.locator("#v486FarmerGrid [data-cell486]").first.wait_for()
            snap(page, name + "-purchase-by-farmer")
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator("[data-action=milkEntryOpen]").wait_for()
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator('.v451-home-card[data-page="milkSales"]').click()
            page.locator("[data-action=milkSaleDaily]").wait_for()
            assert page.locator(".v514-milk-menu button").count() == 3
            snap(page, name + "-sale-menu")
            page.locator("[data-action=milkSaleDaily]").click()
            buyer = page.locator("#milkSaleBuyer")
            buyer.wait_for()
            check_date_controls(page, "#milkSaleForm")
            if mobile:
                page.set_viewport_size({"width": 320, "height": 844})
                check_date_controls(page, "#milkSaleForm")
                check_fit(page)
                page.set_viewport_size(size)
            page.wait_for_function("ownerSubmitting.size===0 && !saleUI.saving")
            day = page.locator("#milkSaleDay").input_value()
            page.locator('[data-v510-date="milkSaleDay"][data-step="-1"]').click()
            assert page.locator("#milkSaleDay").input_value() < day
            page.locator('[data-v510-date="milkSaleDay"][data-step="1"]').click()
            assert page.locator("#milkSaleDay").input_value() == day
            assert page.locator('.v512-buyer-picker > button').last.bounding_box()["height"] >= 44
            buyer.click()
            page.locator(".v512-buyer-list button").filter(has_text="Demo buyer").click()
            assert buyer.input_value() == "Demo buyer"
            for id_, reading in [("milkSaleLitres", "20"), ("milkSaleFat", "3.5"), ("milkSaleSnf", "8.5")]:
                field = page.locator("#" + id_)
                fill_register(field, reading)
                if id_ != "milkSaleSnf":
                    keypad_next(page, field, mobile)
            snap(page, name + "-sale-register")
            keypad_next(page, page.locator("#milkSaleSnf"), mobile)
            page.wait_for_function("document.querySelector('#milkSaleLitres').value === ''")
            assert len(api.sales) == 1, api.sales
            assert api.sales[0]["buyer"] == "Demo buyer"
            assert float(api.sales[0]["litres"]) == 20 and float(api.sales[0]["amount"]) == 890
            assert api.sales[0]["request_id"]
            if mobile and page.locator(".v513-entry-keypad:not([hidden])").count():
                page.locator('[data-v513-key="close"]').click()
            page.locator('[data-action="ownerPageBack"]').first.click()
            page.locator("[data-action=milkSaleAll]").click()
            page.locator(".v512-sale-sheet tbody tr").first.wait_for()
            if not mobile:
                assert page.locator(".v512-sale-sheet td.v532-sale-rate").first.is_visible()
                assert page.locator(".v512-sale-sheet td.v532-sale-amount").first.is_visible()
                assert page.locator("#v532SaleRegister").is_visible() and page.locator("#v532SaleEdit").is_visible()
            snap(page, name + "-sale-by-buyer")
            page.locator('[data-v512-term-mode="date"]').click()
            page.locator(".v512-sale-sheet.by-date tbody tr").first.wait_for()
            snap(page, name + "-sale-by-date")
            # Check the real, versioned correction workflow as well as new entries.
            if mobile:
                page.locator(".v512-sale-sheet.by-date tbody tr").first.click()
            else:
                page.locator("#v532SaleEdit").click()
            correction = page.locator(".v512-term-edit input[name=litres]")
            correction.wait_for()
            fill_register(correction, "21")
            if mobile and page.locator(".v513-entry-keypad:not([hidden])").count():
                page.locator('[data-v513-key="close"]').click()
            page.locator("#v512TermSave").click()
            page.wait_for_function("document.querySelector('.v512-sale-sheet tbody')?.textContent.includes('21.0')", timeout=5000)
            assert api.sales[0]["version"] == 2 and float(api.sales[0]["amount"]) == 934.5
            assert len(api.purchases) == len(api.sales) == 1
            assert not api.messages and not errors, (api.messages, errors)
            print(f"PASS {name}: purchase and sale menus, register entry and save, history, no duplicate or early message", flush=True)
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
