"""Real Chromium DOM behavior test of packaged extension action code."""
from pathlib import Path
import shutil
import pytest
from playwright.sync_api import sync_playwright


def test_packaged_dom_actions_fill_click_verify_and_refuse_password():
    path=Path(__file__).resolve().parents[1]/'icarus_operational_arsenal'/'browser_extension'/'dom-actions.js'
    with sync_playwright() as p:
        system_binary = shutil.which('chromium') or shutil.which('chromium-browser')
        bundled_binary = Path(p.chromium.executable_path)
        if system_binary:
            browser=p.chromium.launch(headless=True, executable_path=system_binary, args=['--no-sandbox'])
        elif bundled_binary.exists():
            browser=p.chromium.launch(headless=True, args=['--no-sandbox'])
        else:
            pytest.skip('Neither system Chromium nor Playwright Chromium is installed')
        page=browser.new_page()
        page.set_content('<input id="name"><input id="secret" type="password" value="do-not-expose"><button id="save" onclick="document.querySelector(\'#out\').textContent = document.querySelector(\'#name\').value">save</button><div id="out"></div>')
        page.evaluate('''() => {window.chrome={runtime:{onMessage:{addListener:(fn)=>{window.__icarusReceive=fn}}}}}''')
        page.add_script_tag(path=str(path))
        def action(cmd):
            return page.evaluate("cmd => new Promise(resolve => window.__icarusReceive({type:'icarus-dom-action',command:cmd},{},resolve))",cmd)
        assert action({'action':'dom.fill','selector':'#name','value':'Ada'})=={'status':'ok','value':'Ada'}
        assert action({'action':'dom.click','selector':'#save'})=={'status':'ok','clicked':True}
        assert action({'action':'dom.verify','selector':'#out','value':'Ada'})=={'status':'ok','matched':True}
        assert action({'action':'dom.read','selector':'#secret'})['error']=='secret_read_refused'
        assert action({'action':'dom.fill','selector':'#secret','value':'no'})['error']=='fill_refused'
        assert action({'action':'dom.eval','selector':'body','value':'alert(1)'})['error']=='command_invalid'
        browser.close()
