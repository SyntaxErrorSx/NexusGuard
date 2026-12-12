import unittest, tempfile, asyncio
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock
from nexus_storage import atomic_json,read_json,Store,TABLE_FILES
from nexus_v142_guard import global_action,global_rows,remember_global_user
import nexus_memes as m
from dashboard_fields import validate_patch

A='123456789012345678'; B='123456789012345679'; C='123456789012345680'
class FakeRest:
    url='https://example.supabase.co/rest/v1/'
    def __init__(self):self.rows={t:{} for t in TABLE_FILES}
    def request(self,t,params,rows=None):
        if rows is None:return [{'name':k,'data':v} for k,v in self.rows[t].items()]
        for row in rows:self.rows[t][row['name']]=row['data']

class GlobalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'ng_global_bans.json';self.p=patch('nexus_v142_guard.GLOBAL_FILE',str(self.path));self.p.start();self.addCleanup(self.p.stop);self.addCleanup(self.tmp.cleanup)
        self.old={'id':A,'reason':'Motivo anterior','actor':'1','at':42};atomic_json(self.path,{A:self.old})
    def action(self,action,**kw):return global_action(1,{'action':action,**kw},[1],2)
    def test_preserve_and_bulk(self):
        r=self.action('ban_many',ids=[A,B,B,C],reason='Motivo nuevo',mode='text',public=False)
        self.assertEqual(r['changed'],[B,C]);self.assertEqual(r['skipped'],[A]);self.assertEqual(global_rows()[A],self.old)
        self.assertEqual(len(self.action('list')['rows']),3)
    def test_edit_and_remove(self):
        self.action('ban_many',ids=[B,C],reason='Nuevo motivo')
        remember_global_user(NS(id=int(A),name='example',global_name='Nombre'))
        self.action('edit',id=A,reason='Revisado');self.assertEqual(global_rows()[A]['username'],'example');self.assertEqual(global_rows()[A]['at'],42)
        self.action('remove_many',ids=[B,C]);self.assertEqual(list(global_rows()),[A])
    def test_invalid_batch_atomic(self):
        with self.assertRaises(ValueError):self.action('ban_many',ids=[B,'invalid'],reason='Motivo válido')
        self.assertEqual(global_rows(),{A:self.old})
    def test_protected_owner(self):
        with self.assertRaises(ValueError):global_action(1,{'action':'ban_many','ids':[B,C],'reason':'Prueba'},[1,int(C)])
        self.assertEqual(global_rows(),{A:self.old})
    def test_owner_permissions(self):
        for action in ['list','ban_many','edit','remove_many']:
            with self.assertRaises(PermissionError):global_action(9,{'action':action},[1])
    def test_cloud_restore_after_removal(self):
        api=FakeRest();store=Store(self.tmp.name,api);store.restore()
        self.action('ban_many',ids=[B,C],reason='Motivo nuevo');store.flush(store.files());self.action('remove',id=B);store.flush(store.files())
        with tempfile.TemporaryDirectory() as d:
            Store(d,api).restore();self.assertEqual(set(read_json(Path(d)/'ng_global_bans.json',{})),{A,C})
    def test_unknown_format_not_overwritten(self):
        atomic_json(self.path,{'old':{'reason':'legacy'}})
        with self.assertRaises(ValueError):self.action('ban',id=B,reason='Nuevo')
        self.assertEqual(read_json(self.path,{}) ,{'old':{'reason':'legacy'}})

class MemeTests(unittest.IsolatedAsyncioTestCase):
    def test_triggers(self):
        self.assertEqual(m.trigger(' MEME '),'meme');self.assertEqual(m.trigger('¿Páginas para memes?'),'sites');self.assertIsNone(m.trigger('es un meme muy gracioso'))
    def test_filter(self):
        good={'nsfw':False,'spoiler':False,'subreddit':'memes','url':'https://i.redd.it/a.png','postLink':'https://redd.it/abc','title':'funny','ups':123}
        self.assertTrue(m.clean_meme(good,'memes'))
        for changes in ({'nsfw':True},{'spoiler':True},{'url':'https://evil.example/a.png'},{'url':'https://i.redd.it/a.exe'},{'postLink':'https://bad.example/'},{'ups':0},{'subreddit':'other'}):self.assertIsNone(m.clean_meme({**good,**changes},'memes'))
    def test_settings(self):
        self.assertEqual(validate_patch({'memes_enabled':True,'memes_channel':A,'memes_category':'mix','memes_recommendations':True})['memes_channel'],int(A))
        with self.assertRaises(ValueError):validate_patch({'memes_category':'unknown'})
    async def test_fallback(self):
        with patch.object(m,'_blocked_until',float('inf')),patch.object(m,'_cache',{}):
            r=await m.get_meme('mix',42);self.assertTrue(r['url'].startswith('https://api.memegen.link/images/'))
    async def test_provider_and_cache(self):
        import json
        row={'nsfw':False,'spoiler':False,'subreddit':'wholesomememes','url':'https://i.redd.it/a.png','postLink':'https://redd.it/abc','title':'A','ups':100}
        async def chunks(_):
            raw=json.dumps({'memes':[row,{**row,'url':'https://i.redd.it/b.png'}]}).encode()
            yield raw[:30];yield raw[30:]
        class CM:
            def __init__(self,value):self.value=value
            async def __aenter__(self):return self.value
            async def __aexit__(self,*args):pass
        response=NS(status=200,content=NS(iter_chunked=chunks))
        calls=[]
        def get(url,**kwargs):calls.append(url);return CM(response)
        with patch.object(m,'_cache',{}),patch.object(m,'_recent',m.OrderedDict()),patch.object(m,'_blocked_until',0),patch.object(m,'_last_fetch',-100),patch.object(m,'_lock',asyncio.Lock()),patch.object(m.aiohttp,'ClientSession',return_value=CM(NS(get=get))):
            a=await m.get_meme('wholesome',12);b=await m.get_meme('wholesome',12)
            self.assertNotEqual(a['url'],b['url']);self.assertEqual(len(calls),1)
    async def test_channel_gate(self):
        msg=NS(guild=NS(id=4,me=object()),channel=NS(id=5,permissions_for=lambda _:NS(view_channel=True,send_messages=True,embed_links=True)),author=NS(bot=False),content='meme')
        with patch.object(m,'send_meme',new=AsyncMock(return_value=True)) as send:
            self.assertFalse(await m.on_message(msg,{'memes_enabled':True,'memes_channel':6}));send.assert_not_called()
            self.assertTrue(await m.on_message(msg,{'memes_enabled':True,'memes_channel':5}));send.assert_awaited_once()
    async def test_recommend_disabled(self):
        msg=NS(guild=NS(id=4,me=object()),channel=NS(id=5,permissions_for=lambda _:NS(view_channel=True,send_messages=True,embed_links=True)),author=NS(bot=False),content='paginas para memes')
        with patch.object(m,'recommend',new=AsyncMock()) as rec:
            self.assertFalse(await m.on_message(msg,{'memes_enabled':True,'memes_channel':5,'memes_recommendations':False}));rec.assert_not_called()

if __name__=='__main__':unittest.main()
