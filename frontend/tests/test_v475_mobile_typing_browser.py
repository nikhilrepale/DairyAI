"""Real browser check for contextual Marathi typing without overlays."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

def main():
    source=Path(__file__).resolve().parents[1]/'ecosystem/marathi-typing.js'
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':360,'height':390},has_touch=True,is_mobile=True)
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.set_content("""<html lang="mr"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>
        <div class="field"><label>Name <input id="farmerName"></label></div>
        <div class="field"><label>Search <input id="farmerSearch" type="search"></label></div>
        <div class="field"><label>FAT <input id="quickFat" inputmode="decimal" data-marathi-phonetic="off"></label></div>
        <div class="field"><label>Bank account <input id="bankAccount" data-marathi-phonetic="off"></label></div>
        </body></html>""")
        page.add_script_tag(path=str(source))
        toolbar=page.locator('#dairyaiMarathiToolbar')
        name=page.locator('#farmerName')
        name.press_sequentially('pawar')
        assert name.input_value()=='पवार'
        assert toolbar.is_visible()
        assert toolbar.evaluate("(e)=>getComputedStyle(e).position==='static'&&e.previousElementSibling.classList.contains('field')")
        toolbar.locator('button').first.tap()
        name.fill('')
        name.press_sequentially('Pawar')
        assert name.input_value()=='Pawar'
        toolbar.locator('button').first.tap()
        name.fill('')
        name.press_sequentially('pawar')
        assert name.input_value()=='पवार'
        page.locator('#farmerSearch').fill('1')
        assert not toolbar.is_visible()
        fat=page.locator('#quickFat')
        fat.press_sequentially('3.5')
        assert fat.input_value()=='3.5' and not toolbar.is_visible()
        page.locator('#bankAccount').focus()
        assert not toolbar.is_visible()
        name.focus()
        assert toolbar.is_visible()
        name.evaluate("(e)=>e.closest('.field').remove()")
        page.wait_for_timeout(50)
        assert not toolbar.is_visible()
        assert not errors,errors
        browser.close()
        print('Mobile Marathi transcription, Latin toggle, exact numeric search, decimal input and detached-field cleanup passed.')

if __name__=='__main__':
    main()
