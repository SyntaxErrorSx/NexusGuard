import asyncio
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path
import nexus_custom_commands as c
import nexus_v14 as v

GID=123456789012345678
UID=223456789012345678
TARGET=323456789012345678

class FakeHTTP(Exception):pass
class FakeEmbed:
    def __init__(self, **kw):self.kw=kw
    def set_image(self, **kw):self.image=kw
    def set_footer(self, **kw):self.footer=kw

class TestCustom(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.actor=NS(id=UID,display_name='Ada',name='ada',roles=[NS(id=1)],bot=False,guild_permissions=NS(manage_messages=True))
        self.permissions=NS(view_channel=True,send_messages=True,manage_messages=True,embed_links=True)
        self.channel=NS(id=55,name='general',permissions_for=lambda _:self.permissions,send=AsyncMock())
        self.dest=NS(id=56,name='anuncios',permissions_for=lambda _:self.permissions,send=AsyncMock())
        self.guild=NS(id=GID,name='Nexus',members=[self.actor,NS(bot=True)],member_count=2,chunked=True,roles=[NS(id=1),NS(id=2)],channels=[self.channel,self.dest],me=NS(id=123),get_channel=lambda x:self.dest if x==56 else self.channel)
        self.rule={'id':'cc','name':'miserver','body':'Hola {user}, {members} miembros','enabled':True}
        self.config={'v14':{'custom':[self.rule],'custom_prefix':{'enabled':True,'prefix':'!'}}}
        self.bot=NS(v12_get_cfg=lambda _:self.config,maintenance_check=lambda:False,get_context=AsyncMock(return_value=NS(command=None)))
        self.send=AsyncMock()
        self.perform=AsyncMock(return_value=NS(id=TARGET))
        self.check_actor=Mock()
        self.discord=NS(HTTPException=FakeHTTP,Embed=FakeEmbed,AllowedMentions=NS(none=lambda:None))
        self.mod=NS(perform=self.perform,check_actor=self.check_actor)
        self.audit=NS(effective=lambda *a:None,staff_channel=lambda *a:False,embed=Mock(),clean=lambda x:x,send=AsyncMock())
        self.conf=NS(OWNER_IDS=[],LEGACY_PREFIX=False,PREFIX='-')
        self.modules=patch.dict(sys.modules,{'discord':self.discord,'nexus_moderation':self.mod,'nexus_audit_logs':self.audit,'config':self.conf});self.modules.start();self.addCleanup(self.modules.stop)
    async def run_rule(self,args='',**kw):
        await c.execute(self.bot,self.guild,self.actor,self.channel,{**self.rule,**kw},args,self.send)
    def test_prefix_settings(self):
        for p in ['!','??','ng!','++','-']:
            self.assertEqual(v.settings(None,None,'custom_prefix',{'prefix':p,'enabled':True},1)['prefix'],p)
        for p in ['','abc','a b','a'*13,'<@']:
            with self.assertRaises(ValueError):c.validate_prefix({'prefix':p,'enabled':True})
        with self.assertRaises(ValueError):c.validate_prefix({'prefix':'!','enabled':'true'})
    def test_parse(self):
        self.assertEqual(c.parse('!MiServer Hola Mundo','!'),('miserver','Hola Mundo'))
        self.assertEqual(c.parse('ng!info','ng!'),('info',''))
        self.assertIsNone(c.parse('?miserver','!'));self.assertIsNone(c.parse('!','!'));self.assertIsNone(c.parse('!hi/','!'))
    def test_thread_deny(self):
        thread=NS(id=77,parent_id=55)
        self.assertTrue(c.permitted({'channels':['55'],'roles':['1']},self.actor,thread))
        self.assertFalse(c.permitted({'channels':['55'],'ignored_channels':['55']},self.actor,thread))
        self.assertFalse(c.permitted({'roles':['1'],'ignored_roles':['1']},self.actor,thread))
        self.assertFalse(c.permitted({'roles':['2']},self.actor,thread))
    async def test_reply(self):
        await self.run_rule();self.send.assert_awaited_once_with(content='Hola Ada, 2 miembros')
    async def test_stats(self):
        await self.run_rule(action='stats',body='');e=self.send.call_args.kwargs['embed'];self.assertIn('Miembros: 2',e.kw['description']);self.assertIn('Bots: 1',e.kw['description'])
    def test_partial_cache(self):
        self.guild.member_count=50;self.guild.chunked=False
        self.assertEqual(c.render('{members}/{bots}',self.guild,self.actor,self.channel,''),'50/1 (caché parcial)')
    async def test_ignored(self):
        await self.run_rule(channels=['55'],ignored_channels=['55']);self.assertTrue(self.send.call_args.kwargs['private'])
    async def test_role_and_arguments(self):
        await self.run_rule(roles=['2']);self.assertIn('No permitido',self.send.call_args.kwargs['content']);self.send.reset_mock();await self.run_rule(min_args=1);self.assertIn('Faltan',self.send.call_args.kwargs['content'])
    async def test_disabled(self):
        await self.run_rule(enabled=False);self.assertIn('desactivado',self.send.call_args.kwargs['content']);self.send.reset_mock();self.config['v14']['disabled']=['comunidad personalizado'];await self.run_rule();self.assertIn('desactivado',self.send.call_args.kwargs['content'])
    async def test_cooldown_shared(self):
        await self.run_rule(user_cooldown=60);await self.run_rule(user_cooldown=60);self.assertIn('espera',self.send.call_args.kwargs['content'])
    async def test_maintenance(self):
        self.bot.maintenance_check=lambda:True;await self.run_rule();self.assertIn('mantenimiento',self.send.call_args.kwargs['content'])
    async def test_announcement(self):
        await self.run_rule('Mensaje',action='announcement',destination='56',body='{args}');self.dest.send.assert_awaited_once_with(content='Mensaje',allowed_mentions=None);self.assertTrue(self.send.call_args.kwargs['private'])
    async def test_announcement_no_permission(self):
        self.permissions.manage_messages=False;await self.run_rule(action='announcement',destination='56');self.dest.send.assert_not_awaited();self.assertTrue(self.send.call_args.kwargs['private'])
    async def test_moderation(self):
        with patch.dict(sys.modules,{'nexus_v142_guard':NS(redact=lambda x:x)}):
            await self.run_rule(f'<@{TARGET}> motivo',action='timeout',minutes=15)
        self.check_actor.assert_called_once_with(self.guild,self.actor,'timeout');self.perform.assert_awaited_once_with(self.guild,self.actor,'timeout',TARGET,'motivo',15);self.assertTrue(self.send.call_args.kwargs['private'])
    async def test_moderation_denied(self):
        self.check_actor.side_effect=PermissionError('Sin permisos');await self.run_rule(f'<@{TARGET}>',action='kick');self.perform.assert_not_awaited();self.assertEqual(self.send.call_args.kwargs['content'],'Sin permisos')
    async def test_moderation_invalid_target(self):
        await self.run_rule('hola',action='timeout');self.perform.assert_not_awaited();self.assertIn('miembro',self.send.call_args.kwargs['content'])
    def message(self,content='!MiServer'):
        return NS(guild=self.guild,author=self.actor,channel=self.channel,content=content,webhook_id=None)
    async def test_prefix_actual_dispatch(self):
        with patch.object(v,'rank',return_value=1):
            self.assertTrue(await c.on_prefix(self.bot,self.message()));self.channel.send.assert_awaited_once_with(content='Hola Ada, 2 miembros',allowed_mentions=None)
    async def test_prefix_quota(self):
        with patch.object(v,'rank',return_value=0):self.assertFalse(await c.on_prefix(self.bot,self.message()))
        self.channel.send.assert_not_awaited()
    async def test_legacy_priority(self):
        self.conf.LEGACY_PREFIX=True;self.conf.PREFIX='!';self.bot.get_context.return_value=NS(command=object())
        with patch.object(v,'rank',return_value=1):self.assertFalse(await c.on_prefix(self.bot,self.message()))
        self.channel.send.assert_not_awaited()
    async def test_prefix_disabled(self):
        self.config['v14']['custom_prefix']['enabled']=False;self.assertFalse(await c.on_prefix(self.bot,self.message()));self.channel.send.assert_not_awaited()
    def test_no_recursive_template(self):
        self.actor.display_name='{members}';self.assertEqual(c.render('{user} {unknown}',self.guild,self.actor,self.channel,''),'{members} {unknown}')
    def test_web_filters(self):
        s=Path('static/v14.js').read_text();self.assertIn('customPicker(form,key,label',s);self.assertIn("module:'custom_prefix'",s);self.assertIn('hidden.multiple=true',s)
    async def test_dashboard_save_per_guild(self):
        class TextChannel:pass
        class VoiceChannel:pass
        class CategoryChannel:pass
        self.discord.TextChannel=TextChannel;self.discord.VoiceChannel=VoiceChannel;self.discord.CategoryChannel=CategoryChannel
        self.guild.channels=[];self.guild.roles=[];self.guild.me.display_name='Nexus';self.guild.me.display_avatar=NS(url='https://example.org/avatar.png')
        other={};self.bot.v12_get_cfg=lambda gid:self.config if gid==GID else other
        self.bot.v14_save=Mock();self.bot.v14_lock=asyncio.Lock()
        with patch.dict(sys.modules,{'nexus_privacy':NS(staff_allowed=lambda a,g:True)}),patch.object(v,'rank',return_value=1):
            result=await v.manage(self.bot,self.guild,self.actor,{'action':'settings','module':'custom_prefix','value':{'prefix':'ng!','enabled':True}},[])
        self.assertEqual(result['config']['custom_prefix'],{'prefix':'ng!','enabled':True});self.assertEqual(other,{});self.bot.v14_save.assert_called_once()
    def test_old_custom_record_validation(self):
        row=v.validate_item(self.guild,self.actor,'custom',{'name':'MiServer','body':'Hola'})
        self.assertEqual(row['name'],'miserver');self.assertEqual(row['action'],'reply');self.assertTrue(row['enabled'])
    def test_moderation_creation_validation(self):
        self.check_actor.side_effect=PermissionError('Sin permisos')
        with self.assertRaises(PermissionError):v.validate_item(self.guild,self.actor,'custom',{'name':'kick','action':'kick'})
