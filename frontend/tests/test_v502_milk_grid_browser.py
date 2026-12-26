"""Shared owner/collector milk-grid interaction at mobile and desktop widths."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def main():
    with sync_playwright() as pw:
        for width in (320,360,1280):
            browser=pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/tmp/chromium'),args=['--no-sandbox','--single-process'])
            page=browser.new_page(viewport={'width':width,'height':844})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.set_content('<meta name="viewport" content="width=device-width"><div id="grid"></div>')
            page.add_style_tag(path=str(ROOT/'ecosystem/register-v486.css'))
            page.add_script_tag(path=str(ROOT/'ecosystem/register-v486.js'))
            page.evaluate("""()=>{
              window.changes=[];window.saved=0;
              window.rows=[{label:'21/12',morning:{editable:true,values:{litres:'10',fat:'3.55',snf:'8.5'}},evening:{editable:false,values:{litres:'12',fat:'3.5',snf:'8.5'}}}];
              DairyAIRegister486.grid(document.querySelector('#grid'),{rows,header:'<input id="roll" value="10"><b>Long farmer name for testing</b>',change:(item,f,v)=>changes.push([f,v]),save:async()=>saved++,notify:()=>{}});
            }""")
            page.locator('[data-cell486="0:1"]').click()
            assert page.locator('#v486GridValue').input_value()=='3.55'
            assert not page.evaluate('changes.length')
            page.locator('[data-key486="3"]').click()
            page.locator('[data-key486="5"]').click()
            assert page.locator('#v486GridValue').input_value()=='3.5'
            assert page.locator('#roll').input_value()=='10'
            page.locator('[data-key486="→"]').click()
            page.locator('#v486GridValue').press('8')
            page.locator('#v486GridValue').press('5')
            assert page.locator('#v486GridValue').input_value()=='8.5'
            page.locator('[data-cell486="0:0"]').click()
            for key in ['1','2','.','5']:
                page.locator(f'[data-key486="{key}"]').click()
            assert page.locator('#v486GridValue').input_value()=='12.5'
            assert page.locator('[data-cell486="0:3"]').is_disabled()
            assert page.locator('.v486-rate').first.is_hidden()
            page.locator('.v502-rate-toggle').click()
            assert page.locator('.v486-rate').first.is_visible()
            page.locator('.v502-rate-toggle').click()
            page.locator('.v486-save').click()
            assert page.evaluate('saved')==1
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            assert not errors, errors
            page.close()
            browser.close()
    print('v502 shared milk register: precision, keypad, locked fields, rate toggle and roll field validated at three widths')
if __name__=='__main__':main()
