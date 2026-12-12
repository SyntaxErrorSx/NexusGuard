import asyncio, io, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image
from nexus_rank_card import render_card, progress_values
import nexus_v14 as v
import nexus_announcements as ann
from nexus_owner_scope import prepare,prepare_guild

class RankTests(unittest.IsolatedAsyncioTestCase):
    def test_pixels_follow_xp(self):
        avatar=io.BytesIO();Image.new('RGB',(64,64),'#cc2244').save(avatar,'PNG')
        imgs=[]
        for xp in (100,250,399):
            img=Image.open(io.BytesIO(render_card('Member','Guild',xp,1,100,400,1,avatar=avatar.getvalue())))
            self.assertEqual(img.size,(1000,360));self.assertEqual(img.format,'PNG');self.assertEqual(img.getpixel((136,180)),(204,34,68))
            imgs.append(sum(img.getpixel((x,263))==(212,175,55) for x in range(265,951)))
        self.assertEqual(imgs[0],0);self.assertLess(imgs[0],imgs[1]);self.assertLess(imgs[1],imgs[2]);self.assertEqual(progress_values(250,100,400),(150,300,.5))
        self.assertEqual(progress_values(400,400,900)[2],0)
    def test_rank_matches_server_top(self):
        g=NS(get_member=lambda uid: uid if uid!=4 else None)
        self.assertEqual(v.rank_position(g,{'4':{'xp':900},'2':{'xp':500},'3':{'xp':500}},3,500),2)
    async def test_xp_gain_persists_and_level_up(self):
        g=NS(id=11,system_channel=NS(),get_channel=lambda _:None);m=NS(id=12,guild=g,bot=False,roles=[])
        bot=NS(v12_get_cfg=lambda _:{'v14':{'levels':{'enabled':True}}})
        with tempfile.TemporaryDirectory() as d,patch.object(v,'RUNTIME',str(Path(d)/'xp.json')),patch.object(v,'rank',return_value=0),patch.object(v,'apply_level_rewards',new_callable=AsyncMock),patch.object(v,'announce_level',new_callable=AsyncMock) as announce,patch.object(v.time,'time',side_effect=[1000,1001,1061,1122,1183,1244,1305,1366]):
            for _ in range(8):await v.xp_gain(bot,m,99)
            self.assertEqual(v.xp_data(11)['12']['xp'],105);self.assertEqual(v.xp_data(22),{});self.assertEqual(announce.await_count,1);self.assertEqual(announce.call_args.args[-3:],(0,1,105))
    async def test_embed_and_text_attach_png(self):
        m=NS(id=7,display_name='Member',guild=NS(id=5,name='Guild'));bot=NS();dest=NS(send=AsyncMock())
        with patch.object(v,'rank',return_value=0),patch('nexus_rank_card.avatar_bytes',new_callable=AsyncMock,return_value=None):
            for mode in ('embed','text'):
                await v.send_rank_card(bot,dest,m,250,1,1,settings={'message_mode':mode})
                kw=dest.send.call_args.kwargs;self.assertEqual(kw['file'].filename,'nexus-rank.png');self.assertEqual('embed' in kw,mode=='embed');self.assertEqual('content' in kw,mode=='text')
            forbidden=discord.Forbidden(NS(status=403,reason='Forbidden'),'missing permissions');dest.send=AsyncMock(side_effect=[forbidden,forbidden,None]);await v.send_rank_card(bot,dest,m,250,1,1)
            self.assertEqual(dest.send.await_count,3);self.assertIn('50.0%',dest.send.call_args.kwargs['content'])
    def test_mode_validation(self):
        with self.assertRaises(ValueError):v.settings(None,None,'levels',{'message_mode':'invalid'},0)

class OwnerTests(unittest.TestCase):
    def test_private_scopes_and_public_group(self):
        bot=commands.Bot(command_prefix='!',intents=discord.Intents.none())
        @bot.tree.command(name='mensajeservers')
        async def msg(i:discord.Interaction):pass
        g=app_commands.Group(name='comunidad',description='Comunidad')
        @g.command(name='nivelset')
        async def level(i:discord.Interaction,nivel:int):pass
        @g.command(name='jugar')
        async def play(i:discord.Interaction):pass
        bot.tree.add_command(g)
        p=app_commands.Group(name='ajustes',description='Ajustes');p2=app_commands.Group(name='premium',description='Premium')
        @p2.command(name='activar')
        async def activate(i:discord.Interaction):pass
        @p2.command(name='estado')
        async def status(i:discord.Interaction):pass
        p.add_command(p2);bot.tree.add_command(p)
        prepare(bot);prepare(bot)
        public=[c.qualified_name for c in bot.tree.walk_commands()]
        self.assertIn('comunidad jugar',public);self.assertIn('ajustes premium estado',public);self.assertNotIn('ajustes premium activar',public);self.assertNotIn('mensajeservers',public)
        self.assertEqual(bot.tree.get_command('nivelset').default_permissions.value,0)
        with patch.dict('os.environ',{'NEXUS_OWNER_GUILD_ID':'123'}):
            for gid in (123,456):prepare_guild(bot,discord.Object(id=gid))
            self.assertIsNotNone(bot.tree.get_command('mensajeservers',guild=discord.Object(id=123)))
            self.assertIsNone(bot.tree.get_command('mensajeservers',guild=discord.Object(id=456)))

class NoticeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):ann._NOTICE_LOCKS.clear();ann._NOTICE_RECENT.clear()
    def guild(self,channels=(),manage=True):
        class Entity:
            def __init__(self):self.guild_permissions=NS(manage_channels=manage)
        return NS(id=99,me=Entity(),default_role=Entity(),text_channels=list(channels),create_text_channel=AsyncMock(return_value=NS(id=9)))
    def channel(self,public=True):return NS(id=9,name='Avisos - Nexus',permissions_for=lambda _:NS(view_channel=public,send_messages=True,embed_links=True))
    async def test_reuse_and_no_duplicates(self):
        g=self.guild([self.channel()]);self.assertEqual((await ann.ensure_notice_channel(g)).id,9);g.create_text_channel.assert_not_called()
        g=self.guild();a,b=await asyncio.gather(ann.ensure_notice_channel(g),ann.ensure_notice_channel(g));self.assertEqual(a.id,b.id);g.create_text_channel.assert_awaited_once();self.assertEqual(g.create_text_channel.call_args.args,('avisos-nexus',));self.assertFalse(g.create_text_channel.call_args.kwargs['overwrites'][g.default_role].send_messages)
    async def test_private_existing_and_no_permission(self):
        for g in (self.guild([self.channel(False)]),self.guild(manage=False)):
            self.assertIsNone(await ann.ensure_notice_channel(g));g.create_text_channel.assert_not_called()

    async def test_broadcast_prefers_official_and_falls_back(self):
        official=NS(id=9,name='avisos-nexus',permissions_for=lambda _:NS(view_channel=True,send_messages=True,embed_links=True));general=NS(id=8,name='general',permissions_for=official.permissions_for)
        g=self.guild([official,general]);bot=NS(guilds=[g]);args=(bot,'title','body','',lambda _: {},lambda _: None,lambda _: None)
        with patch.object(ann,'candidates',return_value=[general,official]),patch.object(ann,'make_embed',return_value=None),patch.object(ann,'send',new_callable=AsyncMock,side_effect=[False,True]) as send,patch.object(ann.asyncio,'sleep',new_callable=AsyncMock):
            self.assertEqual(await ann.broadcast(*args),(1,0));self.assertEqual([x.args[0].id for x in send.call_args_list],[9,8])
        with patch.object(ann,'ensure_notice_channel',new_callable=AsyncMock,side_effect=RuntimeError('mock failure')),patch.object(ann,'candidates',return_value=[general]),patch.object(ann,'make_embed',return_value=None),patch.object(ann,'send',new_callable=AsyncMock,return_value=True) as send,patch.object(ann.asyncio,'sleep',new_callable=AsyncMock):
            self.assertEqual(await ann.broadcast(*args),(1,0));self.assertEqual(send.call_args.args[0].id,8)
