import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
import nexus_commerce as c
import nexus_payments as p
OWNER='123456789012345678'; BUYER='223456789012345678'; STAFF='323456789012345678'; OTHER='423456789012345678'

class ChatLifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        for mock in (patch.object(c,'FILE',str(Path(tmp.name)/'ledger.json')),patch('config.OWNER_IDS',[int(OWNER)]),patch.object(p,'notify',new_callable=AsyncMock,return_value=True)):
            mock.start();self.addCleanup(mock.stop)
        self.bot=SimpleNamespace(guilds=[],get_guild=lambda _:None,premium_manager=lambda i:i==int(STAFF))
    async def act(self,who,action,**kw):return await p.action(self.bot,who,dict(action=action,**kw))
    async def order(self):
        await self.act(OWNER,'save_settings',methods=[dict(id='nequi',name='Nequi',details='Transferencia',url='',enabled=True)])
        row=await self.act(BUYER,'order',key='bits200',route='web',payment_method='nequi')
        await self.act(BUYER,'message',id=row['id'],text='Comprobante de prueba',link='https://example.com/receipt')
        return row['id']
    async def test_archive_restore(self):
        id=await self.order();await self.act(OWNER,'archive_chat',id=id,confirmed=True)
        self.assertFalse((await self.act(OWNER,'list'))['orders'])
        self.assertTrue((await self.act(OWNER,'inbox'))['orders'][0]['inbox_archived'])
        self.assertFalse((await self.act(BUYER,'inbox'))['orders'][0]['inbox_archived'])
        self.assertEqual(len((await self.act(OWNER,'detail',id=id))['case']['messages']),1)
        await self.act(OWNER,'restore_chat',id=id,confirmed=True)
        self.assertFalse((await self.act(OWNER,'list'))['orders'][0]['inbox_archived'])
    async def test_new_buyer_message_reopens(self):
        id=await self.order();await self.act(OWNER,'archive_chat',id=id,confirmed=True)
        await self.act(BUYER,'message',id=id,text='Seguimiento')
        self.assertEqual((await self.act(OWNER,'list'))['orders'][0]['message_count'],2)
    async def test_delete_pending_preserves_order_and_review(self):
        id=await self.order();before=c.load()['orders'][id]
        await self.act(OWNER,'delete_chat',id=id,confirmed=True)
        self.assertEqual(c.load()['orders'][id],before)
        for who in (OWNER,BUYER,STAFF):self.assertFalse((await self.act(who,'inbox'))['orders'])
        for who in (OWNER,BUYER):
            detail=await self.act(who,'detail',id=id);self.assertFalse(detail['can_message']);self.assertFalse(detail['case']['messages'])
            with self.assertRaises(ValueError):await self.act(who,'message',id=id,text='No debe reaparecer')
        self.assertTrue((await self.act(OWNER,'detail',id=id))['can_review'])
        await self.act(OWNER,'approve',id=id,verified=True);self.assertEqual(c.load()['wallets'][BUYER]['bits'],200)
    async def test_delete_completed_preserves_balance(self):
        id=await self.order();await self.act(OWNER,'approve',id=id,verified=True);await self.act(OWNER,'delete_chat',id=id,confirmed=True)
        self.assertEqual(c.load()['wallets'][BUYER]['bits'],200);self.assertFalse((await self.act(OWNER,'inbox'))['orders'])
    async def test_owner_and_confirmation(self):
        id=await self.order()
        for action in ('archive_chat','restore_chat','delete_chat'):
            for who in (BUYER,STAFF,OTHER):
                with self.assertRaises(PermissionError):await self.act(who,action,id=id,confirmed=True)
            with self.assertRaises(ValueError):await self.act(OWNER,action,id=id)
        self.assertEqual(len((await self.act(OWNER,'detail',id=id))['case']['messages']),1)
    async def test_legacy_deleted_and_clear(self):
        id=await self.order();await self.act(OWNER,'clear_chat',id=id,confirmed=True)
        self.assertEqual(len((await self.act(OWNER,'list'))['orders']),1)
        data=c.load();data['payment_cases'][id]['archived']=True;c.save(data)
        self.assertFalse((await self.act(OWNER,'inbox'))['orders'])
        with self.assertRaises(ValueError):await self.act(OWNER,'restore_chat',id=id,confirmed=True)
