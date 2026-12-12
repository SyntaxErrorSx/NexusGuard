import unittest, tempfile, asyncio
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
import nexus_v14 as v
from nexus_premium import Premium
from nexus_v14_connections import authorization
from nexus_v14_extras import gift_snapshot
from nexus_languages import label
G1=123456789012345678;G2=223456789012345678;U=323456789012345678;A=423456789012345678
class V14Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        for key in ('PERSONAL','RUNTIME'):
            p=patch.object(v,key,str(Path(self.temp.name)/key));p.start();self.addCleanup(p.stop)
    def test_limits(self):
        self.assertEqual(v.LIMITS['messages'],(5,10,20,40,80));self.assertEqual(v.LIMITS['custom'],(0,3,8,20,50))
    def test_disabled_guild_isolation(self):
        cfg={G1:{'v14':{'disabled':['ping']}}};bot=NS(v12_get_cfg=lambda gid:cfg.get(gid,{}));self.assertTrue(v.disabled(bot,NS(id=G1),'ping'));self.assertFalse(v.disabled(bot,NS(id=G2),'ping'));self.assertTrue(v.protect('ajustes sync'))
    def test_case_isolation(self):
        v.record_case(G1,'ban',U,A,'test');v.record_case(G2,'kick',U,A,'test');v.record_case(G1,'restore',U,A,'test')
        self.assertEqual([r['id'] for r in v.runtime(G1)['cases']],[1,2]);self.assertEqual(v.runtime(G2)['cases'][0]['action'],'kick')
    def test_privacy(self):
        v.save_personal(U,{'blocked':[str(A)]});self.assertFalse(v.vote_allowed(U,A));self.assertFalse(v.vote_allowed(A,U));self.assertTrue(v.vote_allowed(A,G1))
    def test_reminder_and_level(self):
        v.add_reminder(U,10,'test');self.assertEqual(v.personal(U)['reminders'][0]['body'],'test');self.assertEqual(v.personal(A),{});self.assertEqual(v.level_for(399),1);self.assertEqual(v.level_for(400),2)
    def test_invalid(self):
        for call in [lambda:v.validate_item(None,None,'messages',[]),lambda:v.settings(None,None,'levels',[],0),lambda:v.settings(None,None,'levels',{'rate':3},0),lambda:v.https('http://example.org'),lambda:v.zone('invalid/timezone')]:
            with self.assertRaises((ValueError,PermissionError)):call()
    def test_gift_idempotence(self):
        p=Premium(Path(self.temp.name)/'premium.json',clock=lambda:1000);g='a'*32;one=p.grant_gift(U,'aegis',30,A,g);two=p.grant_gift(U,'aegis',30,A,g);self.assertEqual(one['expires'],two['expires'])
        with self.assertRaises(ValueError):p.grant_gift(U,'eternity',30,A,'b'*32)
    def test_gift_privacy(self):
        r={'id':'x','buyer':str(U),'recipient':str(A),'status':'pending','channel':'private'};b=NS(premium_manager=lambda uid:False)
        with patch('nexus_v14_extras.gifts',return_value={'x':r}):self.assertEqual(gift_snapshot(b,A)['my_gifts'],[])
        r['status']='approved'
        with patch('nexus_v14_extras.gifts',return_value={'x':r}):self.assertNotIn('channel',gift_snapshot(b,A)['my_gifts'][0]);self.assertEqual(gift_snapshot(b,U)['my_gifts'][0]['channel'],'private')
    @patch.dict('os.environ',{'KICK_CLIENT_ID':'id','KICK_CLIENT_SECRET':'secret','TWITCH_CLIENT_ID':'id','TWITCH_CLIENT_SECRET':'secret'})
    def test_oauth(self):
        q=parse_qs(urlparse(authorization('kick','state','verifier')).query);self.assertEqual(q['scope'],['user:read']);self.assertEqual(q['code_challenge_method'],['S256']);self.assertNotIn('client_secret',q);self.assertTrue(q['redirect_uri'][0].endswith('/oauth/personal/kick/callback'));self.assertNotIn('secret',authorization('twitch','state','verifier'))
    def test_translations(self):
        self.assertEqual(label('de','Formularios'),'Formulare');self.assertEqual(label('pt','Seguridad'),'Segurança');self.assertEqual(label('fr','Roles automáticos'),'Rôles automatiques')
