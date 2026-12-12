import tempfile,unittest,io,base64,time
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch,AsyncMock
import discord
from PIL import Image
import nexus_event_studio as e
import nexus_commerce as c
from nexus_premium import Premium

class Emoji:
    def __init__(self,id,animated=False):self.id=id;self.name='emoji_'+str(id);self.animated=animated;self.available=True;self.url='https://cdn.discordapp.com/emojis/'+str(id)+('.gif' if animated else '.png')
    def is_usable(self):return True
    def __str__(self):return '<'+('a' if self.animated else '')+':'+self.name+':'+str(self.id)+'>'

class EventStudioTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        for mod,name in [(e,'FILE'),(c,'FILE')]:
            p=patch.object(mod,name,str(Path(self.t.name)/(mod.__name__+'.json')));p.start();self.addCleanup(p.stop)
        p=patch('config.OWNER_IDS',[1]);p.start();self.addCleanup(p.stop)
        self.g=O(id=100000000000000001,owner_id=100000000000000002,name='Test',emojis=[Emoji(100000000000000003,True)],me=O(guild_permissions=O(create_expressions=True)),create_custom_emoji=AsyncMock(return_value=Emoji(100000000000000006,True)))
        self.other=O(id=100000000000000004,owner_id=100000000000000005,name='Otro',emojis=[Emoji(100000000000000007)])
        self.b=O(guilds=[self.g,self.other],get_guild=lambda gid:next((g for g in (self.g,self.other) if g.id==gid),None),brand_emojis=[],premium=Premium(Path(self.t.name)/'accounts.json'))
        self.owner=O(id=1,guild_permissions=O(administrator=False));self.admin=O(id=2,guild_permissions=O(administrator=True));self.manager=O(id=3,guild_permissions=O(administrator=False,manage_guild=True));self.path='audit_delete'
    def grant(self,key,expires=1000):
        d=c.load();d['grants']={'x':{'id':'x','user':str(self.g.owner_id),'product':dict(c.defaults()[key],key=key),'guilds':[str(self.g.id)],'start':0,'expires':time.time()+expires}};c.save(d)
    def style(self):return {'title':'Comunidad','note':'Información adicional','color':'#123456','placements':[{'slot':'title_start','field':-1,'emoji':str(self.g.emojis[0].id)},{'slot':'field_value_end','field':0,'emoji':str(self.g.emojis[0].id)}]}
    async def enable(self):return await e.action(self.b,self.g,self.owner,{'action':'toggle','enabled':True})
    async def test_owner_always_and_default_off(self):
        d=await e.action(self.b,self.g,self.owner,None);self.assertTrue(d['owner']);self.assertFalse(d['enabled']);self.grant('server_iii')
        with self.assertRaises(PermissionError):await e.action(self.b,self.g,self.admin,None)
        await self.enable();self.assertTrue((await e.action(self.b,self.g,self.admin,None))['enabled'])
    async def test_exact_plans_and_expiration(self):
        await self.enable()
        for key,yes in [('server_i',False),('server_ii',False),('server_iii',True),('ascendant',True),('eternity',True),('sovereign',False),('server_once',False)]:
            self.grant(key);self.assertEqual(e.allowed(self.b,self.g,self.admin),yes,key)
        self.grant('server_iii',expires=-1);self.assertFalse(e.allowed(self.b,self.g,self.admin))
    async def test_roles_and_scope(self):
        await self.enable();self.grant('server_iii')
        for payload in ({'action':'toggle','enabled':False},{'action':'get','scope':'global'},{'action':'save','path':'notice_payments','style':{}}):
            with self.assertRaises(PermissionError):await e.action(self.b,self.g,self.admin,payload)
        with self.assertRaises(PermissionError):await e.action(self.b,self.g,self.manager,None)
        self.assertFalse(e.allowed(self.b,self.other,self.admin))
    async def test_global_selection_and_local_isolation(self):
        await self.enable();self.grant('server_iii')
        s=self.style();await e.action(self.b,self.g,self.owner,{'action':'save','path':self.path,'style':s,'source':str(self.g.id)})
        local=dict(s,title='Solo aquí');await e.action(self.b,self.g,self.admin,{'action':'save','path':self.path,'style':local})
        for guild,prefix in [(self.g,'Solo aquí'),(self.other,'Comunidad')]:
            emb=discord.Embed(title='Real',description='Dato');emb.add_field(name='Autor',value='123');emb.set_image(url='https://example.com/banner.png');emb.set_footer(text='Original');e.decorate(emb,self.b,guild,self.path)
            self.assertIn(prefix,emb.title);self.assertIn('Real',emb.title);self.assertIn('Dato',emb.description);self.assertIn('123',emb.fields[0].value);self.assertIn('<a:',emb.title);self.assertEqual(emb.image.url,'https://example.com/banner.png');self.assertEqual(emb.footer.text,'Original');self.assertEqual(emb.colour.value,0x123456)
        await e.action(self.b,self.g,self.owner,{'action':'toggle','enabled':False});emb=discord.Embed(title='Real');e.decorate(emb,self.b,self.g,self.path);self.assertIn('Comunidad',emb.title);self.assertNotIn('Solo aquí',emb.title)
    async def test_validation_and_reset(self):
        await self.enable();self.grant('server_iii')
        with self.assertRaises(ValueError):await e.action(self.b,self.g,self.admin,{'action':'save','path':'ban','style':{}})
        with self.assertRaises(ValueError):await e.action(self.b,self.g,self.admin,{'action':'save','path':self.path,'style':{'placements':[{'slot':'title_start','field':-1,'emoji':str(self.other.emojis[0].id)}]}})
        with self.assertRaises(ValueError):e.validate({'title':'@everyone'},[])
        await e.action(self.b,self.g,self.admin,{'action':'save','path':self.path,'style':self.style()});await e.action(self.b,self.g,self.admin,{'action':'save','path':self.path,'style':{}});self.assertNotIn(self.path,e.read()['guilds'][str(self.g.id)])
    async def test_limits_and_missing_emoji(self):
        await e.action(self.b,self.g,self.owner,{'action':'save','path':self.path,'style':self.style()});emb=discord.Embed(title='A'*256,description='B'*4096);emb.add_field(name='N',value='V'*1024);e.decorate(emb,self.b,self.g,self.path);self.assertEqual(len(emb.title),256);self.assertEqual(len(emb.description),4096);self.assertEqual(len(emb.fields[0].value),1024)
        self.g.emojis=[];emb=discord.Embed(title='Real');e.decorate(emb,self.b,self.g,self.path);self.assertNotIn('<a:',emb.title)
    async def test_gif_upload_and_permission(self):
        await self.enable();self.grant('server_iii');b=io.BytesIO();Image.new('RGB',(32,32),'red').save(b,'GIF',save_all=True,append_images=[Image.new('RGB',(32,32),'green')],duration=100);raw=base64.b64encode(b.getvalue()).decode();self.assertTrue(e.image_bytes(raw).startswith(b'GIF'))
        result=await e.action(self.b,self.g,self.admin,{'action':'upload','name':'anim_test','data':raw});self.assertTrue(result['uploaded']['animated']);self.g.create_custom_emoji.assert_awaited_once();self.assertIn(result['uploaded']['id'],[x['id'] for x in e.emoji_assets(self.b,self.g)])
        with self.assertRaises(ValueError):e.image_bytes('not-base64')
    def test_command_path_ignored(self):
        emb=discord.Embed(title='Original');e.decorate(emb,self.b,self.g,'ban');self.assertEqual(emb.title,'Original')
