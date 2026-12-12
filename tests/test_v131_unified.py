import time, unittest, os
from unittest.mock import patch, AsyncMock
from urllib.parse import urlsplit,parse_qs
from test_v13_oauth import FakeVault,ENV,GID,GID2,UID,tt_token
import nexus_social_oauth as oauth
from nexus_social_sources import Sources,ProviderError

class UnifiedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env=patch.dict(os.environ,ENV|{'INSTAGRAM_CONFIG_ID':'123456789','INSTAGRAM_GRAPH_VERSION':'v27.0'},clear=True);env.start();self.addCleanup(env.stop);self.v=FakeVault()
    def responses(self,assets=None,expires=None):
        token={'access_token':'bisu-private'}
        if expires is not None:token['expires_in']=expires
        return [token,{'client_business_id':'987654321'}, {'data':assets if assets is not None else [{'id':'12345','username':'nexus'}]}, {'data':[]}]
    def test_url(self):
        u=urlsplit(oauth.auth_url('instagram','state'));q=parse_qs(u.query)
        self.assertEqual(u.hostname,'www.facebook.com');self.assertEqual(q['config_id'],['123456789']);self.assertEqual(q['state'],['state']);self.assertEqual(q['response_type'],['code']);self.assertNotIn('scope',q);self.assertNotIn('client_secret',q)
    async def test_connect_fetch_disconnect(self):
        self.v.source.request=AsyncMock(side_effect=self.responses())
        rid=await self.v.connect(GID,UID,'instagram','code',1)
        calls=self.v.source.request.call_args_list
        self.assertEqual(calls[0].args[2],'https://graph.facebook.com/v27.0/oauth/access_token')
        self.assertEqual(calls[2].args[2],'https://graph.facebook.com/v27.0/me/assigned_instagram_accounts')
        self.assertEqual(calls[3].args[2],'https://graph.facebook.com/v27.0/12345/media')
        rec=(await self.v.db(None,'GET',GID,rid))[0][1];self.assertEqual(rec['business_id'],'987654321');self.assertIsNone(rec['expires']);self.assertEqual(rec['config_id'],'123456789')
        metadata=(await self.v.list(GID))[0];self.assertIsNone(metadata['expires']);self.assertTrue(metadata['renewable']);self.assertNotIn('bisu-private',str(metadata))
        cred=await self.v.credentials(None,GID,'instagram',rid);self.assertEqual(cred['mode'],'unified');self.assertEqual(self.v.source.request.await_count,4)
        s=Sources();s.request=AsyncMock(return_value={'data':[{'id':'vid','media_type':'VIDEO','permalink':'https://www.instagram.com/reel/abc/'}]})
        self.assertEqual((await s.fetch(None,'instagram',rid,cred))[0]['id'],'vid');self.assertEqual(s.request.call_args.args[2],'https://graph.facebook.com/v27.0/12345/media')
        self.assertFalse(await self.v.disconnect(GID,UID,UID+1,rid));self.assertEqual(await self.v.list(GID),[])
    async def test_multiple_or_missing_assets(self):
        for assets in ([],[{'id':'123','username':'a'},{'id':'456','username':'b'}]):
            self.v.source.request=AsyncMock(side_effect=self.responses(assets))
            with self.assertRaises(ProviderError):await self.v.connect(GID,UID,'instagram','code',5)
        self.assertFalse(self.v.rows)
    async def test_expiring_suat_and_revocation(self):
        self.v.source.request=AsyncMock(side_effect=self.responses(expires=10));rid=await self.v.connect(GID,UID,'instagram','code',1)
        with patch.object(oauth.time,'time',return_value=time.time()+20):
            with self.assertRaises(ProviderError):await self.v.credentials(None,GID,'instagram',rid)
        self.assertEqual(self.v.source.request.await_count,4)
        await self.v.invalidate(None,GID,rid,'wrong');self.assertTrue((await self.v.list(GID))[0]['renewable'])
        await self.v.invalidate(None,GID,rid,'bisu-private');self.assertFalse((await self.v.list(GID))[0]['renewable'])
        with self.assertRaises(ProviderError):await self.v.credentials(None,GID,'instagram',rid)
    async def test_legacy_not_sent_to_new_host(self):
        rid=oauth.record_id('instagram','12345');await self.v.put(None,GID,rid,dict(platform='instagram',subject='12345',owner=str(UID),label='@old',access_token='old',expires=int(time.time())+1000000))
        self.assertFalse((await self.v.list(GID))[0]['ready'])
        with self.assertRaises(ProviderError):await self.v.credentials(None,GID,'instagram',rid)
        self.v.source.request=AsyncMock(side_effect=self.responses());self.assertEqual(await self.v.connect(GID,UID,'instagram','code',1),rid)
        self.assertTrue((await self.v.list(GID))[0]['ready'])
        with patch.dict(os.environ,{'INSTAGRAM_CONFIG_ID':'456789'}):
            self.assertFalse((await self.v.list(GID))[0]['ready'])
    async def test_tiktok_remains_unchanged(self):
        u=urlsplit(oauth.auth_url('tiktok','state'));self.assertEqual(u.hostname,'www.tiktok.com');self.assertEqual(parse_qs(u.query)['scope'],['user.info.basic,video.list'])
        self.v.source.request=AsyncMock(side_effect=[tt_token(),{'error':{'code':'ok'},'data':{'user':{'open_id':'subject','display_name':'Creator'}}}]);rid=await self.v.connect(GID,UID,'tiktok','code',1)
        self.assertEqual((await self.v.credentials(None,GID,'tiktok',rid))['access_token'],'access')
