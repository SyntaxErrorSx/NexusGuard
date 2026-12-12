import tempfile,unittest,time
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
from nexus_premium import Premium
import nexus_premium_features as f
from nexus_storage import table_for
UID=123456789012345678;GID=223456789012345678;STAFF=323456789012345678
class Features(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=patch.object(f,'FILE',str(Path(self.tmp.name)/'features.json'));p.start();self.addCleanup(p.stop)
  import asyncio
  self.p=Premium(Path(self.tmp.name)/'accounts.json');self.p.feature_lock=asyncio.Lock();self.b=O(premium=self.p);self.g=O(id=GID,owner_id=UID,me=O(edit=AsyncMock()),name='Test');self.m=O(id=UID)
 async def test_quota_and_scope(self):
  self.p.grant(UID,'aegis',30,STAFF)
  self.assertEqual(f.limits(self.b,self.g),(0,0,0))
  with self.assertRaises(PermissionError):await f.manage(self.b,self.g,O(id=STAFF),{'action':'link'})
  await f.manage(self.b,self.g,self.m,{'action':'link'})
  for n in range(1):await f.manage(self.b,self.g,self.m,{'action':'add','kind':'replies','trigger':str(n),'body':'hello'})
  with self.assertRaises(ValueError):await f.manage(self.b,self.g,self.m,{'action':'add','kind':'replies','trigger':'overflow','body':'hello'})
  self.p.revoke(UID,STAFF);self.assertEqual(f.limits(self.b,self.g),(0,0,0));self.assertEqual(len(f.record(GID)['replies']),1)
 async def test_brand(self):
  self.p.grant(UID,'ascendant',30,STAFF);self.p.link(UID,GID)
  await f.manage(self.b,self.g,self.m,{'action':'brand','field':'nick','value':'My Bot'})
  self.g.me.edit.assert_awaited_once_with(nick='My Bot',reason='Nexus Premium guild branding')
  with self.assertRaises(PermissionError):await f.manage(self.b,self.g,self.m,{'action':'brand','field':'bio','value':'bio'})
  f.grant_annual(GID,'branding',STAFF);await f.manage(self.b,self.g,self.m,{'action':'brand','field':'bio','value':'bio'})
  self.assertEqual(table_for('ng_premium_features.json'),'ng_config')
 async def test_annual(self):
  f.grant_annual(GID,'private_bot',STAFF);self.assertEqual(f.limits(self.b,self.g),(100,100,5));self.assertTrue(f.status(self.b,self.g)['can_brand'])
  with patch.object(f.time,'time',return_value=time.time()+366*86400):self.assertEqual(f.limits(self.b,self.g),(0,0,0))
 async def test_response_no_mentions_and_expiry(self):
  self.p.grant(UID,'eternity',30,STAFF);self.p.link(UID,GID);await f.manage(self.b,self.g,self.m,{'action':'add','kind':'replies','trigger':'hello','body':'@everyone'});msg=O(guild=self.g,content='HELLO',channel=O(send=AsyncMock()));f._reply_last.clear();await f.reply(self.b,msg);msg.channel.send.assert_awaited_once();self.assertFalse(msg.channel.send.await_args.kwargs['allowed_mentions'].everyone);self.p.revoke(UID,STAFF);f._reply_last.clear();await f.reply(self.b,msg);msg.channel.send.assert_awaited_once()
 async def test_auto_role(self):
  self.p.grant(UID,'eternity',30,STAFF);g=O(fetch_member=AsyncMock(return_value=self.m));self.b.get_guild=lambda _:g;self.p.role=AsyncMock();self.assertEqual(await f.auto_vip(self.b,UID,GID),'assigned');self.p.role.assert_awaited_once_with(g,self.m)
 def test_image_reject(self):
  with self.assertRaises(ValueError):f.image_bytes('aGVsbG8=')
 def test_annual_revoke_and_web(self):
  f.grant_annual(GID,'private_bot',STAFF);f.revoke_annual(GID,STAFF);self.assertIsNone(f.annual(GID))
  import dashboard
  with dashboard.app.test_client() as c:
   r=c.get('/premium');self.assertEqual(r.status_code,200);self.assertIn(b'99.99',r.data);self.assertIn(b'149.99',r.data);self.assertIn(b'data-plan-buy="eternity"',r.data)
   self.assertEqual(c.get('/api/premium-features/'+str(GID)).status_code,401)
   with patch.dict(dashboard._sessions,{'test':dict(profile={'id':str(UID)},csrf='ok',expires=time.monotonic()+60)}),patch.object(dashboard,'bridge',return_value={}) as br:
    with c.session_transaction() as s:s['sid']='test'
    self.assertEqual(c.post('/api/premium-features/'+str(GID),json={'action':'link'}).status_code,403);br.assert_not_called()
    self.assertEqual(c.post('/api/premium-features/'+str(GID),json={'action':'link'},headers={'X-CSRF-Token':'ok'}).status_code,200)
