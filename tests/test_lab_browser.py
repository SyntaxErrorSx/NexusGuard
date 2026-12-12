"""Standalone browser regression test; no Discord, credentials or Flask needed.
Run: python tests/test_lab_browser.py (requires jinja2, playwright and Chromium).
"""
from pathlib import Path
import os
from jinja2 import Environment
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'templates/demo_v121.html').read_text()

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN', '/usr/bin/chromium'), args=['--no-sandbox'])
        page = browser.new_page(viewport={'width':1440,'height':1050})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        def load(lang):
            body = Environment(autoescape=True).from_string(HTML).render(lang=lang,T=lambda es,en: en if lang=='en' else es)
            body = body.split('<link rel="stylesheet" href="/static/lab-v121.css')[0]
            page.set_content('<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'+body)
            page.add_style_tag(content=(ROOT / 'static/refined-public.css').read_text())
            page.add_style_tag(content=(ROOT / 'static/lab-v121.css').read_text())
            page.evaluate((ROOT / 'static/lab-v121.js').read_text())
        page.clock.install()
        load('es')
        def val(id): return page.locator('#ng-lab-'+id).inner_text()
        def phase(): return page.locator('#nexus-lab').get_attribute('data-phase')
        def check(cond, name):
            assert cond,name
            print('PASS',name)
        check(val('members')=='128' and val('created')=='7 / 7', 'initial state')
        page.get_by_role('button',name='Anti-Raid',exact=False).first.click()
        page.clock.run_for(3000)
        check(int(val('members'))>128 and page.locator('.hostile-message').count()>0 and phase()=='attack','raid joins and visible spam')
        page.clock.run_for(1500)
        check(phase()=='contain' and page.locator('#ng-lab-input').is_disabled() and '🔒' in val('channels'),'raid lockdown')
        page.clock.run_for(5000)
        check(phase()=='safe' and val('members')=='128' and val('blocked')=='14' and page.locator('.hostile-message').count()==0 and page.locator('#ng-lab-input').is_enabled(),'raid cleanup and unlock')
        check('Luna' in val('chat') and 'Mateo' in val('chat'),'legitimate messages preserved')
        page.get_by_role('button',name='Anti-Nuke',exact=False).first.click()
        page.clock.run_for(2500)
        check(int(val('created').split('/')[0])<7 and page.locator('.is-deleted').count()>0,'nuke deletes channels visually')
        page.clock.run_for(1200)
        check(phase()=='contain' and val('created')=='2 / 7','nuke containment')
        page.clock.run_for(6000)
        check(phase()=='safe' and val('created')=='7 / 7' and val('restored')=='5' and page.locator('.is-deleted').count()==0 and page.locator('.is-restored').count()==5,'nuke restores all channels and unlocks')
        page.locator('.ng-lab-channels button').filter(has_text='memes').click()
        check(val('room')=='# memes','restored channel usable')
        page.get_by_role('button',name='Anti-Raid',exact=False).first.click()
        page.clock.run_for(1000)
        page.locator('#ng-lab-reset').click()
        page.clock.run_for(12000)
        check(phase()=='ready' and val('members')=='128' and val('blocked')=='0','reset cancels delayed events')
        page.locator('#ng-lab-input').fill('Hola')
        page.locator('#ng-lab-message button').click()
        check('Hola' in val('chat'),'normal chat')
        page.locator('#ng-lab-examples button').filter(has_text='Nitro').click()
        check(val('blocked')=='1','automod still works')
        page.get_by_role('button',name='Tickets',exact=False).first.click()
        check(val('room')=='# ticket-nexus' and val('created')=='8 / 8','ticket opens')
        with page.expect_download() as d:
            page.locator('#ng-lab-run').click()
        check(d.value.suggested_filename=='nexus-demo-ticket.txt','ticket export')
        with page.expect_download() as d:
            page.get_by_role('button',name='Copias de seguridad',exact=False).first.click()
        check(d.value.suggested_filename=='nexus-demo-backup.json','backup export')
        page.get_by_role('button',name='Verificación',exact=False).first.click()
        check('Verificación virtual completada' in val('chat'),'verification')
        page.get_by_role('button',name='Bienvenidas',exact=False).first.click()
        check(val('members')=='129','welcome')
        page.locator('#ng-lab-reset').click()
        page.set_viewport_size({'width':390,'height':844})
        check(page.locator('.ng-lab-channels').is_visible() and page.evaluate('document.documentElement.scrollWidth <= innerWidth'),'mobile channels visible, no horizontal overflow')
        load('en')
        check('Watching' in val('phase'),'English localization')
        check(not errors,'no JavaScript errors')
        browser.close()

if __name__ == '__main__': run()
