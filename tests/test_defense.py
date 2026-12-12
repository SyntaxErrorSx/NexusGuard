"""Regression checks for the defense service (Discord actions are simulated)."""
import asyncio
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
import discord
from nexus_defense import Defense, effective, validate_patch, permission_change

class Target:
    def __init__(self,id,kind=discord.Role):self.id=id;self.type=kind

class Channel:
    def __init__(self,id,public=True,send=None,kind='text'):
        self.id=id;self.name=f'channel-{id}';self.public=public;self.type=O(name=kind);self.ow=discord.PermissionOverwrite(send_messages=send,attach_files=True,view_channel=None if public else False)
        self.extra={};self.set_permissions=AsyncMock(side_effect=self.update)
    @property
    def overwrites(self):return dict(self.extra)
    def permissions_for(self,role):return O(view_channel=self.public,send_messages=True,send_messages_in_threads=True,add_reactions=True)
    def overwrites_for(self,role):return discord.PermissionOverwrite(**dict(self.ow if role.id==101 else self.extra.get(role,discord.PermissionOverwrite())))
    async def update(self,role,overwrite=None,**kw):
        if role.id==101:self.ow=overwrite or discord.PermissionOverwrite()
        elif overwrite is None:self.extra.pop(role,None)
        else:self.extra[role]=overwrite

class DefenseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.configs={101:{},102:{}};self.owner=O(id=10,guild_permissions=O(administrator=True));self.admin=O(id=11,guild_permissions=O(administrator=True));self.user=O(id=12,guild_permissions=O(administrator=False),bot=False)
        self.me=O(id=99,top_role=10,guild_permissions=O(manage_roles=True,view_audit_log=True,ban_members=True,administrator=True));self.bot=O(user=self.me,nexus_initialized=True,storage=O(enabled=False))
        self.ch=[Channel(10101),Channel(10102,False),Channel(10103,True,True),Channel(10104,True,False)]
        self.guild=O(id=101,name='Test',owner_id=10,default_role=O(id=101),text_channels=self.ch,me=self.me,icon=None,get_channel=lambda id:next((c for c in self.ch if c.id==id),None),get_member=lambda id:self.user if id==12 else None,ban=AsyncMock())
        self.guild2=O(id=102,name='Other',owner_id=20,default_role=O(id=102),text_channels=[],me=self.me,icon=None,get_channel=lambda id:None,get_member=lambda id:self.user if id==12 else None,ban=AsyncMock())
        self.role=Target(50);self.individual=Target(51,discord.User);self.guild.get_role=lambda id:self.role if id==50 else None;self.guild.get_member=lambda id:self.user if id==12 else self.individual if id==51 else None;self.legacy={};self.persist=AsyncMock(return_value=True);self.defense=Defense(self.bot,self.configs.__getitem__,lambda:self.configs,Path(self.tmp.name)/'guild_configs.json',lambda gid:None,lambda:self.legacy,lambda:None,lambda g:None,AsyncMock(),self.persist)
        self.defense.record_event=lambda *a,**kw:None
        self.premium=patch('nexus_defense.entitlement',return_value=False);self.entitled=self.premium.start();self.addCleanup(self.premium.stop)
    def test_validate(self):
        for p in [{'raid_joins':1},{'raid_seconds':101},{'nuke_response':'bad'},{'nuke_enabled':1},{'raid_limit':501},{'other':True}]:
            with self.assertRaises(ValueError):validate_patch(p)
        self.assertEqual(validate_patch({'raid_limit':0}),{'raid_limit':0})
    def test_expiry(self):
        p={'raid_premium':True,'raid_joins':20,'nuke_premium':True,'nuke_response':'ban','nuke_allow':['123456789012345678']}
        self.assertEqual(effective(p,True)['raid_joins'],20);self.assertEqual(effective(p,False)['raid_joins'],5);self.assertEqual(effective(p,False)['nuke_allow'],[])
    def test_access(self):
        with self.assertRaises(PermissionError):self.defense.change(self.guild,self.user,{'nuke_enabled':False})
        with self.assertRaises(PermissionError):self.defense.change(self.guild,self.owner,{'raid_premium':True})
        self.entitled.return_value=True
        with self.assertRaises(PermissionError):self.defense.change(self.guild,self.admin,{'raid_premium':True})
        self.defense.change(self.guild,self.admin,{'nuke_enabled':False});self.assertFalse(self.configs[101]['nuke_enabled']);self.assertNotIn('nuke_enabled',self.configs[102])
    async def test_lock_restore(self):
        await self.defense.raid(self.guild,True)
        self.assertTrue(self.configs[101]['raid_mode']);self.assertEqual(len(self.configs[101]['raid_defense_backup']),4)
        self.assertIs(self.ch[0].ow.send_messages,False);self.assertIs(self.ch[0].ow.attach_files,True);self.assertFalse(self.ch[1].ow.send_messages);self.assertFalse(self.ch[1].ow.view_channel);self.assertFalse(self.ch[3].ow.send_messages_in_threads)
        await self.defense.raid(self.guild,False)
        self.assertFalse(self.configs[101]['raid_mode']);self.assertIsNone(self.ch[0].ow.send_messages);self.assertIs(self.ch[2].ow.send_messages,True);self.assertIs(self.ch[0].ow.attach_files,True);self.assertFalse(self.ch[3].ow.send_messages)
    async def test_cloud_failure(self):
        self.bot.storage=O(enabled=True,ready=True);self.persist.return_value=False
        with self.assertRaises(ValueError):await self.defense.raid(self.guild,True)
        self.ch[0].set_permissions.assert_not_awaited();self.assertFalse(self.configs[101]['raid_mode']);self.assertNotIn('raid_defense_backup',self.configs[101])
    async def test_cloud_backup_before_changes(self):
        self.bot.storage=O(enabled=True,ready=True)
        async def confirm():
            self.ch[0].set_permissions.assert_not_awaited();self.assertEqual(len(self.configs[101]['raid_defense_backup']),4);return True
        self.persist.side_effect=confirm;await self.defense.raid(self.guild,True);self.persist.assert_awaited_once()
    async def test_premium_cap(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,raid_limit=1,raid_exclude=[str(self.ch[0].id)])
        await self.defense.raid(self.guild,True);self.ch[0].set_permissions.assert_not_awaited();self.assertEqual(len(self.configs[101]['raid_defense_backup']),1);self.assertIs(self.ch[1].ow.send_messages,False)
    async def test_legacy_no_backup(self):
        self.configs[101]['raid_mode']=True
        with self.assertRaises(ValueError):await self.defense.raid(self.guild,False)
        self.ch[0].set_permissions.assert_not_awaited();self.assertTrue(self.defense.snapshot(self.guild)['legacy_reset']);self.defense.clear_legacy(self.guild,self.owner);self.assertFalse(self.configs[101]['raid_mode'])
    async def test_failed_restore_keeps_backup(self):
        await self.defense.raid(self.guild,True)
        class FakeHttp(discord.HTTPException):
            def __init__(self):Exception.__init__(self,'denied')
        self.ch[0].set_permissions.side_effect=FakeHttp()
        await self.defense.raid(self.guild,False);self.assertTrue(self.configs[101]['raid_mode']);self.assertIn(str(self.ch[0].id),self.configs[101]['raid_defense_backup'])
    async def test_private_role_member_and_thread_restore(self):
        ch=self.ch[1];ch.extra[self.role]=discord.PermissionOverwrite(view_channel=True,send_messages=True,send_messages_in_threads=True,manage_messages=True);ch.extra[self.individual]=discord.PermissionOverwrite(send_messages=True)
        await self.defense.raid(self.guild,True)
        self.assertFalse(ch.ow.view_channel);self.assertFalse(ch.extra[self.role].send_messages);self.assertFalse(ch.extra[self.role].send_messages_in_threads);self.assertFalse(ch.extra[self.individual].send_messages);self.assertTrue(ch.extra[self.role].view_channel);self.assertTrue(ch.extra[self.role].manage_messages)
        await self.defense.raid(self.guild,True)
        await self.defense.raid(self.guild,False)
        self.assertTrue(ch.extra[self.role].send_messages);self.assertTrue(ch.extra[self.role].send_messages_in_threads);self.assertTrue(ch.extra[self.individual].send_messages);self.assertFalse(ch.ow.view_channel);self.assertIsNone(ch.ow.send_messages)
    async def test_voice_and_forum(self):
        voice=Channel(10105,kind='voice');forum=Channel(10106,kind='forum');self.ch.extend([voice,forum]);await self.defense.raid(self.guild,True)
        self.assertFalse(voice.ow.connect);self.assertFalse(voice.ow.speak);self.assertFalse(forum.ow.send_messages);self.assertFalse(forum.ow.send_messages_in_threads)
        await self.defense.raid(self.guild,False);self.assertIsNone(voice.ow.connect);self.assertIsNone(forum.ow.send_messages)
    async def test_manual_edits_preserved(self):
        await self.defense.raid(self.guild,True);self.ch[0].ow.send_messages=True;self.ch[0].ow.attach_files=False
        await self.defense.raid(self.guild,False);self.assertTrue(self.ch[0].ow.send_messages);self.assertFalse(self.ch[0].ow.attach_files);self.assertIsNone(self.ch[0].ow.send_messages_in_threads)
    async def test_restore_old_scalar_backup(self):
        self.configs[101].update(raid_mode=True,raid_defense_backup={str(self.ch[0].id):None});self.ch[0].ow.send_messages=False
        with self.assertRaises(ValueError):await self.defense.raid(self.guild,True)
        await self.defense.raid(self.guild,False);self.assertIsNone(self.ch[0].ow.send_messages);self.assertFalse(self.configs[101]['raid_mode'])
    async def test_new_channel_while_active(self):
        await self.defense.raid(self.guild,True);new=Channel(10105,False);new.guild=self.guild;self.ch.append(new)
        await self.defense.channel_created(new);await self.defense.jobs[101];self.assertFalse(new.ow.send_messages)
        await self.defense.raid(self.guild,False);self.assertIsNone(new.ow.send_messages)
    async def test_multiple_new_channels_while_active(self):
        await self.defense.raid(self.guild,True)
        new=[Channel(10105,False),Channel(10106,False)]
        for ch in new:ch.guild=self.guild;self.ch.append(ch)
        await asyncio.gather(*(self.defense.channel_created(ch) for ch in new))
        if 101 in self.defense.jobs:await self.defense.jobs[101]
        for ch in new:self.assertFalse(ch.ow.send_messages)
    async def test_partial_restore_prevents_relock(self):
        await self.defense.raid(self.guild,True)
        class FakeHttp(discord.HTTPException):
            def __init__(self):Exception.__init__(self,'denied')
        self.ch[0].set_permissions.side_effect=FakeHttp()
        await self.defense.raid(self.guild,False)
        self.assertTrue(self.configs[101]['raid_restore_pending'])
        with self.assertRaises(ValueError):await self.defense.raid(self.guild,True)
        new=Channel(10105,False);new.guild=self.guild;self.ch.append(new)
        await self.defense.channel_created(new);new.set_permissions.assert_not_awaited()
        self.ch[0].set_permissions.side_effect=self.ch[0].update
        await self.defense.raid(self.guild,False);self.assertFalse(self.configs[101]['raid_mode']);self.assertNotIn('raid_restore_pending',self.configs[101])
    async def test_bot_access_preserved(self):
        bot=Target(99,discord.User);bot.guild_permissions=O(administrator=False,manage_roles=True,view_audit_log=True);self.guild.me=bot
        await self.defense.raid(self.guild,True);self.assertTrue(self.ch[0].extra[bot].send_messages);self.assertNotIn(bot,self.ch[1].extra)
        await self.defense.raid(self.guild,False);self.assertNotIn(bot,self.ch[0].extra)
    async def test_excluded_private_untouched(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,raid_exclude=[str(self.ch[1].id)])
        await self.defense.raid(self.guild,True);self.ch[1].set_permissions.assert_not_awaited();await self.defense.raid(self.guild,False);self.ch[1].set_permissions.assert_not_awaited()
    async def test_threshold_and_guild_isolation(self):
        self.entitled.return_value=True
        for g in (101,102):self.configs[g].update(nuke_premium=True,nuke_actions=3,nuke_response='ban')
        self.user.top_role=2;self.user.roles=[]
        def entry(g,id,actor=None,seconds=0):return O(guild=g,user=actor or self.user,user_id=(actor or self.user).id,id=id,action=O(name='channel_create'),created_at=datetime.now(timezone.utc)-timedelta(seconds=seconds))
        await self.defense.on_audit(entry(self.guild,1));await self.defense.on_audit(entry(self.guild2,2));await self.defense.on_audit(entry(self.guild,1));await self.defense.on_audit(entry(self.guild,3));self.guild.ban.assert_not_awaited();self.guild2.ban.assert_not_awaited()
        await self.defense.on_audit(entry(self.guild,4,self.owner));self.guild.ban.assert_not_awaited();await self.defense.on_audit(entry(self.guild,5));self.guild.ban.assert_awaited_once();self.guild2.ban.assert_not_awaited()
    async def test_disable_nuke(self):
        self.configs[101]['nuke_enabled']=False
        for n in range(4):await self.defense.on_audit(O(guild=self.guild,user=self.user,user_id=self.user.id,id=n,action=O(name='channel_create'),created_at=datetime.now(timezone.utc)))
        self.guild.ban.assert_not_awaited();self.assertFalse(self.defense.actions)
    async def test_auto_detection(self):
        member=O(guild=self.guild,bot=False)
        self.configs[101]['raid_auto']=False
        for _ in range(8):self.assertFalse(await self.defense.joined(member))
        self.configs[101]['raid_auto']=True
        for _ in range(4):self.assertFalse(await self.defense.joined(member))
        self.assertTrue(await self.defense.joined(member));await self.defense.jobs[101];self.assertTrue(self.configs[101]['raid_mode'])
    def audit_entry(self,n,action='channel_delete',actor=None,guild=None,age=0):
        actor=actor or self.user
        return O(guild=guild or self.guild,user=actor,user_id=actor.id,id=n,action=O(name=action),target=O(id=1000+n),created_at=datetime.now(timezone.utc)-timedelta(seconds=age))
    async def finish_attack(self):
        task=self.defense.jobs.get(101)
        if task:await task
        await asyncio.sleep(0)
    async def test_deletion_independent_of_nuke_and_join_detection(self):
        self.configs[101].update(nuke_enabled=False,raid_auto=False)
        with patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(2):await self.defense.on_audit(self.audit_entry(i))
            self.assertNotIn(101,self.defense.jobs)
            await self.defense.on_audit(self.audit_entry(2));await self.finish_attack()
            self.assertTrue(self.configs[101]['raid_mode']);self.assertFalse(self.ch[1].ow.send_messages)
            self.assertFalse(self.ch[1].ow.view_channel);self.guild.ban.assert_not_awaited();notify.assert_awaited_once()
            await self.defense.raid(self.guild,False);self.assertIsNone(self.ch[1].ow.send_messages);self.assertFalse(self.ch[1].ow.view_channel)
    async def test_nuke_cascade_only_one_lock_and_sanction(self):
        self.entitled.return_value=True;self.configs[101].update(nuke_premium=True,nuke_response='ban');self.user.top_role=2
        with patch.object(self.defense,'start',wraps=self.defense.start) as start,patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(3):await self.defense.on_audit(self.audit_entry(i))
            await self.finish_attack();start.assert_called_once();self.guild.ban.assert_awaited_once();notify.assert_awaited_once()
            self.assertTrue(self.configs[101]['raid_mode'])
    async def test_nuke_other_action_cascade(self):
        self.user.top_role=2;self.user.roles=[]
        for i in range(3):await self.defense.on_audit(self.audit_entry(i,'role_delete'))
        await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode'])
    async def test_both_switches_off_nuke_still_sanctions(self):
        self.entitled.return_value=True;self.configs[101].update(raid_delete_auto=False,nuke_lockdown=False,nuke_premium=True,nuke_response='ban');self.user.top_role=2
        for i in range(3):await self.defense.on_audit(self.audit_entry(i))
        await self.finish_attack();self.guild.ban.assert_awaited_once();self.assertFalse(self.configs[101].get('raid_mode',False))
    async def test_exempt_dedup_stale_and_isolation(self):
        self.configs[101].update(nuke_enabled=False);self.entitled.return_value=True
        trusted=O(id=123456789012345678,bot=False);self.configs[101].update(nuke_premium=True,nuke_allow=[str(trusted.id)])
        for i in range(3):
            await self.defense.on_audit(self.audit_entry(i,actor=self.owner))
            await self.defense.on_audit(self.audit_entry(10+i,actor=O(id=99,bot=True)))
            await self.defense.on_audit(self.audit_entry(20+i,actor=trusted))
        await self.defense.on_audit(self.audit_entry(30,age=20));e=self.audit_entry(31)
        for _ in range(3):await self.defense.on_audit(e)
        await self.defense.on_audit(self.audit_entry(31,guild=self.guild2));await self.defense.on_audit(self.audit_entry(32))
        self.assertNotIn(101,self.defense.jobs);self.assertNotIn(102,self.defense.jobs)
        await self.defense.on_audit(self.audit_entry(33));await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode']);self.assertFalse(self.configs[102].get('raid_mode',False))
    async def test_bot_and_missing_actor_id(self):
        self.configs[101]['nuke_enabled']=False
        with patch.object(self.defense,'_attack_notice',new_callable=AsyncMock):
            for i in range(3):
                e=self.audit_entry(i,actor=O(id=888,bot=True));e.user=None
                await self.defense.on_audit(e)
            await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode'])
    async def test_owner_alert_and_recovery_link(self):
        self.guild.owner=O(id=10);self.defense.audit_channel=lambda g:O(id=55)
        with patch('nexus_defense.deliver',new_callable=AsyncMock) as send:
            await self.defense._attack_notice(self.guild,self.user,self.audit_entry(1),3,'Solo alerta',None,'No iniciado',False)
            self.assertEqual(send.await_count,2)
            for call in send.await_args_list:
                embed=call.args[1];self.assertTrue(any('anterior al ataque' in f.value for f in embed.fields));self.assertTrue(call.kwargs['view'].children[0].url.endswith('/server/101#backups-v12'))
    async def test_failed_lock_does_not_block_sanction(self):
        self.entitled.return_value=True;self.configs[101].update(nuke_premium=True,nuke_response='ban');self.user.top_role=2
        self.guild.me.guild_permissions.manage_roles=False
        with patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(3):await self.defense.on_audit(self.audit_entry(i))
            await self.finish_attack();self.guild.ban.assert_awaited_once();self.assertFalse(self.configs[101].get('raid_mode',False));self.assertIn('No se pudo',notify.await_args.args[6])
    def test_new_switches_available_without_premium(self):
        self.defense.change(self.guild,self.admin,{'raid_delete_auto':False,'nuke_lockdown':False})
        self.assertFalse(self.defense.snapshot(self.guild)['settings']['raid_delete_auto']);self.assertFalse(self.defense.snapshot(self.guild)['settings']['nuke_lockdown'])
    async def test_attack_interrupts_recovery_before_lock(self):
        self.configs[101]['nuke_enabled']=False
        release=asyncio.Event();self.bot.disaster_interrupt=set()
        recovery=asyncio.create_task(release.wait());self.bot.v142_restore_tasks={101:recovery}
        for i in range(3):await self.defense.on_audit(self.audit_entry(i))
        self.assertIn(101,self.bot.disaster_interrupt)
        await asyncio.sleep(0);self.ch[0].set_permissions.assert_not_awaited()
        release.set();await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode'])
    async def test_bot_audit_still_runs_external_protection(self):
        self.configs[101]['nuke_enabled']=False
        actor=O(id=888,bot=True)
        self.defense.external.side_effect=RuntimeError('simulated external failure')
        for i in range(3):await self.defense.on_audit(self.audit_entry(i,actor=actor))
        await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode']);self.assertEqual(self.defense.external.await_count,3)
    async def test_pending_restore_not_overwritten(self):
        self.configs[101].update(raid_mode=True,raid_restore_pending=True,raid_defense_backup={'10101':{'targets':{}}},nuke_enabled=False)
        with patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(3):await self.defense.on_audit(self.audit_entry(i))
            await self.finish_attack();self.assertNotIn(101,self.defense.jobs);self.assertTrue(self.configs[101]['raid_restore_pending']);self.assertIn('restauración pendiente',notify.await_args.args[6]);self.ch[0].set_permissions.assert_not_awaited()
    def test_effective_permission_gate(self):
        self.assertFalse(effective({'raid_premium':True},False)['raid_permission_auto'])
        self.assertFalse(effective({},True)['raid_permission_auto'])
        self.assertTrue(effective({'raid_premium':True},True)['raid_permission_auto'])
        self.assertFalse(effective({'raid_premium':True,'raid_permission_auto':False},True)['raid_permission_auto'])
        with self.assertRaises(PermissionError):
            self.defense.change(self.guild,self.owner,{'raid_permission_auto':True})
        self.entitled.return_value=True
        with self.assertRaises(PermissionError):
            self.defense.change(self.guild,self.admin,{'raid_permission_auto':True})
        self.defense.change(self.guild,self.owner,{'raid_permission_auto':False})
        self.assertFalse(self.configs[101]['raid_permission_auto'])
    def test_permission_events(self):
        self.assertTrue(permission_change(self.audit_entry(0,'overwrite_update')))
        self.assertTrue(permission_change(self.audit_entry(1,'member_role_update')))
        entry=self.audit_entry(2,'role_update');entry.before=O(name='old');entry.after=O(name='new')
        self.assertFalse(permission_change(entry))
        entry.after.permissions=1;self.assertTrue(permission_change(entry))
        entry=self.audit_entry(3,'channel_update');entry.after=O(overwrites=[])
        self.assertTrue(permission_change(entry))
    async def test_free_no_permission_lock(self):
        self.configs[101].update(raid_premium=True,nuke_premium=True)
        for i in range(3):await self.defense.on_audit(self.audit_entry(i,'overwrite_update'))
        self.assertFalse(self.configs[101].get('raid_mode',False));self.assertNotIn(101,self.defense.jobs)
    async def test_premium_independent_permission_lock(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,nuke_enabled=False)
        with patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(3):await self.defense.on_audit(self.audit_entry(i,'overwrite_update'))
            await self.finish_attack();self.assertTrue(self.configs[101]['raid_mode']);notify.assert_awaited_once()
    async def test_permission_switch_off(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,raid_permission_auto=False,nuke_enabled=False)
        for i in range(3):await self.defense.on_audit(self.audit_entry(i,'overwrite_update'))
        self.assertNotIn(101,self.defense.jobs)
    async def test_expiry_discards_advanced_events(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,nuke_premium=True)
        for i in range(2):await self.defense.on_audit(self.audit_entry(i,'overwrite_update'))
        self.entitled.return_value=False
        await self.defense.on_audit(self.audit_entry(2,'role_create'))
        self.assertNotIn(101,self.defense.jobs)
        self.entitled.return_value=True
        await self.defense.on_audit(self.audit_entry(3,'overwrite_update'))
        self.assertNotIn(101,self.defense.jobs)
    async def test_both_modes_single_lock(self):
        self.entitled.return_value=True;self.configs[101].update(raid_premium=True,nuke_premium=True,nuke_response='ban');self.user.top_role=2
        with patch.object(self.defense,'start',wraps=self.defense.start) as start,patch.object(self.defense,'_attack_notice',new_callable=AsyncMock) as notify:
            for i in range(3):await self.defense.on_audit(self.audit_entry(i,'overwrite_update'))
            await self.finish_attack();start.assert_called_once();self.guild.ban.assert_awaited_once();notify.assert_awaited_once()
