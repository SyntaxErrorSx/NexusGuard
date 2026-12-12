import tempfile, unittest, base64, io, time
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch, AsyncMock
import nexus_commerce as c
import nexus_payments as p
A='123456789012345678';B='223456789012345678';X='323456789012345678'
class Payments(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        for x in [patch.object(c,'FILE',str(Path(t.name)/'ledger.json')),patch('config.OWNER_IDS',[int(A)]),patch.object(p,'notify',new_callable=AsyncMock,return_value=True)]:x.start();self.addCleanup(x.stop)
        self.bot=O(guilds=[],get_guild=lambda i:None,premium_manager=lambda i:False)
    async def act(self,who,action,**kw):return await p.action(self.bot,who,dict(action=action,**kw))
    async def config(self):
        return await self.act(A,'save_settings',methods=[dict(id='nequi',name='Nequi',details='Transferencia',url='https://example.com/pay',enabled=True)])
    async def order(self):
        await self.config();return await self.act(B,'order',key='bits200',route='web',payment_method='nequi')
    async def test_owner_settings(self):
        with self.assertRaises(PermissionError):await self.act(B,'save_settings',methods=[])
        await self.config();self.assertEqual((await self.act(A,'settings'))['methods'][0]['id'],'nequi')
    async def test_reject_bad_links(self):
        for u in ['javascript:alert(1)','http://x.com','https://x.com@other.com','https://x.com/\nabc']:
            with self.assertRaises(ValueError):p.url(u)
    async def test_order_private_and_pending(self):
        r=await self.order();self.assertEqual(r['status'],'pending');self.assertFalse(c.load()['wallets'])
        with self.assertRaises(PermissionError):await self.act(X,'detail',id=r['id'])
        self.assertEqual((await self.act(B,'detail',id=r['id']))['case']['methods'][0]['name'],'Nequi')
        with self.assertRaises(PermissionError):await self.act(B,'approve',id=r['id'],verified=True)
        with self.assertRaises(PermissionError):await self.act(X,'message',id=r['id'],text='test')
    async def test_message_and_receipt(self):
        from PIL import Image
        r=await self.order();buf=io.BytesIO();Image.new('RGB',(32,32),'gold').save(buf,format='PNG')
        await self.act(B,'message',id=r['id'],text='He pagado',image=base64.b64encode(buf.getvalue()).decode())
        await self.act(A,'message',id=r['id'],text='Recibido')
        d=await self.act(A,'detail',id=r['id']);self.assertEqual(len(d['case']['messages']),2);self.assertTrue(d['case']['messages'][0]['image']);self.assertTrue(d['case']['messages'][1]['staff'])
        with self.assertRaises(ValueError):await self.act(B,'message',id=r['id'],image='bm90IGFuIGltYWdl')
    async def test_approval_and_hide(self):
        r=await self.order();id=r['id']
        with self.assertRaises(ValueError):await self.act(A,'approve',id=id,verified=False)
        with self.assertRaises(ValueError):await self.act(B,'hide',id=id)
        await self.act(A,'approve',id=id,verified=True)
        with self.assertRaises(ValueError):await self.act(A,'approve',id=id,verified=True)
        self.assertEqual(c.load()['wallets'][B]['bits'],200)
        await self.act(B,'hide',id=id);self.assertEqual(c.load()['wallets'][B]['bits'],200);self.assertFalse((await self.act(B,'list'))['orders']);self.assertTrue(c.load()['orders'][id]['hidden'])
    async def test_reject(self):
        r=await self.order();await self.act(A,'reject',id=r['id']);self.assertEqual(c.load()['orders'][r['id']]['status'],'cancelled');self.assertFalse(c.load()['wallets'])
    async def test_grant_hide(self):
        d=c.load();id=c.grant(d,B,c.catalog(d)['pack_i'],1);c.save(d)
        with self.assertRaises(ValueError):await self.act(B,'hide_grant',id=id)
        d=c.load();d['grants'][id]['revoked']=True;c.save(d);await self.act(B,'hide_grant',id=id);self.assertTrue(c.load()['grants'][id]['hidden'])
    async def test_no_method(self):
        with self.assertRaises(ValueError):await self.act(B,'order',key='bits200',route='web',payment_method='fake')
    def test_web_routes(self):
        import dashboard
        with dashboard.app.test_client() as client:
            self.assertEqual(client.get('/pagos?producto=bits200').status_code,401)
            self.assertEqual(client.get('/pagos-soporte').status_code,401)
            with patch.dict(dashboard._sessions,{'paytest':dict(profile={'id':B,'username':'test'},csrf='ok',expires=time.monotonic()+60)}):
                with client.session_transaction() as s:s['sid']='paytest'
                self.assertEqual(client.get('/pagos?producto=bits200').status_code,200)
                self.assertEqual(client.get('/pagos?producto=unknown').status_code,404)
                self.assertEqual(client.get('/pagos-soporte').status_code,200)
                self.assertEqual(client.post('/api/payments',json={'action':'save_settings'}).status_code,403)
                self.assertNotIn(b'/#nexus-lab',client.get('/tienda').data)
    async def test_ticket_reuse(self):
        import discord
        from unittest.mock import AsyncMock
        channel=O(topic='',jump_url='https://discord.com/channels/123456789012345678/223456789012345678',send=AsyncMock(),permissions_for=lambda _:O(view_channel=True))
        everyone=object();member=object();me=type('Me',(),{'guild_permissions':O(manage_channels=True)})()
        guild=O(id=int(X),me=me,default_role=everyone,text_channels=[],categories=[],fetch_member=AsyncMock(return_value=member),create_text_channel=AsyncMock(return_value=channel))
        self.bot.get_guild=lambda id:guild if id==int(X) else None
        await self.act(A,'save_settings',guild=X,methods=[])
        r=await self.act(B,'order',key='bits200',route='discord');channel.topic='Nexus Payments:'+r['id']
        with self.assertRaises(PermissionError):await self.act(X,'ticket',id=r['id'])
        first=await self.act(B,'ticket',id=r['id']);guild.text_channels.append(channel)
        second=await self.act(B,'ticket',id=r['id']);self.assertEqual(first,second);self.assertEqual(guild.create_text_channel.await_count,1);self.assertEqual(channel.send.await_count,1)
        self.assertFalse(guild.create_text_channel.call_args.kwargs['overwrites'][everyone].view_channel)
