import json, os, unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from cryptography.fernet import Fernet
from nexus_social_oauth import Vault, vault_http_error, seal, vault_config, record_id
from nexus_social_sources import ProviderError

GID='123456789012345678'
ENV={'SUPABASE_URL':'https://example.supabase.co','SUPABASE_SECRET_KEY':'sb_secret_fake', 'NEXUS_SOCIAL_ENCRYPTION_KEY':Fernet.generate_key().decode()}

class Content:
    def __init__(self, payload): self.payload=payload
    async def read(self,n): return self.payload[:n]
    async def iter_chunked(self,n):
        for i in range(0,len(self.payload),n): yield self.payload[i:i+n]

class Response:
    def __init__(self,status,body): self.status=status; self.content=Content(body)
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass

class VaultRepairTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,ENV,clear=True); self.env.start(); self.addCleanup(self.env.stop)
        self.v=Vault()
    async def test_missing_table_diagnostic_and_no_secret(self):
        r=Response(404,json.dumps({'code':'PGRST205','message':'private-secret'}).encode())
        msg=str(await vault_http_error(r))
        self.assertIn('PGRST205',msg); self.assertIn('SUPABASE-V13-SOCIAL.sql',msg); self.assertNotIn('private-secret',msg)
    async def test_nonjson_404(self):
        self.assertIn('ng_social_oauth',str(await vault_http_error(Response(404,b'<html>error</html>'))))
    async def test_permission_and_schema(self):
        for status,code,expected in [(403,'42501','denegado'),(406,'PGRST106','public'),(400,'PGRST204','estructura'),(503,'PGRST002','temporalmente'),(429,'','temporalmente')]:
            with self.subTest(code=code):
                self.assertIn(expected,str(await vault_http_error(Response(status,json.dumps({'code':code}).encode()))))
    async def test_conflict_distinction(self):
        self.assertIn('otro servidor',str(await vault_http_error(Response(409,b'{"code":"23505"}'))))
        self.assertNotIn('otro servidor',str(await vault_http_error(Response(409,b'{"code":"23503"}'))))
    async def test_read_after_repair_and_filters(self):
        _,_,ns,cipher=vault_config();rid=record_id('instagram','123')
        data=[{'connection_id':rid,'ciphertext':seal(cipher,ns,GID,rid,{'access_token':'private'})}]
        calls=[]
        def request(*a,**kw):
            calls.append((a,kw));return Response(404,b'{"code":"PGRST205"}') if len(calls)==1 else Response(200,json.dumps(data).encode())
        s=SimpleNamespace(request=request)
        with self.assertRaisesRegex(ProviderError,'PGRST205'): await self.v.db(s,'GET',GID)
        self.assertEqual(await self.v.db(s,'GET',GID),[(rid,{'access_token':'private'})])
        args,kw=calls[-1];self.assertEqual(args[1],'https://example.supabase.co/rest/v1/ng_social_oauth'); self.assertEqual(kw['params'],{'namespace':'eq.nexusguard','guild_id':'eq.'+GID,'select':'connection_id,ciphertext'});self.assertEqual(kw['headers']['Accept-Profile'],'public');self.assertFalse(kw['allow_redirects'])
    async def test_empty_table_is_success(self):
        s=SimpleNamespace(request=lambda *a,**kw:Response(200,b'[]'))
        self.assertEqual(await self.v.db(s,'GET',GID),[])
    async def test_no_fallback_write_on_404(self):
        calls=[]
        def request(*a,**kw): calls.append((a,kw));return Response(404,b'{"code":"PGRST205"}')
        with self.assertRaises(ProviderError):await self.v.put(SimpleNamespace(request=request),GID,record_id('instagram','123'),{'access_token':'private'})
        self.assertEqual(len(calls),1);self.assertNotIn('private',str(calls[0][1]['json']))
        self.assertEqual(calls[0][1]['headers']['Content-Profile'],'public')

if __name__=='__main__':unittest.main()
