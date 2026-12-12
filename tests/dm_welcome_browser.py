"""Run local Chromium with real Flask templates/preview renderer, mocked Discord transport."""
import asyncio,base64,io,re
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch,AsyncMock
from PIL import Image
from playwright.sync_api import sync_playwright
import dashboard
from dashboard_fields import SECTIONS,validate_patch
from nexus_dm_welcome import DM_DEFAULTS
import nexus_member_cards as cards
from nexus_dashboard_overview import module_map
from nexus_web_season import presentation,DEFAULT

ROOT=Path(__file__).resolve().parents[1]
GID='123456789012345678';UID='223456789012345678'

def run():
    cfg={f[0]:False if f[2]=='bool' else [] if f[2] in ('words','ids','roleids') else '' for s in SECTIONS for f in s[3]}
    cfg.update(cards.DEFAULTS);cfg.update(DM_DEFAULTS);cfg.update(welcome_mode='embed',goodbye_mode='embed',welcome_message='Hola {user}',goodbye_message='Adiós {user}',welcome_auto=True,captcha_method='code',captcha_length='6')
    mapdata=module_map(cfg,sections=[s[0] for s in SECTIONS]);g=dict(id=GID,name='Nexus Community',icon='/static/favicon.png',members=128,channels=[],link_channels=[],verification_roles=[],config=cfg,moderation=False,access_owner=False,access_level='manager',filter_rank=0,showcase_allowed=True,embed_studio=False,premium={'name':'No VIP','active':False},module_map=mapdata)
    u={'profile':{'id':UID,'username':'NexusAdmin','avatar':None,'global_name':'NexusAdmin'},'csrf':'fixture','token_expires':float('inf')};calls=[]
    a=io.BytesIO();Image.new('RGB',(80,80),'#765a94').save(a,'PNG');raw=a.getvalue();m=NS(id=int(UID),display_name='NexusAdmin',display_avatar=NS(url='https://cdn.discordapp.com/avatars/2/a.png'),guild=NS(id=int(GID),name=g['name'],member_count=128))
    def bridge(action,**kw):
        if action=='guild':return g
        if action=='save':cfg.update(kw['patch']);return {**g,'saved':True,'cloud_pending':False}
        if action=='member_card_preview':
            kind,returning,p=cards.preview_patch(kw['payload']);calls.append((kind,p,returning))
            png=asyncio.run(cards.preview_member_card(m,{**cfg,**p},kind,returning));return {'image':base64.b64encode(png).decode()}
        return {}
    with patch.object(dashboard,'current',return_value=u),patch.object(dashboard,'require_guild',return_value=u),patch.object(dashboard,'bridge',side_effect=bridge),patch('nexus_web_season.load',return_value={**DEFAULT,'effect':'snow'}),patch.object(cards,'avatar_bytes',AsyncMock(return_value=raw)):
        client=dashboard.app.test_client();res=client.get('/server/'+GID);assert res.status_code==200
        # Real page, focused scripts. Other modules are unrelated to this test.
        html=res.get_data(as_text=True)
        html=re.sub(r'<script\b[^>]*src="([^"]+)"[^>]*></script>',lambda match:match.group(0) if match.group(1).split('?')[0] in ['/static/app.js','/static/member-cards.js','/static/season.js'] else '',html)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            from concurrent.futures import ThreadPoolExecutor
            pool=ThreadPoolExecutor(max_workers=1)
            def fixture_fetch(url,opts):
                def request():
                    r=client.open(url,method=opts.get('method','GET'),headers=opts.get('headers',{}),data=opts.get('body'))
                    return dict(ok=200<=r.status_code<300,status=r.status_code,data=r.get_json(silent=True) or {})
                return pool.submit(request).result()
            page.expose_function('fixtureFetch',fixture_fetch)
            page.set_content(re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S))
            for ref in re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"?]+)',html):
                f=ROOT/ref.lstrip('/')
                if f.is_file():page.add_style_tag(path=str(f))
            page.evaluate("window.fetch=async (url,opts={})=>{const r=await window.fixtureFetch(String(url),opts);return {ok:r.ok,status:r.status,json:async()=>r.data};}")
            for name in ['app.js','member-cards.js','season.js']:page.add_script_tag(path=str(ROOT/'static'/name))
            page.locator('#dmwelcome_enabled').scroll_into_view_if_needed();page.wait_for_function("document.querySelector('[data-member-card-preview=dmwelcome] [data-preview-image]').src.startsWith('data:image/png')")
            assert page.locator('#dmwelcome_mode').input_value()=='embed';assert not page.locator('#dmwelcome_enabled').is_checked()
            assert '¡Bienvenido a Nexus Community!' in page.locator('[data-dm-title]').inner_text();assert 'Nexus Community' in page.locator('[data-dm-body]').inner_text()
            img=page.locator('[data-member-card-preview=dmwelcome] [data-preview-image]');before=img.get_attribute('src');page.locator('#dmwelcome_card_accent').fill('#ff00ff');page.wait_for_function("old=>document.querySelector('[data-member-card-preview=dmwelcome] [data-preview-image]').src!==old",arg=before)
            im=Image.open(io.BytesIO(base64.b64decode(img.get_attribute('src').split(',')[1])));assert (255,0,255) in set(im.getdata())
            page.locator('#dmwelcome_title').fill('Hola {user}');page.locator('#dmwelcome_message').fill('Mensaje de **{server}**');page.locator('#dmwelcome_enabled').check();page.locator('#dmwelcome_mode').select_option('text');assert page.locator('[data-dm-title]').inner_text()=='Hola Miembro de ejemplo';assert page.locator('[data-dm-body] strong').inner_text()=='Nexus Community';assert page.locator('[data-dm-message]').evaluate("e=>e.classList.contains('is-text')")
            page.locator('#bienvenida-dm button[type=submit]').click();page.wait_for_function("document.querySelector('#bienvenida-dm .save-status').textContent.includes('guardado localmente')");assert cfg['dmwelcome_enabled'] and cfg['dmwelcome_mode']=='text' and cfg['dmwelcome_card_accent']=='#FF00FF'
            page.locator('#dmwelcome_card_template').select_option('original');assert '/static/showcase/welcome.gif' in img.get_attribute('src');page.locator('#dmwelcome_card_template').select_option('center');page.wait_for_function("document.querySelector('[data-member-card-preview=dmwelcome] [data-preview-image]').src.startsWith('data:image/png')")
            for kind in ['welcome','goodbye']:
                page.locator('#'+kind+'_card_template').select_option('glass');page.locator('#'+kind+'_card_template').scroll_into_view_if_needed();loc=f'[data-member-card-preview={kind}] [data-preview-image]';page.wait_for_function("s=>document.querySelector(s).src.startsWith('data:image/png')",arg=loc);old=page.locator(loc).get_attribute('src');page.locator('#'+kind+'_card_text_color').fill('#ff0000');page.wait_for_function("([s,old])=>document.querySelector(s).src!==old",arg=[loc,old])
            assert page.locator('#ng-season-rain').evaluate("e=>getComputedStyle(e).pointerEvents==='none' && e.width>0")
            page.wait_for_function("()=>{let c=document.querySelector('#ng-season-rain');return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)}")
            page.emulate_media(reduced_motion='reduce');assert not page.locator('#ng-season-rain').is_visible();page.emulate_media(reduced_motion='no-preference');page.set_viewport_size({'width':390,'height':844});page.locator('#dmwelcome_title').scroll_into_view_if_needed();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert not errors,errors
            # Halloween uses the same canvas on dashboard, not just public pages.
            halloween=browser.new_page(viewport={'width':800,'height':600});halloween.set_content('<canvas id="ng-season-rain" data-effect="pumpkins"></canvas><div class="ng-dashboard-shell"></div>');halloween.add_style_tag(path=str(ROOT/'static/season.css'));halloween.add_script_tag(path=str(ROOT/'static/season.js'))
            halloween.wait_for_function("()=>{let c=document.querySelector('#ng-season-rain');return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)}")
            assert halloween.locator('#ng-season-rain').evaluate("e=>getComputedStyle(e).pointerEvents==='none'")
            browser.close();pool.shutdown();print('Chromium: defaults, actual PNG colors, message/mode preview, save, original/center, welcome/goodbye live preview, snow and pumpkin canvas, reduced motion, mobile OK; PNG requests:',len(calls))
if __name__=='__main__':run()
