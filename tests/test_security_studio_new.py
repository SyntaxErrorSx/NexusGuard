import io,unittest,tempfile,time,os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock,patch
from PIL import Image
from nexus_rank_card import render_card,member_badge,progress_values
from nexus_antialts import risk_tier,quarantine
from nexus_embed_studio import policy,global_update,effective_style
from nexus_verification_panel import VerificationService,record_verified,code_image,activity_action
from nexus_v142_security import rule_match,_history
from dashboard_fields import validate_patch

class TestSecurityStudio(unittest.IsolatedAsyncioTestCase):
    def test_rank_badges_and_progress(self):
        g=NS(owner_id=1);p=NS(administrator=True)
        self.assertEqual(member_badge(NS(id=1,guild=g,guild_permissions=p)),'owner')
        self.assertEqual(member_badge(NS(id=2,guild=g,guild_permissions=p)),'admin')
        self.assertEqual(member_badge(NS(id=3,guild=g,guild_permissions=NS(manage_guild=True))),'staff')
        self.assertEqual(member_badge(NS(id=3,guild=g,guild_permissions=NS())),'')
        a=io.BytesIO();Image.new('RGB',(192,192),'#317c65').save(a,'PNG')
        x=Image.open(io.BytesIO(render_card('Test','Guild',150,1,100,400,1,avatar=a.getvalue(),badge='owner')))
        y=Image.open(io.BytesIO(render_card('Test','Guild',350,1,100,400,1,avatar=a.getvalue(),badge='owner')))
        self.assertEqual(x.getpixel((144,176)),(49,124,101));self.assertNotEqual(x.getpixel((700,263)),y.getpixel((700,263)))
        self.assertEqual(progress_values(400,400,900)[2],0)
    def test_four_risk_tiers(self):
        self.assertEqual(risk_tier(30,True),'low');self.assertEqual(risk_tier(30,False),'medium');self.assertEqual(risk_tier(30,True,True),'high');self.assertEqual(risk_tier(30,False,False,True),'critical');self.assertEqual(risk_tier(60*86400,False),'normal')
    async def test_quarantine_rolls_back_if_visible(self):
        role=object();dest=NS(id=1,type='text',permissions_for=lambda _:NS(view_channel=True));other=NS(id=2,type='text',permissions_for=lambda _:NS(view_channel=True));g=NS(get_role=lambda _:role,get_channel=lambda _:dest,text_channels=[dest],channels=[dest,other]);m=NS(guild=g,id=10,roles=[],add_roles=AsyncMock(),remove_roles=AsyncMock());g.fetch_member=AsyncMock(return_value=NS(roles=[role]))
        with patch('nexus_v142_security.verification_role',return_value=True):
            with self.assertRaises(ValueError):await quarantine(m,{'captcha_pending_role':1,'captcha_channel':1})
            m.remove_roles.assert_awaited_once();g.channels=[dest];self.assertTrue(await quarantine(m,{'captcha_pending_role':1,'captcha_channel':1}))
    def test_config_fields(self):
        self.assertEqual(validate_patch({'captcha_method':'both','welcome_auto':True,'welcome_title':'Welcome'})['captcha_method'],'both')
        with self.assertRaises(ValueError):validate_patch({'captcha_method':'random'})
        with self.assertRaises(ValueError):validate_patch({'anti_alts_confirmed_ids':['x']})
    def test_global_lock(self):
        with tempfile.TemporaryDirectory() as d,patch('nexus_embed_studio.POLICY_FILE',str(Path(d)/'policy.json')):
            g=NS(id=1);bot=NS(get_guild=lambda _:g);local={'title':'Local'};glob={'title':'Global'}
            global_update('nivel',glob,False,1);self.assertEqual(effective_style(bot,g,'nivel',local)[0],local)
            global_update('nivel',glob,True,1);self.assertEqual(effective_style(bot,g,'nivel',local)[0],glob)
            self.assertTrue(policy()['nivel']['locked'])
    def test_captcha_record_and_image(self):
        cfg={};persist=Mock();record_verified(cfg,1,'code_panel',persist);self.assertEqual(cfg['verification_history']['1']['method'],'code_panel');persist.assert_called_once();self.assertEqual(Image.open(code_image('A8B9')).size,(440,135))
    async def test_code_and_activity_checks(self):
        v,p=object(),object();g=NS(id=3,name='Guild');m=NS(id=4,guild=g,roles=[p],add_roles=AsyncMock(),remove_roles=AsyncMock());g.fetch_member=AsyncMock(return_value=m);cfg={'captcha_length':'6','captcha_method':'both'};old={(3,4):{'codigo':'ABC'}};service=VerificationService(NS(),lambda _:cfg,Mock(),old);service.check=Mock(return_value=(cfg,v,p))
        code=service.start(m,5);self.assertEqual(len(code),6)
        with self.assertRaises(ValueError):service.start(m,5)
        with self.assertRaises(ValueError):await service.finish(m,5,'WRONG!')
        await service.finish(m,5,code);m.add_roles.assert_awaited_once();m.remove_roles.assert_awaited_once();self.assertNotIn((3,4),old)
        with patch('nexus_verification_panel.activity_member',new_callable=AsyncMock,return_value=(m,5)):
            d=await activity_action(service,4,'instance','start')
            with self.assertRaises(ValueError):await activity_action(service,4,'instance','finish',d['challenge'])
            service.activity_pending[(3,4)]['start']-=5
            self.assertTrue((await activity_action(service,4,'instance','finish',d['challenge']))['verified'])
            with self.assertRaises(ValueError):await activity_action(service,4,'instance','finish',d['challenge'])
    def test_automod_new_rules_and_edit_dedup(self):
        _history.clear();m=NS(id=1,content='x'*30,mentions=[],role_mentions=[],stickers=[],attachments=[],guild=NS(id=20),author=NS(id=4))
        self.assertEqual(rule_match(m,{'char_repeat':True}),'Repetición abusiva de caracteres');m.content='hola';s={'duplicate':True,'burst':True}
        for _ in range(10):self.assertEqual(rule_match(m,s),'')
        m.id=2;self.assertEqual(rule_match(m,s),'');m.id=3;self.assertEqual(rule_match(m,s),'Texto duplicado')
        m.content=' '.join(['https://example.com']*5);self.assertEqual(rule_match(m,{'url_burst':True}),'Demasiados enlaces en un mensaje')
