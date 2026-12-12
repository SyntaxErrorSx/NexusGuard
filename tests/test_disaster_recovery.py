import asyncio, base64, io, os, tempfile, unittest, zipfile
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import discord
import nexus_disaster_recovery as r
from nexus_storage import table_for

class Role:
    def __init__(self,id,position=1):
        self.id=id;self.position=position;self.managed=False;self.permissions=discord.Permissions.none();self.edit=AsyncMock(return_value=self)
    def __lt__(self,other):return self.position<other.position
    def __ge__(self,other):return self.position>=other.position

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();old=os.getcwd();os.chdir(self.tmp.name);self.addCleanup(self.tmp.cleanup);self.addCleanup(os.chdir,old)
        self.everyone=Role(1,0);self.role=Role(2,1);self.top=Role(99,10)
        self.member=O(id=3,bot=False,top_role=self.everyone,roles=[self.everyone],add_roles=AsyncMock())
        self.channel=O(id=4,type=discord.ChannelType.text,edit=AsyncMock());self.channel.edit.return_value=self.channel
        self.bot=O(v12_get_cfg=lambda _: {},disaster_interrupt=set())
        self.g=O(id=1,owner_id=7,me=O(top_role=self.top,guild_permissions=discord.Permissions.all()),get_role=lambda x:{1:self.everyone,2:self.role}.get(x),get_channel=lambda x:self.channel if x==4 else None,get_member=lambda x:self.member if x==3 else None,edit_role_positions=AsyncMock(return_value=[self.role]),create_role=AsyncMock(),create_text_channel=AsyncMock())
        self.data={'guild_id':'1','created':'2026-11-27T00:00:00+00:00','roles':[{'id':'1','position':0,'permissions':'1024','name':'@everyone','color':0},{'id':'2','position':1,'permissions':'2048','name':'Member','color':0}],'channels':[{'id':'4','name':'private','type':'text','position':0,'category_id':None,'overwrites':[{'id':'1','kind':'role','allow':'0','deny':'1024'},{'id':'2','kind':'role','allow':'1024','deny':'0'}]}],'members':{'3':['2']}}
    async def test_existing_permissions_and_roles(self):
        r.store(1,self.data);await self.run_restore();self.everyone.edit.assert_awaited_once();self.role.edit.assert_awaited_once();self.channel.edit.assert_awaited_once();self.member.add_roles.assert_awaited_once();ow=self.channel.edit.call_args.kwargs['overwrites'];self.assertIs(ow[self.everyone].view_channel,False);self.assertIs(ow[self.role].view_channel,True);self.assertEqual(r.restore_state(self.bot,self.g)['status'],'done');self.g.create_text_channel.assert_not_awaited()
    async def run_restore(self):
        r.start_restore(self.bot,self.g,O(id=7),self.data['created'],'1');await self.bot.v142_restore_tasks[1]
    async def test_missing_overwrite_never_opens_channel(self):
        self.data['channels'][0]['overwrites'].append({'id':'9','kind':'role','allow':'1024','deny':'0'});r.store(1,self.data);await self.run_restore();self.channel.edit.assert_not_awaited();self.assertEqual(r.restore_state(self.bot,self.g)['status'],'partial')
    async def test_owner_and_raid_guard(self):
        r.store(1,self.data)
        with self.assertRaises(PermissionError):r.start_restore(self.bot,self.g,O(id=6),self.data['created'],'1')
        with self.assertRaises(ValueError):r.start_restore(self.bot,self.g,O(id=7),self.data['created'],'2')
        self.bot.v12_get_cfg=lambda _: {'raid_mode':True}
        with self.assertRaises(ValueError):r.start_restore(self.bot,self.g,O(id=7),self.data['created'],'1')
    async def test_interrupt(self):
        r.store(1,self.data);r.start_restore(self.bot,self.g,O(id=7),self.data['created'],'1');r.interrupt(self.bot,1);await self.bot.v142_restore_tasks[1];self.role.edit.assert_not_awaited();self.assertEqual(r.restore_state(self.bot,self.g)['status'],'interrupted')
    def test_zip_archive_and_safe_paths(self):
        self.data['messages']=[{'author':'A','content':'hola','attachments':[{'name':'../../evil.txt','data':base64.b64encode(b'abc').decode()}]}]
        z=zipfile.ZipFile(io.BytesIO(base64.b64decode(r.archive_zip(self.data))));self.assertIsNone(z.testzip());self.assertIn('messages.txt',z.namelist());self.assertTrue(all('..' not in n.split('/') for n in z.namelist()));self.assertIn(b'hola',z.read('messages.txt'));self.assertEqual(z.read(next(n for n in z.namelist() if n.startswith('attachments/'))),b'abc')
    def test_retention_and_scope(self):
        for i in range(7):r.store(1,dict(self.data,created=str(i)))
        self.assertEqual(len(r.snapshots(1)),5);self.assertFalse(r.snapshots(2));self.assertEqual(table_for('backup_history_1.json'),'ng_backups');self.assertEqual(table_for('backup_settings_1.json'),'ng_backups')
    def test_preview(self):
        p=r.preview(self.g,self.data);self.assertEqual(p['roles_existing'],2);self.assertEqual(p['channels_existing'],1);self.assertEqual(p['members'],1)
    def test_no_snapshot_during_raid(self):
        self.bot.v12_get_cfg=lambda _: {'raid_mode':True}
        with self.assertRaises(ValueError):r.start_capture(self.bot,self.g,True)
    def test_pre_raid_snapshot(self):
        with patch('nexus_v12.rank',return_value=3),patch('nexus_disaster_recovery.snapshot',return_value=dict(self.data,warnings=[])):
            r.pre_raid(self.bot,self.g)
        self.assertEqual(len(r.snapshots(1)),1);self.assertIn('previa',r.snapshots(1)[0]['warnings'][0])

if __name__=='__main__':unittest.main()
