import asyncio, os, tempfile, unittest, importlib.util, sys, types
from unittest.mock import patch, AsyncMock
from pathlib import Path
from xml.etree import ElementTree as ET
from nexus_social_sources import Sources, available, accounts, normalize, event, ProviderError

# Load the service in isolation, so these tests also run without a Discord connection
# or discord.py installed. Existing tests can still use the actual Discord library.
def load_service():
    discord=types.ModuleType('discord');discord.TextChannel=type('TextChannel',(),{});discord.HTTPException=type('HTTPException',(Exception,),{});discord.app_commands=types.SimpleNamespace()
    ext=types.ModuleType('discord.ext');ext.tasks=types.SimpleNamespace()
    ui=types.ModuleType('nexus_ui');ui.banner=lambda *_:{};ui.send_access_denied=lambda *_:None
    privacy=types.ModuleType('nexus_privacy');privacy.staff_allowed=lambda member,guild:member.id==guild.owner_id
    premium=types.ModuleType('nexus_premium_features');premium.annual=lambda _:None
    storage=types.ModuleType('nexus_storage');storage.atomic_json=lambda path,val:Path(path).write_text(__import__('json').dumps(val))
    spec=importlib.util.spec_from_file_location('social_isolated',Path(__file__).resolve().parents[1]/'nexus_social.py');mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'discord':discord,'discord.ext':ext,'nexus_ui':ui,'nexus_privacy':privacy,'nexus_storage':storage,'nexus_premium_features':premium}):spec.loader.exec_module(mod)
    return mod,premium
S,P=load_service()
class SourcesTests(unittest.IsolatedAsyncioTestCase):
    def test_account_validation(self):
        cid='UC'+'A'*22
        self.assertEqual(normalize('youtube','https://www.youtube.com/channel/'+cid),cid)
        self.assertEqual(normalize('kick','https://kick.com/Test'),'test')
        with self.assertRaises(ValueError):normalize('youtube','https://evil.com/channel/'+cid)
        with self.assertRaises(ValueError):normalize('tiktok','https://www.tiktok.com/@test/video/123')
        with self.assertRaises(ProviderError):event('kick','x','x','','https://kick.com.evil.test/a','a')
    def test_credential_status(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertTrue(available('youtube'));self.assertFalse(available('twitch'));self.assertFalse(available('instagram'));self.assertFalse(available('tiktok'))
        with patch.dict(os.environ,{'NEXUS_INSTAGRAM_ACCOUNTS':'{"Creator":{"id":"123","access_token":"fake"}}'},clear=True):
            self.assertTrue(available('instagram'));self.assertEqual(list(accounts('instagram')),['creator'])
    async def test_youtube(self):
        root=ET.fromstring('''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"><entry><yt:videoId>abcdefghijk</yt:videoId><title>Hello</title><author><name>Creator</name></author><media:group><media:description>Desc</media:description></media:group></entry></feed>''')
        s=Sources();s.request=AsyncMock(return_value=root);r=await s.fetch(None,'youtube','UC'+'A'*22)
        self.assertEqual(r[0]['id'],'abcdefghijk');self.assertEqual(r[0]['description'],'Desc')
    async def test_twitch_live(self):
        with patch.dict(os.environ,{'TWITCH_CLIENT_ID':'id','TWITCH_CLIENT_SECRET':'secret'},clear=True):
            s=Sources();s.token=AsyncMock(return_value='x');s.request=AsyncMock(return_value={'data':[{'id':'123','type':'live','title':'Live','thumbnail_url':'https://cdn.test/{width}x{height}.jpg'}]})
            self.assertEqual((await s.fetch(None,'twitch','creator'))[0]['thumbnail'],'https://cdn.test/640x360.jpg')
            s.request.return_value={'data':[]};self.assertEqual(await s.fetch(None,'twitch','creator'),[])
    async def test_kick_live(self):
        with patch.dict(os.environ,{'KICK_CLIENT_ID':'id','KICK_CLIENT_SECRET':'secret'},clear=True):
            s=Sources();s.token=AsyncMock(return_value='x');s.request=AsyncMock(return_value={'data':[{'broadcaster_user_id':123,'stream_title':'Playing','stream':{'is_live':True,'start_time':'2026-11-26T12:00:00Z'}}]})
            self.assertEqual((await s.fetch(None,'kick','creator'))[0]['id'],'123:2026-11-26T12:00:00Z')
            s.request.return_value={'data':[{'stream':{'is_live':False}}]};self.assertEqual(await s.fetch(None,'kick','creator'),[])
    async def test_instagram(self):
        with patch.dict(os.environ,{'NEXUS_INSTAGRAM_ACCOUNTS':'{"creator":{"id":"123","access_token":"fake"}}'},clear=True):
            s=Sources();s.request=AsyncMock(return_value={'data':[{'id':'a','media_type':'VIDEO','permalink':'https://www.instagram.com/reel/abc/','caption':'test'},{'id':'b','media_type':'IMAGE'}]})
            self.assertEqual([x['id'] for x in await s.fetch(None,'instagram','creator')],['a'])
            with self.assertRaises(ProviderError):await s.fetch(None,'instagram','other')
    async def test_tiktok(self):
        with patch.dict(os.environ,{'NEXUS_TIKTOK_ACCOUNTS':'{"creator":{"access_token":"fake"}}'},clear=True):
            s=Sources();s.request=AsyncMock(return_value={'error':{'code':'ok'},'data':{'videos':[{'id':'123','share_url':'https://www.tiktok.com/@creator/video/123','title':'Test'}]}})
            self.assertEqual((await s.fetch(None,'tiktok','creator'))[0]['id'],'123')
            s.request.return_value={'error':{'code':'access_token_invalid'}}
            with self.assertRaises(ProviderError):await s.fetch(None,'tiktok','creator')
class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.data={};self.rank=0;self.guild=types.SimpleNamespace(id=123,owner_id=1,me=object());self.member=types.SimpleNamespace(id=1);self.channel=S.discord.TextChannel();self.channel.id=123456789012345678;self.channel.guild=self.guild;self.channel.name='news';self.channel.permissions_for=lambda _:types.SimpleNamespace(view_channel=True,send_messages=True,embed_links=True,attach_files=True);self.guild.text_channels=[self.channel];self.guild.get_channel=lambda id:self.channel if id==self.channel.id else None
        self.bot=types.SimpleNamespace(premium=types.SimpleNamespace(snapshot=lambda _:dict(rank=self.rank,active=self.rank>0,servers=['123'])))
        self.service=S.Social(self.bot,lambda gid:self.data.setdefault(gid,{}),lambda:self.data,Path(self.tmp.name)/'guild_configs.json',lambda _:None)
        self.payload=dict(action='save',platform='youtube',account='UC'+'A'*22,channel=str(self.channel.id),language='es',style={})
    def manage(self,p):
        with patch.dict(sys.modules,{'nexus_premium_features':P}):return self.service.manage(self.guild,self.member,p)
    def test_free_and_guild_scope(self):
        r=self.manage(self.payload);self.assertEqual(len(r['items']),1);self.assertFalse(r['custom']);self.assertEqual(self.service.rows(987),[])
        with self.assertRaises(ValueError):self.manage(dict(self.payload,account='UC'+'B'*22))
        with self.assertRaises(PermissionError):self.manage(dict(self.payload,style={'title':'Custom'}))
    def test_premium_edit_and_delete(self):
        self.rank=2;r=self.manage(dict(self.payload,style={'title':'{creator}'}));rid=r['items'][0]['id'];row=self.service.rows(123)[0];S.remember(row,['old']);self.manage(dict(self.payload,id=rid,style={'title':'Edited'}));self.assertEqual(self.service.rows(123)[0]['seen'],['old']);self.manage({'action':'delete','id':rid});self.assertEqual(self.service.rows(123),[])
    def test_invalid_channel_and_permission(self):
        with self.assertRaises(ValueError):self.manage(dict(self.payload,channel='123456789012345679'))
        self.member.id=2
        with self.assertRaises(PermissionError):self.manage(self.payload)
    def test_dedup(self):
        r={};events=[{'id':'new'},{'id':'old'}];self.assertEqual(S.new_events(r,events),[]);S.remember(r,['old']);self.assertEqual(S.new_events(r,events),[{'id':'new'}]);S.remember(r,['new']);self.assertEqual(S.new_events(r,events),[])
    def test_literal_template(self):
        e={'creator':'Creator','title':'Video','description':'Text','url':'https://kick.com/test'};self.assertEqual(S.render_text('{creator} {title} {creator.__class__}',e,'kick',100),'Creator Video {creator.__class__}')
class PollTests(unittest.IsolatedAsyncioTestCase):
    async def test_poll_baseline_then_new_once(self):
        with tempfile.TemporaryDirectory() as folder:
            row=dict(id='r',platform='youtube',account='UC'+'A'*22,channel='123456789012345678',style={},initialized=False,seen=[])
            data={123:{S.KEY:[row]}};guild=types.SimpleNamespace(id=123,owner_id=1);bot=types.SimpleNamespace(guilds=[guild]);service=S.Social(bot,lambda gid:data[gid],lambda:data,Path(folder)/'guild_configs.json',lambda _:None)
            service.sources.fetch=AsyncMock(return_value=[{'id':'old'}]);service.publish=AsyncMock()
            with patch.object(S,'rank_for',return_value=0):
                await service.poll();service.publish.assert_not_awaited();self.assertEqual(row['seen'],['old'])
                service.sources.fetch.return_value=[{'id':'new'},{'id':'old'}];await service.poll();service.publish.assert_not_awaited();service.normal_due.clear();await service.poll();service.normal_due.clear();await service.poll();service.publish.assert_awaited_once();self.assertEqual(row['seen'],['new','old'])
    async def test_poll_failure_does_not_advance(self):
        with tempfile.TemporaryDirectory() as folder:
            row=dict(id='r',platform='twitch',account='creator',channel='123456789012345678',style={},initialized=True,seen=['old'])
            data={123:{S.KEY:[row]}};guild=types.SimpleNamespace(id=123,owner_id=1);bot=types.SimpleNamespace(guilds=[guild]);service=S.Social(bot,lambda gid:data[gid],lambda:data,Path(folder)/'guild_configs.json',lambda _:None)
            service.sources.fetch=AsyncMock(side_effect=ProviderError('HTTP 429'));service.publish=AsyncMock()
            with patch.object(S,'rank_for',return_value=0):await service.poll()
            self.assertEqual(row['seen'],['old']);service.publish.assert_not_awaited();self.assertEqual(service.errors[(123,'r')],'HTTP 429')
if __name__=='__main__':unittest.main()
