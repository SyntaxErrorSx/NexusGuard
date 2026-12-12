import unittest
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch, MagicMock
import tempfile
from pathlib import Path
import discord
from nexus_control_center import manage, exempt, security_allowed, save_global, global_incident
from nexus_audit_logs import effective
from nexus_translation import allowed, local_text, lookup

UID=123456789012345678; OTHER=UID+1; ROLE=UID+2; CID=UID+3
class Control(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner=O(id=UID,guild_permissions=O(administrator=True),bot=False,roles=[])
        self.admin=O(id=OTHER,guild_permissions=O(administrator=True),bot=False,roles=[])
        self.role=O(id=ROLE,name='Trust',managed=False,is_default=lambda:False)
        self.channel=MagicMock(spec=discord.TextChannel);self.channel.id=CID;self.channel.name='bitacora';self.channel.members=[];self.channel.permissions_for.return_value=O(view_channel=True,send_messages=True,embed_links=True,attach_files=True)
        self.guild=O(id=UID+10,name='Test',owner_id=UID,roles=[self.role],text_channels=[self.channel],get_channel=lambda n:self.channel if n==CID else None,get_role=lambda n:self.role if n==ROLE else None,fetch_member=AsyncMock(return_value=self.admin),me=O(id=UID+15),chunked=True,members=[self.owner])
        self.channel.guild=self.guild
        self.cfg={'other':42};self.saved=MagicMock();self.bot=O()
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.patch=patch('nexus_control_center.GLOBAL_FILE',str(Path(self.temp.name)/'owner.json'));self.patch.start();self.addCleanup(self.patch.stop)
        self.owners=patch('nexus_control_center.OWNER_IDS',[UID]);self.owners.start();self.addCleanup(self.owners.stop)
        self.private=patch('nexus_control_center.staff_channel',return_value=True);self.private.start();self.addCleanup(self.private.stop)
    async def run_op(self,p,actor=None):return await manage(self.bot,self.guild,actor or self.owner,self.cfg,p,self.saved)
    async def test_audit_switch_and_categories(self):
        d=await self.run_op({'action':'audit','enabled':True,'categories':['staff','edit'],'channel':str(CID)})
        self.assertTrue(d['enabled']);self.assertEqual(effective(self.cfg,'staff'),CID);self.assertIsNone(effective(self.cfg,'voice'))
        d=await self.run_op({'action':'audit','enabled':False,'categories':['staff'],'channel':str(CID)})
        self.assertFalse(d['enabled']);self.assertIsNone(effective(self.cfg,'staff'));self.assertEqual(d['log_channel'],str(CID));self.assertEqual(self.cfg['other'],42)
    async def test_private_autocreate(self):
        with patch('nexus_control_center.private_channel',new=AsyncMock(return_value=self.channel)) as create:
            await self.run_op({'action':'audit','enabled':True,'categories':['staff'],'channel':''})
            create.assert_awaited_once();self.assertEqual(self.cfg['audit_log_staff'],CID)
    async def test_notice_add_remove(self):
        await self.run_op({'action':'notice','channel':str(CID)});self.assertEqual(self.cfg['control_notice_channel'],CID)
        await self.run_op({'action':'notice','channel':''});self.assertIsNone(self.cfg['control_notice_channel'])
    async def test_whitelist_scope(self):
        await self.run_op({'action':'whitelist','kind':'roles','id':str(ROLE),'add':True})
        self.admin.roles=[self.role];self.assertTrue(exempt(self.admin,self.cfg));self.assertFalse(exempt(self.admin,{}))
        await self.run_op({'action':'whitelist','kind':'roles','id':str(ROLE),'add':False});self.assertFalse(exempt(self.admin,self.cfg))
    async def test_trust_policy(self):
        self.assertTrue(security_allowed(self.admin,self.guild,self.cfg));await self.run_op({'action':'trust_only','enabled':True});self.assertFalse(security_allowed(self.admin,self.guild,self.cfg))
        await self.run_op({'action':'trust','kind':'users','id':str(OTHER),'add':True});self.assertTrue(security_allowed(self.admin,self.guild,self.cfg))
        self.admin.guild_permissions.administrator=False;self.assertFalse(security_allowed(self.admin,self.guild,self.cfg));self.assertTrue(security_allowed(self.owner,self.guild,self.cfg))
    async def test_owner_only_mutations(self):
        with self.assertRaises(PermissionError):await self.run_op({'action':'language','lang':'en','mode':'soft'},self.admin)
        with self.assertRaises(PermissionError):await self.run_op({'action':'global_log','channel':str(CID)},self.admin)
        self.saved.assert_not_called()
    async def test_language_and_join(self):
        d=await self.run_op({'action':'language','lang':'pt','mode':'soft'});self.assertEqual((d['lang'],d['translation']),('pt','soft'))
        with self.assertRaises(ValueError):await self.run_op({'action':'language','lang':'invalid','mode':'soft'})
        self.assertFalse(d['invite']);d=await self.run_op({'action':'join','invite':True,'mode':'text'});self.assertTrue(d['invite']);self.assertEqual(d['join_mode'],'text')
    async def test_save_failure_rolls_back(self):
        self.saved.side_effect=OSError('disk')
        with self.assertRaises(OSError):await self.run_op({'action':'language','lang':'en','mode':'soft'})
        self.assertEqual(self.cfg,{'other':42})
    async def test_global_destination_shared_owner_only(self):
        d=save_global(self.guild,self.owner,self.channel);self.assertEqual(d['channel_id'],str(CID))
        self.channel.members=[self.admin]
        self.assertEqual(save_global(self.guild,self.owner,self.channel)['channel_id'],str(CID))
        self.channel.permissions_for.return_value.send_messages=False
        with self.assertRaises(ValueError):save_global(self.guild,self.owner,self.channel)
        with self.assertRaises(PermissionError):save_global(self.guild,self.admin,None)
    async def test_global_incident_confirmed_and_unknown(self):
        self.channel.send=AsyncMock();self.guild.get_member=lambda n:self.owner if n==UID else None;self.bot.get_guild=lambda n:self.guild
        save_global(self.guild,self.owner,self.channel)
        await global_incident(self.bot,self.guild,'AntiNuke',self.admin,3,'Baneo confirmado por Discord.','Bloqueo coordinado')
        self.channel.send.assert_awaited_once();d={f.name:f.value for f in self.channel.send.call_args.kwargs['embed'].fields};self.assertEqual(d['Sanciones confirmadas'],'1');self.assertIn('No confirmado',d['Agregado por'])
        self.channel.members=[self.admin];await global_incident(self.bot,self.guild,'AntiRaid',None,5,'Bloqueo activo','Sin sanción individual');self.assertEqual(self.channel.send.await_count,2)
    def test_translation_allowlist(self):
        self.assertTrue(allowed('Bitácora'));self.assertFalse(allowed('token=not-a-real-token'));self.assertFalse(allowed('Texto privado arbitrario qzx123'))
        self.assertEqual(local_text('en','Bitácora'),'Audit journal');self.assertEqual(local_text('pt','Bitácora'),'Registro')
        with patch('nexus_translation.remote') as remote:
            self.assertEqual(lookup('en','Texto privado arbitrario qzx123'),'Texto privado arbitrario qzx123');remote.assert_not_called()
