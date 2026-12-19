import asyncio, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import discord
from nexus_privacy import staff_allowed, private_info, public_command, global_data
from nexus_ui import NexusEmbed, NexusTree, set_command_style, set_style_context, emoji, auto_banner
from nexus_embed_studio import validate_style, apply_style, assets_for
from dashboard_bridge import make_handler

GID=123456789012345678
UID=223456789012345678

class FakeEmoji:
    def __init__(self,id,name='gold',animated=True):
        self.id=id;self.name=name;self.animated=animated;self.available=True
        self.url=f'https://cdn.discordapp.com/emojis/{id}.gif' if animated else f'https://cdn.discordapp.com/emojis/{id}.png'
    def is_usable(self):return True
    def __str__(self):return f'<{"a" if self.animated else ""}:{self.name}:{self.id}>'

def member(uid=UID,admin=False,manage=False):
    return O(id=uid,guild_permissions=O(administrator=admin,manage_guild=manage))

def fixture(admin=True):
    user=member(admin=admin,manage=True)
    perms=O(view_channel=True,send_messages=True,embed_links=True,attach_files=True)
    channel=O(id=323456789012345678,name='general',permissions_for=lambda _:perms,send=AsyncMock(return_value=O(jump_url='https://discord.com/channels/123/456/789')))
    e=FakeEmoji(423456789012345678)
    st=O(id=523456789012345678,name='shield',available=True,format=O(name='png'),url='https://media.discordapp.net/stickers/523456789012345678.png')
    guild=O(id=GID,owner_id=99,emojis=[e],stickers=[st],fetch_member=AsyncMock(return_value=user),me=O(),text_channels=[channel],name='Test',member_count=7,icon=None)
    return guild,user,channel

class PrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_tree_deny_regular_and_manage_only(self):
        guild,user,_=fixture(False)
        bot=O(nexus_initialized=True,brand_emojis=[])
        for path in ('estado','informacion roles','ia estado','diagnostico'):
            i=O(client=bot,guild=guild,user=user,command=O(name=path.split()[-1],qualified_name=path),response=O(send_message=AsyncMock()))
            self.assertFalse(await NexusTree.check_and_acknowledge(None,i));self.assertTrue(i.response.send_message.call_args.kwargs['ephemeral'])
    async def test_tree_admin_accepts_guild_info(self):
        guild,user,_=fixture()
        i=O(client=O(nexus_initialized=True,brand_emojis=[]),guild=guild,user=user,command=O(name='roles',qualified_name='informacion roles'),response=O(send_message=AsyncMock()))
        self.assertTrue(await NexusTree.check_and_acknowledge(None,i));i.response.send_message.assert_not_called()
    async def test_global_data_denied_to_guild_admin(self):
        guild,user,_=fixture();i=O(client=O(nexus_initialized=True,brand_emojis=[]),guild=guild,user=user,command=O(name='userinfo',qualified_name='userinfo'),response=O(send_message=AsyncMock()))
        with patch('config.OWNER_IDS',[]):self.assertFalse(await NexusTree.check_and_acknowledge(None,i))
    async def test_status_callback_private_expiry(self):
        import bot
        guild,user,_=fixture();ctx=O(author=user,guild=guild,interaction=O(),send=AsyncMock())
        with patch.object(bot,'get_guild_cfg',return_value={'anti_scam':True}):await bot.cmd_estado.callback(ctx)
        kw=ctx.send.call_args.kwargs; self.assertTrue(kw['ephemeral']);self.assertEqual(kw['delete_after'],10);self.assertIn('Centro de seguridad',kw['embed'].title);self.assertNotIn('Warns globales',str(kw['embed'].to_dict()))
    def test_catalog_policy(self):
        for path in ('estado','informacion roles','informacion listban','ia estado','exportarsanciones','diagnostico','informacion trust'):
            self.assertTrue(private_info(path));self.assertFalse(public_command(path))
        self.assertTrue(public_command('vercomandosusers'));self.assertTrue(public_command('integraciones roblox'));self.assertFalse(global_data('warns'));self.assertTrue(global_data('userinfo'))
    def test_style_preserves_fields_and_image(self):
        g,_,_=fixture();bot=O(brand_emojis=[]);em,st=assets_for(bot,g)
        style=validate_style({'title':'Mi comunidad','note':'Texto','color':'#aa8833','sticker':st[0]['id'],'banner':'help'},em,st)
        set_style_context(bot,g)
        e=NexusEmbed(title='Estado real',description='Datos reales');e.add_field(name='A',value='B');e.set_image(url='https://example.com/original.png')
        apply_style(e,bot,g,'estado',style);apply_style(e,bot,g,'estado',style)
        self.assertTrue(e.title.startswith('Mi comunidad · '));self.assertIn('Estado real',e.title);self.assertEqual(e.title.count(str(g.emojis[0])),1);self.assertIn('Datos reales',e.description);self.assertEqual(e.fields[0].value,'B');self.assertEqual(e.image.url,'https://example.com/original.png');self.assertEqual(e.thumbnail.url,st[0]['url']);self.assertEqual(e.color.value,0xaa8833)
        with self.assertRaises(ValueError):validate_style({'emoji':'otro-servidor'},em,st)
        with self.assertRaises(ValueError):validate_style({'banner':'../../.env'},em,st)
    def test_custom_banner_real_file(self):
        g,_,c=fixture();bot=O(brand_emojis=[],embed_config=lambda gid:{'embed_styles':{'estado':{'banner':'help'}}})
        set_command_style(bot,g,'estado');e=NexusEmbed(title='Estado');opts=auto_banner(e,g,kind='maintenance',channel=c)
        try:self.assertEqual(opts['file'].filename,'help.gif');self.assertEqual(e.image.url,'attachment://help.gif')
        finally:opts['file'].close()
    async def test_studio_save_publish_and_isolation(self):
        import bot as source
        g,user,c=fixture();cfg={GID:{},999:{'keep':True}}
        b=O(is_ready=lambda:True,nexus_initialized=True,tree=source.bot.tree,get_guild=lambda gid:g if gid==GID else None,brand_emojis=[],storage=O(enabled=True))
        with tempfile.TemporaryDirectory() as d:
            filename=Path(d)/'guild_configs.json'
            h=make_handler(b,lambda gid:cfg[gid],lambda:cfg,filename,lambda gid:None,AsyncMock())
            data=await h('embed_studio',gid=GID,uid=UID);self.assertIn('estado',data['paths'])
            saved=await h('embed_save',gid=GID,uid=UID,path='estado',style={'title':'Control','color':'#d4af60'});self.assertTrue(saved['cloud_pending']);self.assertTrue(filename.exists());self.assertEqual(cfg[999],{'keep':True})
            await h('embed_publish',gid=GID,uid=UID,payload={'channel':str(c.id),'title':'Hola','body':'**Texto**','style':{'sticker':str(g.stickers[0].id)}})
            self.assertEqual(c.send.call_args.kwargs['stickers'],g.stickers);self.assertEqual(c.send.call_args.kwargs['embed'].description,'**Texto**');self.assertTrue(c.send.call_args.kwargs['embed'].title.startswith('<a:'))
            await h('embed_save',gid=GID,uid=UID,path='estado',style={});self.assertNotIn('estado',cfg[GID]['embed_styles'])
            g.fetch_member.return_value=member(admin=False,manage=True)
            with self.assertRaises(PermissionError):await h('embed_studio',gid=GID,uid=UID)
            with self.assertRaises(LookupError):await h('embed_studio',gid=999,uid=UID)
    def test_web_banner_and_editor_template(self):
        import dashboard
        r=dashboard.app.test_client().get('/studio/banner/help');self.assertEqual(r.status_code,200);self.assertEqual(r.mimetype,'image/gif');r.close()
        self.assertEqual(dashboard.app.test_client().get('/api/embed-studio/'+str(GID)).status_code,401)
        with dashboard.app.test_request_context('/'):
            from flask import render_template
            html=render_template('server.html',guild={'id':str(GID),'name':'Test','icon':'','members':7,'channels':[],'config':{},'embed_studio':True},sections=[])
            self.assertIn('studio-form',html);self.assertIn('studio-sticker',html)
    def test_application_emoji_is_usable_without_guild(self):
        from nexus_embed_studio import usable_emoji
        e=O(available=True,is_application_owned=lambda:True,is_usable=lambda:False)
        self.assertTrue(usable_emoji(e))

    def test_animated_server_emoji_is_used_as_default_even_with_custom_name(self):
        g,_,_=fixture();bot=O(brand_emojis=[])
        set_style_context(bot,g)
        self.assertTrue(emoji('shield').startswith('<a:'))
        e=NexusEmbed(title='Centro de seguridad')
        self.assertTrue(e.title.startswith('<a:'))

    def test_manual_emoji_replaces_automatic_prefix(self):
        g,_,_=fixture();bot=O(brand_emojis=[]);set_style_context(bot,g)
        emojis,stickers=assets_for(bot,g)
        style=validate_style({'emoji':emojis[0]['id']},emojis,stickers)
        e=NexusEmbed(title='Centro de seguridad')
        apply_style(e,bot,g,'estado',style)
        self.assertEqual(e.title.count(str(g.emojis[0])),1)
