import asyncio, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import nexus_premium_features as f
from nexus_premium import Premium
from dashboard_bridge import make_handler
import dashboard
UID=123456789012345678; GID=223456789012345678; STAFF=323456789012345678; OTHER=423456789012345678

class StudioRegression(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        for module,name in [('nexus_premium_features','FILE'),('nexus_delegation','FILE')]:
            p=patch(module+'.'+name,str(Path(self.tmp.name)/(module+'.json')));p.start();self.addCleanup(p.stop)
        self.p=Premium(Path(self.tmp.name)/'accounts.json');self.p.feature_lock=asyncio.Lock()
        self.m=O(id=UID,guild_permissions=O(administrator=True,manage_guild=True))
        self.g=O(id=GID,owner_id=UID,me=O(edit=AsyncMock()),name='Test',fetch_member=AsyncMock(return_value=self.m))
        self.b=O(is_ready=lambda:True,nexus_initialized=True,premium=self.p,premium_manager=lambda uid:uid==STAFF,get_guild=lambda gid:self.g if gid==GID else None,guilds=[self.g])
        self.h=make_handler(self.b,None,None,None,None,None)
    async def call(self,p,uid=UID):return await self.h('premium_features',uid=uid,gid=GID,payload=p)
    async def test_owner_buyer_without_global_staff_can_use_studio(self):
        self.assertFalse(self.b.premium_manager(UID))
        self.assertFalse((await self.call({'action':'list'}))['active'])
        self.p.grant(UID,'eternity',30,STAFF)
        self.assertFalse((await self.call({'action':'list'}))['can_brand'])
        with self.assertRaisesRegex(PermissionError,'Vincula'):await self.call({'action':'brand','field':'bio','value':'Bio'})
        self.assertTrue((await self.call({'action':'link'}))['can_brand'])
        self.assertTrue((await self.call({'action':'brand','field':'bio','value':'Bio'}))['can_brand'])
        self.g.me.edit.assert_awaited_once_with(bio='Bio',reason='Nexus Premium guild branding')
        s=await self.call({'action':'add','kind':'replies','trigger':'hola','body':'hola!'});self.assertEqual(len(s['items']['replies']),1)
        self.p.revoke(UID,STAFF);s=await self.call({'action':'list'});self.assertFalse(s['linked']);self.assertFalse(s['can_brand'])
    async def test_non_owner_even_global_staff_cannot_use_studio(self):
        self.g.fetch_member.return_value=O(id=STAFF,guild_permissions=O(administrator=True,manage_guild=True))
        self.p.grant(STAFF,'eternity',30,STAFF)
        with self.assertRaisesRegex(PermissionError,'propietario'):await self.call({'action':'list'},STAFF)
        with self.assertRaises(PermissionError):await self.call({'action':'link'},STAFF)
        with self.assertRaises(PermissionError):await self.h('premium_grant',uid=UID,target=str(OTHER),plan='eternity',days=30)
    async def test_annual_products_are_scoped_and_expire(self):
        f.grant_annual(GID,'branding',STAFF)
        s=await self.call({'action':'list'});self.assertTrue(s['can_brand']);self.assertFalse(s['active'])
        self.assertEqual((await self.h('premium_me',uid=UID))['annual_memberships'][0]['plan'],'branding')
        self.assertEqual((await self.h('premium_me',uid=OTHER))['annual_memberships'],[])
        with patch.object(f.time,'time',return_value=time.time()+366*86400):
            self.assertEqual((await self.h('premium_me',uid=UID))['annual_memberships'],[])
        f.revoke_annual(GID,STAFF);self.assertFalse((await self.call({'action':'list'}))['can_brand'])
    async def test_public_cards_mark_annual_products_separately(self):
        with dashboard.app.test_client() as c:
            res=c.get('/premium');self.assertEqual(res.status_code,200)
            self.assertIn(b'data-annual-buy="branding"',res.data);self.assertIn(b'data-annual-buy="private_bot"',res.data)
    async def test_studio_http_routes_require_session_and_csrf(self):
        with dashboard.app.test_client() as c:
            url='/api/premium-features/'+str(GID)
            self.assertEqual(c.get(url).status_code,401)
            with patch.dict(dashboard._sessions,{'test':dict(profile={'id':str(UID)},csrf='ok',expires=time.monotonic()+60)}),patch.object(dashboard,'bridge',return_value={'active':True}) as br:
                with c.session_transaction() as sess:sess['sid']='test'
                self.assertEqual(c.get(url).status_code,200);br.assert_called_with('premium_features',gid=GID,uid=UID,payload={'action':'list'})
                br.reset_mock();r=c.post(url,json={'action':'link'});self.assertEqual(r.status_code,403);br.assert_not_called()
                self.assertEqual(c.post(url,json={'action':'link'},headers={'X-CSRF-Token':'ok'}).status_code,200)
                br.assert_called_once_with('premium_features',gid=GID,uid=UID,payload={'action':'link'})
