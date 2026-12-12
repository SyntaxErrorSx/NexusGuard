import tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch, AsyncMock
import nexus_commerce as c
import nexus_payments as p
A='123456789012345678';B='223456789012345678';X='323456789012345678'

class WalletDock(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        for mock in (patch.object(c,'FILE',str(Path(tmp.name)/'ledger.json')),patch('config.OWNER_IDS',[int(A)]),patch.object(p,'notify',new_callable=AsyncMock,return_value=True)):
            mock.start();self.addCleanup(mock.stop)
        self.bot=O(guilds=[],get_guild=lambda _:None,premium_manager=lambda _:False)
    async def order(self):
        return await c.action(self.bot,B,{'action':'order','key':'bits200'})
    async def test_deleted_pending_removed_from_admin_list_and_still_reviewable(self):
        one=await self.order();two=await self.order();id=one['id']
        await p.action(self.bot,A,{'action':'delete_chat','id':id,'confirmed':True})
        data=await c.action(self.bot,A,{'action':'account'})
        self.assertEqual([x['id'] for x in data['pending']],[two['id']])
        self.assertEqual([x['id'] for x in data['pending_without_chat']],[id])
        self.assertEqual(c.load()['orders'][id]['status'],'pending')
        self.assertFalse((await p.action(self.bot,A,{'action':'detail','id':id}))['can_message'])
        self.assertTrue((await p.action(self.bot,A,{'action':'detail','id':id}))['can_review'])
        await p.action(self.bot,A,{'action':'approve','id':id,'verified':True})
        self.assertEqual(c.load()['wallets'][B]['bits'],200)
        self.assertFalse((await c.action(self.bot,A,{'action':'account'}))['pending_without_chat'])
    async def test_clear_does_not_remove_order_and_archive_is_not_delete(self):
        r=await self.order();id=r['id']
        for op in ('clear_chat','archive_chat'):
            await p.action(self.bot,A,{'action':op,'id':id,'confirmed':True})
            self.assertEqual(len((await c.action(self.bot,A,{'action':'account'}))['pending']),1)
    async def test_dock_balance_is_read_only_and_scoped(self):
        self.assertEqual(await c.action(self.bot,B,{'action':'wallet_summary'}),{'bits':0,'credits':0})
        self.assertFalse(c.load()['wallets'])
        await c.action(self.bot,A,{'action':'balance','target':B,'type':'bits','amount':550})
        await c.action(self.bot,A,{'action':'balance','target':B,'type':'credits','amount':100})
        self.assertEqual(await c.action(self.bot,B,{'action':'wallet_summary','target':A}),{'bits':550,'credits':100})
        self.assertEqual(await c.action(self.bot,X,{'action':'wallet_summary','target':B}),{'bits':0,'credits':0})
    async def test_retired_list_is_owner_only(self):
        r=await self.order();await p.action(self.bot,A,{'action':'delete_chat','id':r['id'],'confirmed':True})
        for who in (B,X):
            data=await c.action(self.bot,who,{'action':'account'})
            self.assertFalse(data['pending']);self.assertFalse(data['pending_without_chat'])
    def test_template_visibility_and_wallet_endpoint(self):
        import dashboard
        from flask import render_template
        now=int(time.time());d=c.load();d['campaign']={'enabled':True,'title':'Black Friday','discount':20,'start':now-5,'end':now+900,'items':[]};c.save(d)
        sess={'profile':{'id':A,'username':'Owner'},'csrf':'ok','expires':time.monotonic()+120}
        with dashboard.app.test_client() as client,patch.dict(dashboard._sessions,{'wallet-test':sess}):
            self.assertEqual(client.get('/api/commerce/wallet').status_code,401)
            self.assertNotIn(b'id="ng-wallet-dock"',client.get('/tienda').data)
            with client.session_transaction() as s:s['sid']='wallet-test'
            for path in ('/','/premium','/tienda','/pagos-soporte'):
                res=client.get(path);self.assertEqual(res.status_code,200,path)
                self.assertIn(b'id="ng-wallet-dock"',res.data,path);self.assertIn(b'id="ngc-promo"',res.data,path);self.assertIn(b'<header class="nav">',res.data,path)
            for path in ('/dashboard','/dashboard/commerce','/dashboard/global-bans'):
                res=client.get(path);self.assertEqual(res.status_code,200,path)
                self.assertNotIn(b'id="ng-wallet-dock"',res.data,path);self.assertNotIn(b'id="ngc-promo"',res.data,path);self.assertNotIn(b'<header class="nav">',res.data,path)
            with dashboard.app.test_request_context('/server/123456789012345678'):
                from flask import session
                session['sid']='wallet-test';s=render_template('base.html')
                self.assertNotIn('id="ng-wallet-dock"',s);self.assertNotIn('id="ngc-promo"',s);self.assertNotIn('<header class="nav">',s)
            with patch.object(dashboard,'bridge',return_value={'bits':550,'credits':100}) as bridge:
                res=client.get('/api/commerce/wallet');self.assertEqual(res.json,{'bits':550,'credits':100});self.assertEqual(res.headers['Cache-Control'],'no-store')
                bridge.assert_called_once_with('commerce',uid=int(A),payload={'action':'wallet_summary'})
