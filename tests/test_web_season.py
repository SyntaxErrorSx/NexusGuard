import ast
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from jinja2 import Environment, FileSystemLoader, select_autoescape
import nexus_web_season as s
from nexus_storage import Store, table_for

ROOT = Path(__file__).resolve().parents[1]

def date(m,d):
    return datetime(2026,m,d,12,tzinfo=s.COLOMBIA)

class SeasonTests(unittest.TestCase):
    def test_season_boundaries(self):
        for m,d,expected in [(9,30,'classic'),(10,1,'halloween'),(10,31,'halloween'),(11,1,'halloween'),(11,2,'classic'),(11,29,'classic'),(11,30,'christmas'),(12,31,'christmas'),(1,1,'classic')]:
            with self.subTest(m=m,d=d): self.assertEqual(s.season(date(m,d)),expected)
    def test_colombia_not_utc(self):
        self.assertEqual(s.season(datetime(2026,11,30,4,59,tzinfo=timezone.utc)),'classic')
        self.assertEqual(s.season(datetime(2026,11,30,5,0,tzinfo=timezone.utc)),'christmas')
    def test_defaults_and_favicon_independent(self):
        v=s.presentation(s.DEFAULT,'/',True,date(12,3));self.assertEqual(v['effect'],'off');self.assertEqual(v['favicon'],'/static/season/christmas.svg');self.assertEqual(v['promo_src'],'/static/season/christmas.svg')
    def test_auto_and_manual(self):
        for m,d,e in [(10,1,'pumpkins'),(11,30,'snow'),(7,1,'off')]:
            self.assertEqual(s.presentation(dict(s.DEFAULT,effect='auto'),'/',False,date(m,d))['effect'],e)
        self.assertEqual(s.presentation(dict(s.DEFAULT,effect='snow'),'/tienda',False,date(7,1))['effect'],'snow')
    def test_dashboard_effect_without_promo(self):
        for path in ['/dashboard','/dashboard/commerce','/dashboard/global-bans','/server','/server/123']:
            v=s.presentation(dict(s.DEFAULT,effect='snow',promo_icon='custom',image_url='https://example.org/icon.png'),path,True,date(12,1));self.assertEqual(v['effect'],'snow');self.assertFalse(v['image_origin']);self.assertFalse(v['promo_src'])
    def test_custom_icon_csp(self):
        c=s.validate(dict(s.DEFAULT,promo_icon='custom',image_url='https://cdn.example.org/icon.png?x=1&y=2'))
        self.assertEqual(s.presentation(c,'/premium',True,date(12,1))['image_origin'],'https://cdn.example.org')
        self.assertEqual(s.presentation(c,'/premium',False,date(12,1))['image_origin'],'')
    def test_invalid_urls_and_modes(self):
        for url in ['http://example.org/img.png','javascript:alert(1)','https://localhost/img','https://127.0.0.1/img','https://test.local/img','https://a.example.org:8080/img','https://user:secret@example.org/img','https://a.example.org;script-src/img','https://a.example.org/img\n','https://a.example.org/img#fragment','https://a.example.org\\@x.example.org/a','']:
            with self.subTest(url=url),self.assertRaises(ValueError):s.image_origin(url)
        for row in [{'effect':'invalid'},{'promo_icon':'custom','image_url':''},{'image_url':42}]:
            with self.assertRaises(ValueError):s.validate(row)
    def test_storage_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(s,'FILE',str(Path(tmp)/'ng_web_season.json')):
            self.assertEqual(s.load(),s.DEFAULT)
            expected=s.save(dict(s.DEFAULT,effect='pumpkins',promo_icon='halloween'))
            self.assertEqual(s.load(),expected)
            self.assertEqual(table_for('ng_web_season.json'),'ng_config')
            self.assertEqual(Store(tmp).files()['ng_web_season.json'],expected)
    def test_template_render_public_and_dashboard(self):
        env=Environment(loader=FileSystemLoader(ROOT/'templates'),autoescape=select_autoescape(['html']))
        for path in ['/premium','/dashboard/commerce','/server/123']:
            settings=dict(s.DEFAULT,effect='snow',promo_icon='christmas'); v=s.presentation(settings,path,True,date(12,1))
            html=env.get_template('base.html').render(request=NS(path=path),seasonal=v,lang='es',T=lambda es,en:es,csrf='',user=None,commerce_campaign={'title':'Navidad','discount':20,'end':123},share_origin='https://example.org',invite_url='',support_url='https://example.org')
            self.assertIn('id="ng-season-rain"',html)
            self.assertEqual('id="ngc-promo"' in html,path=='/premium')
            self.assertIn('href="/static/season/christmas.svg"',html)
            self.assertEqual('class="ng-season-promo-image"' in html,path=='/premium')
    def test_actual_handler_guards_before_write(self):
        # Run the actual route function with controlled request/auth functions,
        # without requiring Flask or a network session.
        tree=ast.parse((ROOT/'dashboard.py').read_text());f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='commerce_season_save');f.decorator_list=[]
        class Rejected(Exception):pass
        def abort(code,**kw):raise Rejected(code)
        verify=Mock(); save=Mock(); scope={'require_user':lambda:{'profile':{'id':'10'}},'verify_csrf':verify,'abort':abort,'request':NS(form={'effect':'snow','promo_icon':'auto'}),'web_season':NS(save=save),'redirect':lambda url,code:(url,code)}
        exec(compile(ast.Module(body=[f],type_ignores=[]),'<route>','exec'),scope)
        with patch.dict(sys.modules,{'config':NS(OWNER_IDS=[20])}):
            with self.assertRaises(Rejected):scope['commerce_season_save']()
            verify.assert_not_called();save.assert_not_called()
        with patch.dict(sys.modules,{'config':NS(OWNER_IDS=[10])}):
            verify.side_effect=Rejected(403)
            with self.assertRaises(Rejected):scope['commerce_season_save']()
            save.assert_not_called();verify.side_effect=None
            self.assertEqual(scope['commerce_season_save']()[1],303);save.assert_called_once_with({'effect':'snow','promo_icon':'auto','image_url':''})
    def test_security_header_uses_only_validated_origin(self):
        tree=ast.parse((ROOT/'dashboard.py').read_text());f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='security');f.decorator_list=[]
        scope={'g':NS(seasonal_image_origin='https://cdn.example.org'),'request':NS(path='/premium')}
        exec(compile(ast.Module(body=[f],type_ignores=[]),'<security>','exec'),scope)
        r=scope['security'](NS(headers={}));csp=r.headers['Content-Security-Policy'];self.assertIn('https://cdn.example.org;',csp);self.assertIn("script-src 'self'; style-src 'self'",csp);self.assertNotIn('unsafe-inline',csp)
        scope['g']=NS();self.assertNotIn('https://cdn.example.org',scope['security'](NS(headers={})).headers['Content-Security-Policy'])
if __name__=='__main__': unittest.main()
