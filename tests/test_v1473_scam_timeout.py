"""Regression tests for AntiScam actions and timeout delivery without a live Discord connection."""
import ast
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
from nexus_v142_guard import detect_scam, effective_scam_action, change_config, scam_config

ROOT=Path(__file__).resolve().parents[1]

def message(body='',attachments=()):
    return NS(content=body,attachments=attachments)

class DetectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_nitro_image_default_timeout(self):
        a=NS(content_type='image/png',filename='test.png',size=1,read=AsyncMock(return_value=b'x'))
        result=await detect_scam(message('Nitro gratis',[a]),{})
        self.assertTrue(result['es_scam']);self.assertEqual(effective_scam_action({},result),'mute')
        self.assertEqual(effective_scam_action({'anti_scam_accion':'ban'},result),'mute')
        self.assertEqual(effective_scam_action({'anti_scam_accion':'warn'},result),'warn')
        self.assertEqual(effective_scam_action({'anti_scam_accion':'delete'},result),'delete')
        result=await detect_scam(message('Nitro gratis',[a]),{'scam_image_bait_sanction':False})
        self.assertEqual(effective_scam_action({},result),'delete')
        self.assertFalse((await detect_scam(message('Nitro gratis',[a]),{'scam_image_bait':False}))['es_scam'])
    async def test_suffix_only_and_combined(self):
        cfg={'scam_custom_domains':['.vercel.app'],'scam_custom_phrases':['custom fraud phrase']}
        result=await detect_scam(message('https://site.vercel.app'),cfg)
        self.assertEqual(effective_scam_action(cfg,result),'mute')
        self.assertEqual(effective_scam_action({**cfg,'scam_suffix_sanction':False},await detect_scam(message('https://site.vercel.app'),{**cfg,'scam_suffix_sanction':False})),'delete')
        self.assertEqual(effective_scam_action({**cfg,'anti_scam_accion':'ban'},result),'mute')
        result=await detect_scam(message('custom fraud phrase https://site.vercel.app'),cfg)
        self.assertEqual(effective_scam_action(cfg,result),'mute')
        result=await detect_scam(message('Nitro gratis https://site.vercel.app'),cfg)
        self.assertEqual(effective_scam_action(cfg,result),'mute')
        with patch('nexus_v142_security.attachment_risk',AsyncMock(return_value=True)):
            result=await detect_scam(message('https://site.vercel.app',[object()]),cfg)
        self.assertEqual(effective_scam_action(cfg,result),'mute')
    async def test_known_image_and_clean(self):
        with patch('nexus_v142_security.attachment_risk',AsyncMock(return_value=True)):
            result=await detect_scam(message('',[object()]),{})
        self.assertTrue(result['es_scam']);self.assertEqual(effective_scam_action({},result),'mute')
        self.assertFalse((await detect_scam(message('Hola comunidad'),{}))['es_scam'])
    def test_settings(self):
        cfg={'anti_scam_accion':'warn'};p=dict(action='save',enabled=True,credential=False,domains=[],phrases=[])
        change_config(cfg,p);self.assertEqual(scam_config(cfg)['scam_action'],'warn')
        change_config(cfg,{**p,'scam_action':'mute','image_bait_sanction':False});self.assertEqual(scam_config(cfg)['scam_action'],'mute');self.assertFalse(scam_config(cfg)['image_bait_sanction'])
        with self.assertRaises(ValueError):change_config(cfg,{**p,'scam_action':'invalid'})
        change_config(cfg,{**p,'scam_timeout_hours':24,'suffix_sanction':False});self.assertEqual(scam_config(cfg)['scam_timeout_hours'],24);self.assertFalse(scam_config(cfg)['suffix_sanction'])
        with self.assertRaises(ValueError):change_config(cfg,{**p,'scam_timeout_hours':673})
    def test_events_use_same_detector(self):
        src=(ROOT/'bot.py').read_text();tree=ast.parse(src)
        for name,arg in [('on_message','message'),('on_message_edit','after')]:
            fn=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name==name)
            code=ast.get_source_segment(src,fn);self.assertIn(f'await detect_scam({arg},cfg)',code);self.assertIn('await manejar_scam(',code)

class HTTPException(Exception):
    status=403
class NotFound(HTTPException):pass

class TimeoutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tree=ast.parse((ROOT/'bot.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='manejar_scam')
        self.cfg={};self.audit=AsyncMock();self.banner=Mock(return_value={});self.embed=Mock()
        self.discord=NS(Message=object,HTTPException=HTTPException,NotFound=NotFound,Embed=Mock(return_value=self.embed),AllowedMentions=NS(none=lambda:None))
        env=dict(discord=self.discord,datetime=datetime,timezone=timezone,bot=object(),get_guild_cfg=lambda _:self.cfg,log_guild=self.audit,record_guild_warn=Mock())
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'scam-handler','exec'),env);self.handler=env['manejar_scam']
        self.author=NS(bot=False,id=2,guild_permissions=NS(administrator=False),top_role=1,timeout=AsyncMock(),send=AsyncMock(),timed_out_until=None)
        self.guild=NS(id=1,name='test',owner_id=3,me=NS(top_role=9,guild_permissions=NS(moderate_members=True)))
        self.message=NS(guild=self.guild,author=self.author,delete=AsyncMock(),channel=NS(id=4,send=AsyncMock()))
    async def handle(self,result=None):
        with patch.dict(sys.modules,{'nexus_ui':NS(banner=self.banner)}):
            await self.handler(self.message,result or {'es_scam':True})
    async def test_14_hour_timeout_and_notices(self):
        start=datetime.now(timezone.utc);await self.handle({'es_scam':True,'image_bait':True});end=datetime.now(timezone.utc)
        self.message.delete.assert_awaited_once();self.author.timeout.assert_awaited_once();until=self.author.timeout.await_args.args[0]
        self.assertLessEqual(start+timedelta(hours=14),until);self.assertLessEqual(until,end+timedelta(hours=14))
        self.assertEqual(self.message.channel.send.await_args.kwargs['delete_after'],10);self.assertNotIn('delete_after',self.author.send.await_args.kwargs)
        self.assertIn('Timeout 14 h',self.audit.await_args.args[3])
    async def test_configurable_24_hours(self):
        self.cfg['scam_timeout_hours']=24;start=datetime.now(timezone.utc);await self.handle();until=self.author.timeout.await_args.args[0]
        self.assertGreaterEqual(until,start+timedelta(hours=24));self.assertIn('Timeout 24 h',self.audit.await_args.args[3])
    async def test_existing_longer_timeout(self):
        self.author.timed_out_until=datetime.now(timezone.utc)+timedelta(days=2);await self.handle();self.author.timeout.assert_not_awaited();self.assertIn('conservado',self.audit.await_args.args[3])
    async def test_missing_permission_reported(self):
        self.guild.me.guild_permissions.moderate_members=False;await self.handle();self.author.timeout.assert_not_awaited();self.message.delete.assert_awaited_once();self.assertIn('falta el permiso',self.audit.await_args.args[3])
    async def test_hierarchy_reported(self):
        self.author.top_role=9;await self.handle();self.author.timeout.assert_not_awaited();self.message.delete.assert_awaited_once();self.assertIn('jerarquía',self.audit.await_args.args[3])
    async def test_discord_rejection_reported(self):
        self.author.timeout.side_effect=HTTPException();await self.handle();self.assertIn('HTTP 403',self.audit.await_args.args[3]);self.assertNotIn('Timeout 14 h',self.audit.await_args.args[3])
    async def test_delete_error_does_not_block_timeout(self):
        self.message.delete.side_effect=HTTPException();await self.handle();self.author.timeout.assert_awaited_once();self.assertIn('No se pudo eliminar',self.audit.await_args.args[3])
    async def test_delete_only_no_timeout(self):
        await self.handle({'es_scam':True,'delete_only':True});self.author.timeout.assert_not_awaited();self.message.delete.assert_awaited_once()
    async def test_banner_failure_still_notifies_and_logs(self):
        self.banner.side_effect=OSError();await self.handle();self.author.timeout.assert_awaited_once();self.message.channel.send.assert_awaited_once();self.audit.assert_awaited_once()
    async def test_admin_exempt(self):
        self.author.guild_permissions.administrator=True;await self.handle();self.author.timeout.assert_not_awaited();self.message.delete.assert_not_awaited()
