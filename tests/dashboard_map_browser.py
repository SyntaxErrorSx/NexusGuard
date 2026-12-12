from pathlib import Path
import os, base64
from unittest.mock import patch
from types import SimpleNamespace as NS
from urllib.parse import urlsplit
import json,mimetypes
from playwright.sync_api import sync_playwright
import dashboard
from dashboard_fields import SECTIONS
from nexus_dashboard_overview import module_map
from jinja2 import StrictUndefined
ROOT=Path(__file__).resolve().parents[1];os.chdir(ROOT);gid='123456789012345678';uid='223456789012345678'
fields={f[0]:False if f[2]=='bool' else [] if f[2] in ('words','ids') else '' for s in SECTIONS for f in s[3]}
fields.update(anti_alts=True,anti_scam=True,anti_everyone=True,anti_invite=True,anti_zalgo=True,anti_repeticion=True,anti_bots_externos=True,welcome_auto=True,ai_enabled=True,web_showcase_public=False)
fields['welcome_mode']='embed';fields['captcha_method']='code';fields['captcha_length']='6';fields['welcome_message']='Bienvenido {user}'
mapdata=module_map(fields,staff=True,sections=[s[0] for s in SECTIONS],defense={'nuke_enabled':True,'raid_auto':False},logs=False)
guild=dict(id=gid,name='NexusMusic Support',icon='/static/favicon.png',members=128,channels=[{'id':'123456789012345679','name':'general'}],link_channels=[],verification_roles=[],config=fields,moderation=True,access_owner=True,access_level='owner',filter_rank=0,showcase_allowed=True,embed_studio=True,premium={'name':'Nexus Sovereign','active':True},module_map=mapdata)
u={'profile':{'id':uid,'username':'NexusAdmin','avatar':None,'global_name':'NexusAdmin'},'csrf':'fixture','token_expires':float('inf')}
def run():
    with patch.object(dashboard,'current',return_value=u),patch.object(dashboard,'require_guild',return_value=u),patch.object(dashboard,'bridge',return_value=guild),patch('config.OWNER_IDS',[int(uid)]):
        c=dashboard.app.test_client();r=c.get('/server/'+gid);assert r.status_code==200,r.status_code;html=r.get_data(as_text=True);pr=c.get('/server/'+gid+'/premium2.html');assert pr.status_code==200,pr.status_code;premium=pr.get_data(as_text=True)
        assert 'Volver al panel' in premium and 'Suscripciones personales' in premium
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']);page=browser.new_page(viewport={'width':1600,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        import re
        # Network is intentionally blocked in the test environment. Render actual Flask
        # HTML and load local assets; simulate HTTP responses in the browser.
        fixture_html=html.replace('/static/favicon.png','data:image/png;base64,'+base64.b64encode((ROOT/'static/favicon.png').read_bytes()).decode())
        page.set_content(re.sub(r'<script\b[^>]*>.*?</script>','',fixture_html,flags=re.S))
        for ref in re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"?]+)',html):
            f=ROOT/ref.lstrip('/')
            if f.is_file():page.add_style_tag(path=str(f))
        page.evaluate("""({mapdata,fields})=>{window.mockNews=[];window.mockRemoved=[];window.mockFindings=[{severity:'urgent',title:'@everyone · Gestionar canales',detail:'Puede modificar o borrar canales.',role_id:'1',permission:'manage_channels',expected:'16',fixable:true},{severity:'warning',title:'Staff · Gestionar roles',detail:'Revisa si necesita el permiso.',fixable:false}];window.fetch=async(url,opts)=>{const path=String(url),p=opts?.body?JSON.parse(opts.body):null;let data;if(path.startsWith('/api/config/'))data={config:fields,module_map:mapdata,filter_rank:0,saved:true};else if(path.startsWith('/api/dashboard-news/')){if(p?.action==='publish')mockNews.push({...p,id:'1',at:'2026-12-01T18:00:00Z'});if(p?.action==='delete')mockNews=[];data={items:mockNews,owner:true};}else if(path.startsWith('/api/permission-audit/')){if(p){mockRemoved.push(p);mockFindings.shift();data={removed:true};}else data={roles:7,channels:12,total_channels:12,urgent:mockFindings.filter(x=>x.severity==='urgent').length,warnings:1,info:0,findings:mockFindings};}else return {ok:false,json:async()=>({error:'Fixture sin servicio externo'})};return {ok:true,json:async()=>data};};}""",{'mapdata':mapdata,'fields':fields})
        # Load the real navigation and dashboard code. The common app is also loaded
        # for its confirmation and config handlers; no actual bot services are called.
        for ref in ['app.js','v14.js','dashboard-map.js']:
            page.add_script_tag(path=str(ROOT/'static'/ref))
        page.wait_for_selector('.ngmap-tile');assert page.locator('.ngmap-tile').count()>25;assert page.locator('#ngmap-score').inner_text()==str(mapdata['score']);page.screenshot(path=str(Path(os.environ.get('NEXUS_PREVIEW_DIR','/tmp'))/'NexusGuard_Dashboard_Mapa_Preview.png'))
        page.locator('#ngmap-pending').click();assert page.locator('.ngmap-tile[data-state=on]').count()==0;page.locator('#ngmap-pending').click();page.locator('.ngmap-tile').filter(has_text='AntiAlts').click();page.wait_for_selector('#seguridad');page.locator('.sidebar a[href="#ng-panel-guide"]').click();page.wait_for_selector('#ng-panel-guide');page.locator('.sidebar a[href="#ng-news"]').click();page.locator('#ng-news-form input[name=title]').fill('NexusGuard · Actualización');page.locator('#ng-news-form textarea').fill('Nuevos módulos y mejoras de seguridad.');page.locator('#ng-news-form button[type=submit]').click();page.wait_for_selector('.ng-news-item');assert page.evaluate('mockNews.length')==1;page.locator('.sidebar a[href="#permission-audit"]').click();page.wait_for_selector('.ng-audit-item');assert page.locator('#ng-audit-summary').is_visible();page.screenshot(path=str(Path(os.environ.get('NEXUS_PREVIEW_DIR','/tmp'))/'NexusGuard_Dashboard_Auditoria_Preview.png'));page.locator('#ng-audit-filter').select_option('urgent');assert page.locator('.ng-audit-item').count()==1;page.locator('.ng-audit-item button').click();page.locator('.nexus-confirm-accept').click();page.wait_for_function('document.getElementById("ng-audit-status").textContent.includes("Permiso retirado")');assert page.evaluate('mockRemoved[0].permission')=='manage_channels';page.locator('.sidebar a[href="#principal"]').click();page.wait_for_selector('.ngmap-tile');page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200);assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),page.evaluate('({sw:document.documentElement.scrollWidth,iw:innerWidth})');page.screenshot(path=str(Path(os.environ.get('NEXUS_PREVIEW_DIR','/tmp'))/'NexusGuard_Dashboard_Movil_Preview.png'));assert page.locator('.ng-premium-nav').get_attribute('href').endswith('/premium2.html');assert not errors,errors;browser.close();print('Browser: map, pending filter, navigation, guide, owner news, audit filter, confirmed removal, mobile, premium link OK')

if __name__=='__main__':run()
