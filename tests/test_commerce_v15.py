import asyncio,hashlib,hmac,json,os,time,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch
import nexus_commerce as c
import nexus_checkout as checkout
from nexus_premium import Premium
A=123456789012345678;B=223456789012345678;G=323456789012345678;H=423456789012345678
class CommerceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(c,'FILE',str(Path(self.tmp.name)/'ledger.json'));p.start();self.addCleanup(p.stop)
        p=patch('config.OWNER_IDS',[A]);p.start();self.addCleanup(p.stop)
        self.guild=O(id=G,owner_id=B,name='Test');self.other=O(id=H,owner_id=A,name='Other')
        self.bot=O(guilds=[self.guild,self.other],get_guild=lambda id:next((g for g in [self.guild,self.other] if g.id==id),None),premium=Premium(Path(self.tmp.name)/'legacy.json'))
    async def act(self,who,**p):return await c.action(self.bot,who,p)
    def test_catalog(self):
        p=c.catalog();self.assertEqual(len(p),23);self.assertEqual(sum(x['category']=='pack' for x in p.values()),3);self.assertEqual(p['server_ii']['slots'],3)
    async def test_owner_only(self):
        for p in [dict(action='balance',target=str(B),type='bits',amount=500),dict(action='grant',target=str(B),key='pack_iii'),dict(action='campaign'),dict(action='product'),dict(action='approve'),dict(action='lookup',target=str(A))]:
            with self.assertRaises(PermissionError):await self.act(B,**p)
    async def test_manual_pending_and_idempotent(self):
        r=await self.act(B,action='order',key='bits200');self.assertEqual(c.load()['wallets'].get(str(B),{}),{})
        with self.assertRaises(ValueError):await self.act(A,action='approve',id=r['id'],verified=False)
        for _ in range(2):await self.act(A,action='approve',id=r['id'],verified=True)
        self.assertEqual(c.load()['wallets'][str(B)]['bits'],200)
    async def test_gift_single_use(self):
        r=await self.act(A,action='order',key='pack_ii',months=12,gift=True)
        await self.act(A,action='approve',id=r['id'],verified=True)
        code=c.load()['orders'][r['id']]['code'];p=await self.act(B,action='gift_preview',code=code);self.assertEqual(p['months'],12)
        await self.act(B,action='redeem',code=code,guilds=[str(G)])
        with self.assertRaises(ValueError):await self.act(A,action='redeem',code=code,guilds=[])
        self.assertEqual(c.guild_rank(G),4);self.assertEqual(self.bot.premium.snapshot(B)['rank'],3)
        self.assertNotIn('code',c.load()['orders'][r['id']])
    async def test_gift_nonplan(self):
        r=await self.act(A,action='order',key='bits1000',gift=True);await self.act(A,action='approve',id=r['id'],verified=True)
        code=c.load()['orders'][r['id']]['code'];await self.act(B,action='redeem',code=code,guilds=[]);self.assertEqual(c.load()['wallets'][str(B)]['bits'],1150)
    async def test_assignment_owner_and_limit(self):
        await self.act(A,action='grant',target=str(B),key='server_i')
        with self.assertRaises(PermissionError):await self.act(B,action='assign',guild=str(H))
        await self.act(B,action='assign',guild=str(G));self.assertEqual(c.guild_rank(G),4);self.assertTrue(self.bot.premium.check(A,'shuffle',G));self.assertFalse(self.bot.premium.check(A,'informacion banner',G))
        from nexus_defense import entitlement
        from nexus_premium_features import limits
        from nexus_social import rank_for
        self.assertTrue(entitlement(self.bot,self.guild));self.assertEqual(rank_for(self.bot,self.guild),4);self.assertGreater(limits(self.bot,self.guild)[0],0)
    async def test_price_snapshot_and_campaign(self):
        r=await self.act(B,action='order',key='bits200');now=int(time.time());await self.act(A,action='campaign',title='Black Friday',enabled=True,start=now-1,end=now+100,discount=20,items=['bits200']);self.assertEqual(c.catalog()['bits200']['total'],159)
        self.assertEqual(c.load()['orders'][r['id']]['amount'],199)
        await self.act(A,action='product',key='bits200',name='Bits',cents=400,discount=30,enabled=False,bits=250)
        self.assertEqual(c.catalog()['bits200']['total'],280)
        with self.assertRaises(ValueError):await self.act(B,action='order',key='bits200')
    async def test_ai_access_quota_and_refund(self):
        self.assertFalse(c.ai_access(self.bot,B,G));await self.act(A,action='grant',target=str(B),key='ai_core');self.assertTrue(c.ai_access(self.bot,B,G))
        t=c.reserve_ai(self.bot,B,G);self.assertTrue(t);c.refund_ai(t);self.assertEqual(c.load()['usage'][t[1]],0)
        d=c.load();d['usage'][t[1]]=120;c.save(d);self.assertIsNone(c.reserve_ai(self.bot,B,G));await self.act(A,action='balance',target=str(B),type='credits',amount=1);t=c.reserve_ai(self.bot,B,G);self.assertEqual(t[0],'credits');self.assertEqual(c.load()['wallets'][str(B)]['credits'],0);c.refund_ai(t)
    async def test_legacy_eternity(self):
        self.bot.premium.grant(B,'eternity',30,A);self.assertTrue(c.ai_access(self.bot,B,G));self.assertFalse(c.ai_access(self.bot,B,G,review=True));self.bot.premium.link(B,G);self.assertTrue(c.ai_access(self.bot,A,G,review=True))
    async def test_cashshop(self):
        await self.act(A,action='balance',target=str(B),type='bits',amount=500);await self.act(B,action='cashshop',key='credits100');self.assertEqual(c.load()['wallets'][str(B)],{'bits':0,'credits':100});self.assertFalse(c.ai_access(self.bot,B,G))
        with self.assertRaises(ValueError):await self.act(B,action='cashshop',key='credits100')
    async def test_renewal_and_revocation(self):
        for _ in range(3):await self.act(A,action='grant',target=str(B),key='ai_core')
        d=c.load();g=list(d['grants'].values());self.assertEqual(g[1]['start'],g[0]['expires']);self.assertEqual(g[2]['start'],g[1]['expires']);self.assertEqual(len(c.active_grants(d,B)),1)
        await self.act(A,action='revoke',id=g[0]['id']);self.assertFalse(c.ai_access(self.bot,B,G))
    def test_webhook_signature(self):
        raw=b'{"type":"other"}';secret='whsec_example';now=int(time.time());sig=hmac.new(secret.encode(),str(now).encode()+b'.'+raw,hashlib.sha256).hexdigest();header=f't={now},v1={sig}'
        self.assertEqual(checkout.event(raw,header,secret)['type'],'other')
        with self.assertRaises(PermissionError):checkout.event(raw+b' ',header,secret)
        with self.assertRaises(PermissionError):checkout.event(raw,header,secret,now+301)
    async def test_stripe_exact_total(self):
        with patch.dict(os.environ,{'STRIPE_SECRET_KEY':'sk_test_fake','STRIPE_WEBHOOK_SECRET':'whsec_fake','NEXUS_STRIPE_TEST_MODE':'1'}):
            r=await self.act(B,action='order',key='bits200',method='stripe');obj=dict(metadata={'order_id':r['id']},client_reference_id=r['id'],currency='usd',amount_total=1,mode='payment',livemode=False,id='cs_test_example',payment_status='paid');e={'type':'checkout.session.completed','data':{'object':obj}}
            with self.assertRaises(ValueError):checkout.fulfill(e)
            obj['amount_total']=199;checkout.fulfill(e);checkout.fulfill(e);self.assertEqual(c.load()['wallets'][str(B)]['bits'],200)
    def test_web_pages_permissions_and_csrf(self):
        import dashboard
        with dashboard.app.test_client() as client:
            for path in ['/','/premium','/tienda']:self.assertEqual(client.get(path).status_code,200)
            self.assertEqual(client.get('/tienda.html').status_code,301);self.assertEqual(client.get('/api/commerce').status_code,401)
            for user,expected in [(B,403),(A,200)]:
                with patch.dict(dashboard._sessions,{'test':dict(profile={'id':str(user),'username':'test'},csrf='ok',expires=time.monotonic()+60)}):
                    with client.session_transaction() as s:s['sid']='test'
                    self.assertEqual(client.get('/dashboard/commerce').status_code,expected);self.assertEqual(client.post('/api/commerce',json={'action':'balance'}).status_code,403)
                    self.assertIn(b'ngc-wallet-template',client.get('/tienda').data)
                    self.assertIn(b'/pagos?producto=bits200',client.get('/tienda').data)
    def test_slash_registration(self):
        import discord
        from discord import app_commands
        from nexus_commerce_discord import install
        g=app_commands.Group(name='premium',description='Test');install(self.bot,g);self.assertEqual(len(g.commands),8)
        self.assertIn('darpack',[x.name for x in g.commands])
