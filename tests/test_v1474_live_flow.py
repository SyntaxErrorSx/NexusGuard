"""Exercise the uploaded bot's actual gateway handler (Discord transport simulated)."""
import ast, sys, unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
from nexus_v142_guard import detect_scam
import nexus_custom_commands

class GatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg={'anti_scam':True,'anti_scam_accion':'mute','scam_custom_domains':['.vercel.app'],'emergency_mode':False,'lockdown_mode':False,'captcha':False}
        self.ai=AsyncMock(return_value=True); self.scam=AsyncMock();self.prefix=AsyncMock(return_value=False)
        self.guild=NS(id=1,owner_id=9)
        self.message=NS(content='<@123> hola',attachments=[],guild=self.guild,channel=NS(id=4),author=NS(id=2,bot=False,guild_permissions=NS(administrator=False)))
        self.review=Mock();self.afk=AsyncMock();self.mod=AsyncMock(return_value=False);self.protect=AsyncMock(return_value=False)
        modules={'nexus_v142_guard':NS(protect_message=self.protect,detect_scam=detect_scam),'nexus_v12':NS(enforce=AsyncMock(return_value=False)), 'nexus_trap':NS(handle_message=AsyncMock(return_value=False)), 'nexus_ai_review':NS(queue_review=self.review),'nexus_v14':NS(moderate=self.mod,xp_gain=AsyncMock(),cfg=lambda *_:{'levels':{'enabled':False}},afk_message=self.afk),'nexus_custom_commands':NS(on_prefix=self.prefix)}
        self.patcher=patch.dict(sys.modules,modules);self.patcher.start();self.addCleanup(self.patcher.stop)
        env=dict(discord=NS(Message=object),bot=NS(nexus_initialized=True),datetime=datetime,timezone=timezone, get_cached_guild_cfg=lambda _:self.cfg, get_guild_cfg=lambda _:self.cfg,config=NS(OWNER_IDS=[]),log_guild=AsyncMock(),automod_notice=AsyncMock(),es_exento=lambda uid:uid!=self.message.author.id or self.exempt,es_owner=lambda _:False,active_tickets_advanced={},verificar_rate_limit=AsyncMock(return_value=True),captcha_pendiente={},manejar_scam=self.scam,nexus_ai_mention=self.ai)
        self.exempt=True # skip unrelated legacy automod rules for clean test; actual protection and scam tested separately
        tree=ast.parse((Path(__file__).resolve().parents[1]/'bot.py').read_text())
        funcs=[n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name in ('on_message','on_message_edit')]
        for fn in funcs:fn.decorator_list=[]
        exec(compile(ast.Module(body=funcs,type_ignores=[]),'gateway','exec'),env)
        self.handle=env['on_message'];self.edit=env['on_message_edit']
    async def test_clean_message_reaches_ai(self):
        await self.handle(self.message);self.ai.assert_awaited_once_with(self.message)
    async def test_custom_failure_does_not_silence_ai(self):
        self.prefix.side_effect=ModuleNotFoundError('optional module');await self.handle(self.message);self.ai.assert_awaited_once()
    async def test_review_and_afk_failure_do_not_silence_ai(self):
        self.review.side_effect=ValueError();self.afk.side_effect=OSError();await self.handle(self.message);self.ai.assert_awaited_once()
    async def test_protection_keeps_priority(self):
        self.protect.return_value=True;await self.handle(self.message);self.ai.assert_not_awaited()
    async def test_blocked_suffix_routes_to_scam_not_ai(self):
        self.exempt=False;self.message.content='https://demo.vercel.app';await self.handle(self.message);self.scam.assert_awaited_once();self.assertTrue(self.scam.await_args.args[1]['suffix_only']);self.ai.assert_not_awaited()
    async def test_edited_scam_routes_to_same_handler(self):
        self.exempt=False;before=NS(author=self.message.author,guild=self.guild,content='hello',attachments=[]);self.message.content='https://demo.vercel.app';await self.edit(before,self.message);self.scam.assert_awaited_once()
    async def test_admin_exemption(self):
        self.message.author.guild_permissions.administrator=True;self.message.content='https://demo.vercel.app';await self.handle(self.message);self.scam.assert_not_awaited()
