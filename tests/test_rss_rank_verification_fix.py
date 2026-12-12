import ast, asyncio, io, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch
import discord
from discord import app_commands
from discord.ext import commands
from nexus_social_sources import Sources, ProviderError, normalize
from nexus_social_rss import feed_url, parse_feed, PublicResolver
from nexus_verification_panel import VerificationService, Panel
from nexus_control_center import owner_destination,save_global,global_incident
from nexus_rank_card import render_card
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
RSS='https://rss.app/feeds/Example123.xml'

class RSSTests(unittest.IsolatedAsyncioTestCase):
    def test_urls(self):
        self.assertEqual(normalize('instagram','rss:'+RSS),'rss:'+RSS)
        for bad in ['http://rss.app/feeds/a.xml','https://rss.app.evil.test/feeds/a.xml','https://127.0.0.1/feed','https://rss.app:4433/feeds/a.xml','https://rss.app/feeds/a.xml?key=secret','https://rss.app/creator','https://rss.app@evil.test/feeds/a.xml']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):feed_url(bad)
        with self.assertRaises(ValueError):normalize('tiktok','public:creator')
    async def test_dns_private_denied(self):
        with patch.object(asyncio.get_running_loop(),'getaddrinfo',AsyncMock(return_value=[(2,1,6,'',('127.0.0.1',443))])):
            with self.assertRaises(OSError):await PublicResolver().resolve('rss.app',443)
    def test_rss_atom_and_dedupe(self):
        raw=b'''<rss version="2.0"><channel><title>Creator</title><item><title>New</title><link>https://www.instagram.com/reel/abcde123/?x=1</link></item><item><title>Duplicate</title><link>https://instagram.com/reel/abcde123/</link></item><item><link>https://example.org/evil</link></item></channel></rss>'''
        self.assertEqual([x['id'] for x in parse_feed(raw,'instagram')],['abcde123'])
        atom=b'''<feed xmlns="http://www.w3.org/2005/Atom"><title>Creator</title><entry><title>Video</title><link href="https://www.tiktok.com/@creator/video/1234567890123456789"/><updated>2026-12-01T10:00:00Z</updated></entry></feed>'''
        self.assertEqual(parse_feed(atom,'tiktok')[0]['id'],'1234567890123456789')
        for bad in [b'<html/>',b'<!DOCTYPE rss [<!ENTITY a "abc">]><rss/>',b'<rss><channel><item><link>https://other.site/x</link></item></channel></rss>']:
            with self.assertRaises(ProviderError):parse_feed(bad,'instagram')
    async def test_scraping_never_called(self):
        with patch('nexus_social_rss.fetch_rss',new_callable=AsyncMock,return_value=[]) as fetch,patch('nexus_social_public.fetch_public',new_callable=AsyncMock) as scrape:
            self.assertEqual(await Sources().fetch(None,'instagram','rss:'+RSS),[]);fetch.assert_awaited_once_with('instagram',RSS)
            with self.assertRaises(ProviderError):await Sources().fetch(None,'instagram','public:creator')
            scrape.assert_not_awaited()

class Verification(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        g=NS(id=1,owner_id=2,me=NS(guild_permissions=NS(manage_roles=True)))
        actor=NS(id=2);v=NS(id=3);p=NS(id=4)
        ch=NS(id=5,permissions_for=lambda _:NS(view_channel=True,send_messages=True,embed_links=True,attach_files=True),send=AsyncMock(return_value=NS(jump_url='https://discord.com/channels/1/5/9')))
        g.text_channels=[ch];g.get_channel=lambda _:ch;g.get_role=lambda x:v if x==3 else p
        cfg={'captcha':True,'captcha_channel':5,'captcha_verified_role':3,'captcha_pending_role':4,'captcha_method':'both'}
        return g,actor,ch,cfg
    async def test_publish_both_and_code(self):
        g,actor,ch,cfg=self.fixture();service=VerificationService(NS(),lambda _:cfg,lambda:None)
        with patch('nexus_verification_panel.verification_role',return_value=True),patch('nexus_verification_panel.activity_available',return_value=True):
            result=await service.publish(g,actor);self.assertTrue(result['activity']);view=ch.send.await_args.kwargs['view'];self.assertEqual(len(view.children),2);self.assertEqual(str(view.activity.emoji),'🛡️')
            cfg['captcha_method']='code';result=await service.publish(g,actor);self.assertFalse(result['activity']);self.assertEqual(len(ch.send.await_args.kwargs['view'].children),1)
    async def test_publish_error(self):
        g,actor,ch,cfg=self.fixture();service=VerificationService(NS(),lambda _:cfg,lambda:None)
        ch.send.side_effect=discord.HTTPException(NS(status=400,reason='Bad Request'),{'code':50035,'message':'Invalid Form Body'})
        with patch('nexus_verification_panel.verification_role',return_value=True),patch('nexus_verification_panel.activity_available',return_value=True):
            with self.assertRaisesRegex(ValueError,'50035'):await service.publish(g,actor)

class Rank(unittest.IsolatedAsyncioTestCase):
    async def test_direct_slash_defers_and_sends(self):
        tree=ast.parse((ROOT/'bot.py').read_text());nodes=[x for x in tree.body if isinstance(x,ast.AsyncFunctionDef) and x.name in ('slash_nivel','cmd_nivel','_send_level')]
        bot=commands.Bot(command_prefix='!',intents=discord.Intents.none());env={'bot':bot,'discord':discord,'app_commands':app_commands,'xp_db':{},'nivel_desde_xp':lambda _:1,'xp_para_nivel':lambda lv:lv*100}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'rank-test','exec'),env)
        cmd=bot.tree.get_command('nivel');self.assertIsInstance(cmd,app_commands.Command);self.assertEqual([p.name for p in cmd.parameters],['miembro']);self.assertIsNotNone(bot.get_command('nivel'))
        member=NS(id=7);interaction=NS(response=NS(is_done=lambda:False,defer=AsyncMock()),followup=NS(send=AsyncMock()),user=member,guild=NS(id=1),guild_id=1)
        env['_send_level']=AsyncMock();await cmd.callback(interaction,None);interaction.response.defer.assert_awaited_once_with(thinking=True);env['_send_level'].assert_awaited_once_with(interaction.followup,member,interaction.guild)
    def test_png_avatar_and_progress(self):
        buf=io.BytesIO();Image.new('RGB',(64,64),'#17864a').save(buf,'PNG');im=Image.open(io.BytesIO(render_card('Miembro','Comunidad',706,2,400,900,1,avatar=buf.getvalue(),badge='owner')));self.assertEqual(im.getpixel((144,176)),(23,134,74));self.assertEqual(im.size,(1000,360));self.assertNotEqual(im.getpixel((400,263)),im.getpixel((930,263)))

class Destinations(unittest.IsolatedAsyncioTestCase):
    async def test_shared_channel_and_owner_only(self):
        owner=NS(id=1);other=NS(id=3);g=NS(id=9,name='Guild',owner_id=1,me=NS(id=2),get_member=lambda _:owner,chunked=False,members=[owner,other]);ch=MagicMock(spec=discord.TextChannel);ch.id=15;ch.guild=g;ch.members=[owner,other];ch.permissions_for.return_value=NS(view_channel=True,send_messages=True,embed_links=True,attach_files=True);ch.send=AsyncMock();g.get_channel=lambda _:ch
        with tempfile.TemporaryDirectory() as d,patch('nexus_control_center.GLOBAL_FILE',str(Path(d)/'global.json')),patch('nexus_control_center.OWNER_IDS',[1]):
            self.assertTrue(owner_destination(g,ch,owner));self.assertFalse(owner_destination(g,ch,other));save_global(g,owner,ch)
            with self.assertRaises(PermissionError):save_global(g,other,ch)
            await global_incident(NS(get_guild=lambda _:g),g,'AntiRaid',None,4,'Bloqueo activo','Sin sanción');ch.send.assert_awaited_once()
            ch.permissions_for.return_value.send_messages=False
            await global_incident(NS(get_guild=lambda _:g),g,'AntiRaid',None,4,'Bloqueo activo','Sin sanción');ch.send.assert_awaited_once()
