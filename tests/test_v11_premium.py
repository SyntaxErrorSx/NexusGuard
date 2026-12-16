import unittest,tempfile,time
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
from nexus_premium import Premium,PLANS,REQUIRED,FILE
from nexus_storage import table_for
from dashboard_bridge import make_handler
import dashboard
UID=123456789012345678; TARGET=223456789012345678; GID=323456789012345678
class PremiumTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.now=1000;self.p=Premium(Path(self.tmp.name)/FILE,lambda:self.now)
    def test_rank_expiry_and_revoke(self):
        self.assertFalse(self.p.check(TARGET,'shuffle',GID));self.assertTrue(self.p.check(TARGET,'ban',GID));self.p.grant(TARGET,'aegis',1,UID)
        self.assertTrue(self.p.check(TARGET,'shuffle',GID,claim=True));self.assertFalse(self.p.check(TARGET,'informacion banner',GID));self.assertEqual(self.p.snapshot(TARGET)['servers'],[str(GID)])
        self.now+=86401;self.assertFalse(self.p.check(TARGET,'shuffle',GID));self.p.grant(TARGET,'eternity',1,UID);self.assertTrue(self.p.check(TARGET,'ajustes premium comunidad',GID));self.p.revoke(TARGET,UID);self.assertFalse(self.p.snapshot(TARGET)['active'])
    def test_server_limit_and_renew(self):
        one=self.p.grant(TARGET,'aegis',1,UID);two=self.p.grant(TARGET,'aegis',1,UID);self.assertEqual(two['expires']-one['expires'],86400)
        for x in range(60):self.assertTrue(self.p.check(TARGET,'shuffle',GID+x,claim=True))
        self.assertFalse(self.p.check(TARGET,'shuffle',GID+60,claim=True));self.assertTrue(self.p.check(TARGET,'shuffle',GID));self.assertEqual(table_for(FILE),'ng_config')
    def test_all_time_limited_products_are_subscription_rows(self):
        from nexus_premium_notices import is_subscription_product
        self.assertTrue(is_subscription_product({'category':'store','days':30,'slots':1}))
        self.assertTrue(is_subscription_product({'category':'ai','months':True}))
        self.assertFalse(is_subscription_product({'category':'store','credits':100}))

    def test_bad_payload(self):
        for plan,days in [({},30),('no',30),('aegis',True),('aegis',0),('aegis',3651)]:
            with self.assertRaises(ValueError):self.p.grant(TARGET,plan,days,UID)
    async def test_manager_api(self):
        # Legacy global staff may still review payments, but only configured owners grant plans.
        with patch("config.OWNER_IDS",[UID]):
            b=O(is_ready=lambda:True,nexus_initialized=True,premium=self.p,premium_manager=lambda u:u in (UID,TARGET),storage=O(enabled=True))
            h=make_handler(b,None,None,None,None,None)
            with self.assertRaises(PermissionError):await h('premium_grant',uid=TARGET,target=str(TARGET),plan='eternity',days=30)
            self.assertFalse((await h('premium_me',uid=TARGET))['active']);self.assertTrue((await h('premium_grant',uid=UID,target=str(TARGET),plan='eternity',days=30))['cloud_pending']);self.assertTrue((await h('premium_me',uid=TARGET))['active'])
            with self.assertRaises(PermissionError):await h('premium_lookup',uid=TARGET,target=str(UID))
    async def test_role_is_no_permission(self):
        import discord
        self.p.grant(TARGET,'ascendant',1,UID)
        class Role:
            id=555555555555555555;name='Nexus VIP';permissions=discord.Permissions.none();managed=False
            def __ge__(self,other):return False
        role=Role();m=O(id=TARGET,add_roles=AsyncMock(),remove_roles=AsyncMock(),roles=[role]);g=O(id=GID,me=O(guild_permissions=O(manage_roles=True),top_role=object()),channels=[],get_role=lambda _:None,create_role=AsyncMock(return_value=role),fetch_member=AsyncMock(return_value=m))
        await self.p.role(g,m);self.assertEqual(g.create_role.await_args.kwargs['permissions'].value,0);m.add_roles.assert_awaited_once();self.p.revoke(TARGET,UID);g.get_role=lambda _:role
        await self.p.reconcile(O(get_guild=lambda _:g));m.remove_roles.assert_awaited_once()
    async def test_role_denies_free(self):
        with self.assertRaises(PermissionError):await self.p.role(O(),O(id=TARGET))
    def test_web_language_and_csrf(self):
        with dashboard.app.test_client() as c:
            self.assertIn(b'Nexus Eternity',c.get('/premium').data);self.assertIn(b'Elevate your experience',c.get('/premium',headers={'Accept-Language':'en-US,en;q=0.9'}).data)
            self.assertEqual(c.get('/api/premium').status_code,401);self.assertEqual(c.get('/language/en?next=//evil.example').location,'/');r=c.get('/studio/banner/premium');self.assertEqual(r.status_code,200);self.assertTrue(r.data.startswith(b'GIF'));r.close()
            with patch.dict(dashboard._sessions,{'test':dict(profile={'id':str(UID)},csrf='ok',expires=time.monotonic()+60)}),patch.object(dashboard,'bridge',return_value={'active':True}) as br:
                with c.session_transaction() as s:s['sid']='test'
                payload=dict(action='grant',target=str(TARGET),plan='aegis',days=30)
                self.assertEqual(c.post('/api/premium',json=payload).status_code,403);br.assert_not_called();self.assertEqual(c.post('/api/premium',json=payload,headers={'X-CSRF-Token':'ok'}).status_code,200)

class DelegationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.patcher=patch('nexus_delegation.FILE',str(Path(self.tmp.name)/'ng_dashboard_access.json'));self.patcher.start();self.addCleanup(self.patcher.stop)
    def test_scope_and_exclusion(self):
        from nexus_delegation import access,change,discovery
        g=O(id=GID,owner_id=UID); m=O(id=TARGET,guild_permissions=O(administrator=False,manage_guild=False))
        self.assertIsNone(access(g,m)); change(GID,TARGET,'add',UID); self.assertEqual(access(g,m),'delegated'); self.assertEqual(discovery(TARGET)['admins'],[str(GID)])
        self.assertIsNone(access(O(id=GID+1,owner_id=UID),m));m.guild_permissions.administrator=True
        change(GID,TARGET,'exclude',UID);self.assertIsNone(access(g,m));change(GID,TARGET,'restore',UID);self.assertEqual(access(g,m),'admin')
        with self.assertRaises(ValueError):change(GID,UID,'exclude',UID)
        self.assertEqual(table_for('ng_dashboard_access.json'),'ng_config')
    async def test_only_owner_can_delegate(self):
        from nexus_delegation import change
        member=O(id=TARGET,bot=False,guild_permissions=O(administrator=True,manage_guild=True))
        owner=O(id=UID,guild_permissions=O(administrator=True,manage_guild=True)); g=O(id=GID,owner_id=UID,fetch_member=AsyncMock(side_effect=lambda uid:owner if uid==UID else member))
        b=O(is_ready=lambda:True,nexus_initialized=True,get_guild=lambda _:g,storage=O(enabled=False));h=make_handler(b,None,None,None,None,None)
        with self.assertRaises(PermissionError):await h('access_change',gid=GID,uid=TARGET,payload={'action':'add','target':str(TARGET)})
        d=await h('access_change',gid=GID,uid=UID,payload={'action':'add','target':str(TARGET)});self.assertEqual(d['admins'],[str(TARGET)])
        self.assertEqual((await h('access_list',gid=GID,uid=UID))['admins'],[str(TARGET)])
    async def test_delegated_cannot_modify_security(self):
        from nexus_delegation import change
        change(GID,TARGET,'add',UID);member=O(id=TARGET,guild_permissions=O(administrator=False,manage_guild=False));g=O(id=GID,owner_id=UID,fetch_member=AsyncMock(return_value=member),text_channels=[],me=None,name='Test',icon=None,member_count=1)
        b=O(is_ready=lambda:True,nexus_initialized=True,get_guild=lambda _:g,storage=O(enabled=False));cfg={GID:{}}
        h=make_handler(b,lambda _:cfg[GID],lambda:cfg,Path(self.tmp.name)/'cfg.json',lambda _:None,None)
        self.assertEqual((await h('guild',gid=GID,uid=TARGET))['access_level'],'delegated')
        with self.assertRaises(PermissionError):await h('save',gid=GID,uid=TARGET,patch={'captcha':True})
        with self.assertRaises(PermissionError):await h('moderation_history',gid=GID,uid=TARGET)
        with self.assertRaises(PermissionError):await h('embed_publish',gid=GID,uid=TARGET,payload={})
        self.assertTrue((await h('save',gid=GID,uid=TARGET,patch={'welcome_message':'Hello {user}'}))['saved'])
    def test_api_csrf(self):
        with dashboard.app.test_client() as c,patch.dict(dashboard._sessions,{'test':dict(profile={'id':str(UID)},csrf='ok',expires=time.monotonic()+60)}),patch.object(dashboard,'bridge',return_value={'admins':[]}) as br:
            with c.session_transaction() as s:s['sid']='test'
            url='/api/access/'+str(GID);payload={'action':'add','target':str(TARGET)}
            self.assertEqual(c.post(url,json=payload).status_code,403);br.assert_not_called();self.assertEqual(c.post(url,json=payload,headers={'X-CSRF-Token':'ok'}).status_code,200)
    async def test_premium_status_public(self):
        from nexus_ui import NexusTree
        from nexus_privacy import public_command,private_info
        self.assertTrue(public_command('ajustes premium estado'));self.assertFalse(private_info('ajustes premium estado'))
        self.assertTrue(public_command('premium estado'));self.assertFalse(private_info('premium estado'))
        i=O(client=O(nexus_initialized=True,brand_emojis=[]),guild=O(id=GID,owner_id=UID),user=O(id=TARGET,guild_permissions=O(administrator=False)),command=O(name='estado',qualified_name='ajustes premium estado'),response=O(send_message=AsyncMock()))
        self.assertTrue(await NexusTree.check_and_acknowledge(None,i))
