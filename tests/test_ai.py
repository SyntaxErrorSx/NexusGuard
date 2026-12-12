import asyncio
import os
import unittest
from unittest.mock import patch
from nexus_ai import AIService, AIError, Provider, parse_reply, NEXUS_URL, OPENROUTER_URL, SECRET

class Response:
    def __init__(self,data,status=200): self.data=data; self.status=status
    async def __aenter__(self): return self
    async def __aexit__(self,*a): pass
    async def json(self,**kw): return self.data
class Session:
    def __init__(self,data,status=200): self.response=Response(data,status); self.calls=[]
    def post(self,url,**kwargs): self.calls.append((url,kwargs)); return self.response

class Tests(unittest.IsolatedAsyncioTestCase):
    def service(self,**env):
        with patch.dict(os.environ,env,clear=True): return AIService()
    async def test_nexus_openrouter(self):
        s=self.service(); messages=[{'role':'system','content':'instructions'},{'role':'user','content':'Hola'}]
        for name,url in [('nexus',NEXUS_URL),('openrouter',OPENROUTER_URL)]:
            client=Session({'choices':[{'message':{'content':'Hola'}}],'model':'test','usage':{'total_tokens':25}})
            self.assertEqual(await s.request(client,Provider(name,'fake','model'),messages),('Hola','test',25))
            got,req=client.calls[0]; self.assertEqual(got,url); self.assertEqual(req['headers']['Authorization'],'Bearer fake'); self.assertEqual(req['json']['model'],'model'); self.assertEqual(req['json']['messages'],messages); self.assertFalse(req['allow_redirects'])
    async def test_gemini(self):
        s=self.service(); client=Session({'candidates':[{'content':{'parts':[{'text':'hidden','thought':True},{'text':'Hola'}]}}]})
        out=await s.request(client,Provider('gemini','fake','gemini-test'),[{'role':'system','content':'sys'},{'role':'user','content':'hi'}]); self.assertEqual(out,('Hola','gemini-test',None)); _,r=client.calls[0]; self.assertEqual(r['headers'],{'x-goog-api-key':'fake'}); self.assertEqual(r['json']['systemInstruction']['parts'][0]['text'],'sys')
    async def test_errors(self):
        s=self.service(); client=Session({},429)
        with self.assertRaisesRegex(AIError,'429'): await s.request(client,Provider('nexus','fake','m'),[])
        with self.assertRaises(AIError): parse_reply(Provider('nexus','fake','m'),{'choices':[]})
    async def test_limits_and_keys(self):
        s=self.service(NEXUS_API_KEY='fake'); a=(1,2,3); s.reserve(a)
        with self.assertRaises(AIError): s.reserve((1,4,3))
        s.active.clear()
        with self.assertRaises(AIError): s.reserve(a)
        with self.assertRaisesRegex(AIError,'credenciales'): await s.ask((1,2,4),'nxf_live_fake')
    async def test_no_fallback_even_if_old_env_enabled(self):
        s=self.service(NEXUS_API_KEY='fake',GEMINI_API_KEY='fake',NEXUS_AI_FALLBACK='1')
        calls=[]
        async def fake(session,p,messages):
            calls.append(p.name)
            raise AIError('quota',retry=True)
        s.request=fake
        with self.assertRaises(AIError): await s.ask((1,2,3),'hello')
        self.assertEqual(calls,['nexus']); self.assertFalse(s.active)

    async def test_global_selection_ignores_old_guild_override(self):
        s=self.service(NEXUS_AI_PROVIDER='gemini',NEXUS_API_KEY='fake',GEMINI_API_KEY='fake',OPENROUTER_API_KEY='fake',NEXUS_AI_MEMORY='1')
        calls=[]
        async def fake(session,p,messages):
            calls.append((p.name,messages));return 'reply',p.model,10
        s.request=fake
        self.assertEqual([p.name for p in s.candidates('openrouter')],['gemini'])
        self.assertEqual((await s.ask((1,2,3),'first','nexus')).provider,'gemini')
        self.assertEqual((await s.ask((2,2,3),'second','openrouter')).provider,'gemini')
        self.assertEqual(len(calls[-1][1]),2)

    def test_redact(self):
        r=parse_reply(Provider('nexus','fake','m'),{'choices':[{'message':{'content':'nxf_live_fake'}}]}); self.assertEqual(r[0],'[credencial omitida]')

if __name__=='__main__': unittest.main()
