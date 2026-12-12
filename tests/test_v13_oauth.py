import os, time, unittest, tempfile
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch, AsyncMock, Mock
from types import SimpleNamespace as O
from cryptography.fernet import Fernet
import dashboard
import nexus_social_oauth as oauth
from nexus_social_sources import Sources,ProviderError
import nexus_social as social
GID=123456789012345678; GID2=223456789012345678; UID=323456789012345678
ENV={'SUPABASE_URL':'https://example.supabase.co','SUPABASE_SECRET_KEY':'sb_secret_mock','NEXUS_SOCIAL_ENCRYPTION_KEY':Fernet.generate_key().decode(),'INSTAGRAM_APP_ID':'ig_id','INSTAGRAM_APP_SECRET':'ig_secret','TIKTOK_CLIENT_KEY':'tt_key','TIKTOK_CLIENT_SECRET':'tt_secret'}

def tt_token(access='access',refresh='refresh',scope='user.info.basic,video.list'):
    return dict(access_token=access,refresh_token=refresh,expires_in=86400,refresh_expires_in=15552000,scope=scope,open_id='subject')

class FakeVault(oauth.Vault):
    def __init__(self):super().__init__();self.rows={}
    async def db(self,s,method,gid,rid=None,body=None):
        _,_,ns,cipher=oauth.vault_config()
        if method=='POST':
            if any(k[1]==body['connection_id'] and k[0]!=str(gid) for k in self.rows):raise ProviderError('Cuenta conectada a otro servidor')
            self.rows[(str(gid),body['connection_id'])]=body['ciphertext'];return
        if method=='DELETE':self.rows.pop((str(gid),rid),None);return
        return [(k[1],oauth.unseal(cipher,ns,gid,k[1],v)) for k,v in self.rows.items() if k[0]==str(gid) and (not rid or k[1]==rid)]

class VaultTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        p=patch.dict(os.environ,ENV,clear=True);p.start();self.addCleanup(p.stop);self.v=FakeVault()
    def test_urls(self):
        for p in oauth.PROVIDERS:
            url=oauth.auth_url(p,'state');q=parse_qs(urlsplit(url).query)
            self.assertEqual(q['state'],['state']);self.assertEqual(q['redirect_uri'],[oauth.ORIGIN+'/oauth/social/'+p+'/callback']);self.assertNotIn('secret',url);self.assertEqual(q['scope'],[oauth.SCOPES[p]])
    def test_encryption_context_and_key(self):
        _,_,ns,c=oauth.vault_config();token=oauth.seal(c,ns,GID,'id',{'access_token':'very-secret'})
        self.assertNotIn('very-secret',token);self.assertEqual(oauth.unseal(c,ns,GID,'id',token)['access_token'],'very-secret')
        for args in [(c,ns,GID2,'id'),(c,ns,GID,'other'),(Fernet(Fernet.generate_key()),ns,GID,'id')]:
            with self.assertRaises(ProviderError):oauth.unseal(*args,token)
    async def connect_tt(self,gid=GID,uid=UID):
        self.v.source.request=AsyncMock(side_effect=[tt_token(),{'error':{'code':'ok'},'data':{'user':{'open_id':'subject','display_name':'Test creator'}}}])
        return await self.v.connect(gid,uid,'tiktok','code',1)
    async def test_tiktok_connect_isolation_and_disconnect(self):
        rid=await self.connect_tt();metadata=await self.v.list(GID)
        self.assertEqual(metadata[0]['label'],'Test creator');self.assertNotIn('access_token',str(metadata));self.assertEqual(await self.v.list(GID2),[])
        with self.assertRaises(ProviderError):await self.v.credentials(None,GID2,'tiktok',rid)
        with self.assertRaises(PermissionError):await self.v.disconnect(GID,UID+1,UID+2,rid)
        self.v.source.request=AsyncMock(return_value={})
        self.assertTrue(await self.v.disconnect(GID,UID,UID+2,rid));self.assertEqual(await self.v.list(GID),[])
        self.assertEqual(self.v.source.request.call_args.args[2],'https://open.tiktokapis.com/v2/oauth/revoke/')
    async def test_instagram_exchange(self):
        self.v.source.request=AsyncMock(side_effect=[{'data':[{'access_token':'short','user_id':123}]},{'access_token':'long','expires_in':5184000},{'data':[{'user_id':'123','username':'creator'}]}])
        rid=await self.v.connect(GID,UID,'instagram','code',1)
        self.assertEqual((await self.v.credentials(None,GID,'instagram',rid))['access_token'],'long')
        calls=self.v.source.request.call_args_list
        self.assertEqual(calls[0].args[2],'https://api.instagram.com/oauth/access_token');self.assertEqual(calls[1].kwargs['params']['grant_type'],'ig_exchange_token')
    async def test_tiktok_scope_denied(self):
        self.v.source.request=AsyncMock(return_value=tt_token(scope='user.info.basic'))
        with self.assertRaises(ProviderError):await self.v.connect(GID,UID,'tiktok','code',1)
        self.assertEqual(self.v.rows,{})
    async def test_tiktok_refresh_rotation(self):
        rid=await self.connect_tt(); rec=(await self.v.db(None,'GET',GID,rid))[0][1];rec['expires']=int(time.time())-1;await self.v.put(None,GID,rid,rec)
        self.v.source.request=AsyncMock(return_value=tt_token('new-access','new-refresh'))
        result=await self.v.credentials(None,GID,'tiktok',rid)
        self.assertEqual(result['access_token'],'new-access');self.assertEqual((await self.v.db(None,'GET',GID,rid))[0][1]['refresh_token'],'new-refresh')
        self.assertEqual(self.v.source.request.call_args.kwargs['data']['refresh_token'],'refresh')
        await self.v.credentials(None,GID,'tiktok',rid);self.v.source.request.assert_awaited_once()
    async def test_instagram_refresh(self):
        rid=oauth.record_id('instagram','123');await self.v.put(None,GID,rid,dict(platform='instagram',subject='123',owner=str(UID),label='@creator',access_token='old',expires=int(time.time())+3600))
        self.v.source.request=AsyncMock(return_value={'access_token':'new','expires_in':5184000})
        self.assertEqual((await self.v.credentials(None,GID,'instagram',rid))['access_token'],'new');self.assertEqual(self.v.source.request.call_args.kwargs['params']['grant_type'],'ig_refresh_token')
    async def test_quota_and_other_admin(self):
        rid=await self.connect_tt()
        with self.assertRaises(ProviderError):await self.connect_tt(uid=UID+1)
        d=tt_token();d['open_id']='other';self.v.source.request=AsyncMock(side_effect=[d,{'error':{'code':'ok'},'data':{'user':{'open_id':'other','display_name':'Other'}}}])
        with self.assertRaises(ProviderError):await self.v.connect(GID,UID,'tiktok','code',1)
        self.assertEqual(len(self.v.rows),1)
        with self.assertRaises(ProviderError):await self.connect_tt(gid=GID2)
    async def test_oauth_sources_no_global_required(self):
        s=Sources();s.request=AsyncMock(return_value={'data':[{'id':'vid','media_type':'VIDEO','permalink':'https://www.instagram.com/reel/abc/'}]})
        rows=await s.fetch(None,'instagram','oauth-id',credential={'id':'123','access_token':'private','label':'creator'})
        self.assertEqual(rows[0]['id'],'vid');self.assertEqual(s.request.call_args.kwargs['headers']['Authorization'],'Bearer private')

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,ENV,clear=True);self.env.start();self.addCleanup(self.env.stop)
        self.sessions=patch.dict(dashboard._sessions,{},clear=True);self.sessions.start();self.addCleanup(self.sessions.stop)
        self.u=dict(profile={'id':str(UID)},csrf='csrf',expires=time.monotonic()+120)
        dashboard._sessions['sid']=self.u;self.client=dashboard.app.test_client()
        self.start='/api/social-oauth/'+str(GID)+'/instagram/start';self.callback='/oauth/social/instagram/callback'
    def login(self):
        with self.client.session_transaction() as s:s['sid']='sid'
    def test_auth_csrf_and_state(self):
        self.assertEqual(self.client.post(self.start).status_code,401);self.login()
        with patch.object(dashboard,'bridge',return_value={'ok':True}) as br:
            self.assertEqual(self.client.post(self.start).status_code,403);br.assert_not_called()
            r=self.client.post(self.start,headers={'X-CSRF-Token':'csrf'});self.assertEqual(r.status_code,200);state=parse_qs(urlsplit(r.json['url']).query)['state'][0]
            self.assertEqual(self.client.get(self.callback,query_string={'state':'wrong','code':'abc'}).status_code,400)
            self.assertEqual(self.client.get('/oauth/social/tiktok/callback',query_string={'state':state,'code':'abc'}).status_code,400)
            r=self.client.get(self.callback,query_string={'state':state,'code':'abc','guild_id':str(GID2)})
            self.assertEqual(r.status_code,303);self.assertEqual(r.location,'/server/'+str(GID)+'#social-center')
            br.assert_called_with('social_oauth',gid=GID,uid=UID,payload={'action':'connect','platform':'instagram','code':'abc'})
            self.assertEqual(self.client.get(self.callback,query_string={'state':state,'code':'abc'}).status_code,400)
    def test_cancel_and_expiration(self):
        self.login()
        with patch.object(dashboard,'bridge',return_value={'ok':True}) as br:
            self.client.post(self.start,headers={'X-CSRF-Token':'csrf'});state=self.u['social_pending']['state'];br.reset_mock()
            self.assertEqual(self.client.get(self.callback,query_string={'state':state,'error':'access_denied'}).status_code,303);br.assert_not_called()
            self.client.post(self.start,headers={'X-CSRF-Token':'csrf'});self.u['social_pending']['expires']=0
            self.assertEqual(self.client.get(self.callback,query_string={'state':self.u['social_pending']['state'],'code':'abc'}).status_code,400)
    def test_disconnect_csrf(self):
        self.login();url='/api/social-oauth/'+str(GID)+'/disconnect'
        with patch.object(dashboard,'bridge',return_value={}) as br:
            self.assertEqual(self.client.post(url,json={'id':'x'}).status_code,403);br.assert_not_called()
            self.assertEqual(self.client.post(url,json={'id':'x'},headers={'X-CSRF-Token':'csrf'}).status_code,200)
            br.assert_called_once_with('social_oauth',gid=GID,uid=UID,payload={'action':'disconnect','id':'x'})

if __name__=='__main__':unittest.main()
