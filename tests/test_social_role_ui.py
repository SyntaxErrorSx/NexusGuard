"""Browser regression test for the actual Social Center template and JS module."""
import json
import shutil
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class SocialRoleUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which('chromium'),'System Chromium required for UI fixture')
    def test_select_save_edit_clear_and_preview(self):
        from jinja2 import Environment
        from playwright.sync_api import sync_playwright
        ids=[str(123456789012345680+i) for i in range(11)]
        channel='123456789012345699'
        state=dict(custom=False,limit=1,roles=[dict(id=x,name='Role '+str(i),mentionable=i!=1) for i,x in enumerate(ids)],max_mention_roles=10,channels=[dict(id=channel,name='general',can_mention_all_roles=False,can_configure_mass_mention=True)],items=[],platforms={p:dict(available=True,accounts=[],public=p in ('instagram','tiktok'),oauth=False) for p in ('youtube','instagram','tiktok','twitch','kick')})
        template=Environment(autoescape=True).from_string((ROOT/'templates/social_center.html').read_text())
        html=template.render(T=lambda a,b:a)
        js=(ROOT/'static/app.js').read_text();start=js.index("(()=>{const panel=$('#social-center');");end=js.index('// V12: authenticated',start)
        bootstrap="const $=s=>document.querySelector(s);const nexusConfirm=async()=>true;const make=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};let fixture="+json.dumps(state)+";window.posts=[];async function api(url,opts){if(opts?.body){const p=JSON.parse(opts.body);posts.push(p);if(p.action==='send_latest'){fixture.items[0].manual_pending=true;}else if(p.action==='refresh'){fixture.items[0].refresh_pending=true;}else{fixture.items=[{...p,id:'rule1',status:'Tracking'}];}}return fixture;}"
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox'])
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.set_content('<html lang="es"><head><meta name="csrf-token" content="test"></head><body><main id="server-panel" data-guild="123">'+html+'</main></body></html>')
            page.add_style_tag(path=str(ROOT/'static/style.css'))
            page.add_script_tag(content=bootstrap+'\n'+js[start:end]);page.wait_for_selector('#social-roles-list input')
            boxes=page.locator('#social-roles-list input');self.assertEqual(boxes.count(),11)
            boxes.nth(0).check();boxes.nth(1).check()
            self.assertIn('@Role 0',page.locator('#social-preview-roles').inner_text());self.assertIn('El bot no puede mencionar: @Role 1',page.locator('#social-roles-status').inner_text())
            for i in range(2,10):boxes.nth(i).check()
            self.assertTrue(boxes.nth(10).is_disabled());boxes.nth(9).uncheck();self.assertFalse(boxes.nth(10).is_disabled())
            for i in range(2,9):boxes.nth(i).uncheck()
            page.locator('#social-mass-mention').select_option('here');self.assertIn('@here',page.locator('#social-preview-roles').inner_text());self.assertIn('El bot no puede enviar @here',page.locator('#social-roles-status').inner_text());page.locator('#social-account').fill('UC'+'A'*22);page.locator('#social-save').click();page.wait_for_function('posts.length===1')
            self.assertEqual(page.evaluate('posts[0].role_ids'),ids[:2]);self.assertEqual(page.evaluate('posts[0].mass_mention'),'here');self.assertIn('@here',page.locator('#social-list').inner_text());self.assertIn('@Role 1',page.locator('#social-list').inner_text())
            page.locator('#social-list button').first.click();self.assertTrue(boxes.nth(0).is_checked());self.assertTrue(boxes.nth(1).is_checked())
            self.assertEqual(page.locator('#social-mass-mention').input_value(),'here');page.locator('#social-mass-mention').select_option('');boxes.nth(0).uncheck();boxes.nth(1).uncheck();page.locator('#social-save').click();page.wait_for_function('posts.length===2')
            self.assertEqual(page.evaluate('posts[1].role_ids'),[]);self.assertEqual(page.evaluate('posts[1].mass_mention'),'');self.assertIn('Sin menciones',page.locator('#social-list').inner_text());self.assertEqual(errors,[])
            page.locator('#social-public').check();page.locator('#social-account').fill('https://www.youtube.com/feeds/videos.xml?channel_id=UC'+'A'*22);page.locator('#social-save').click();page.wait_for_function('posts.length===3')
            self.assertEqual(page.evaluate('posts[2].account'),'rss:https://www.youtube.com/feeds/videos.xml?channel_id=UC'+'A'*22)
            page.get_by_role('button',name='Enviar último',exact=True).click();page.wait_for_function('posts.length===4');self.assertEqual(page.evaluate('posts[3].action'),'send_latest');self.assertTrue(page.get_by_role('button',name='En cola',exact=True).is_disabled())
            page.locator('#social-refresh').click();page.wait_for_function('posts.length===5');self.assertEqual(page.evaluate('posts[4].action'),'refresh');self.assertIn('Consulta solicitada',page.locator('#social-refresh-result').inner_text());self.assertNotIn('HTTP 429:',page.locator('#social-center').inner_text());self.assertEqual(errors,[])
            browser.close()
