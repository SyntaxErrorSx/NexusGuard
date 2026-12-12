import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import discord
from nexus_trap import configure, handle_message, warning_embed, detected_embed, links
from dashboard_fields import validate_patch

GID=123456789012345678

def fixture():
    p=O(administrator=False,manage_guild=False,ban_members=False,manage_messages=False,view_channel=True,read_message_history=True)
    member=O(id=10,bot=False,guild_permissions=p,top_role=1,display_avatar=O(url='https://example.com/avatar.png'),send=AsyncMock())
    actor=O(id=11,guild_permissions=O(administrator=True))
    guild=O(id=GID,name='Test',owner_id=11,me=O(top_role=10,guild_permissions=O(ban_members=True)),ban=AsyncMock())
    notice=O(id=100,author=O(id=12),pinned=True,embeds=[warning_embed()],pin=AsyncMock(),delete=AsyncMock())
    channel=O(id=GID+1,fetch_message=AsyncMock(return_value=notice),permissions_for=lambda _:p,send=AsyncMock(return_value=notice))
    guild.get_channel=lambda _:channel
    bot=O(user=O(id=12))
    message=O(guild=guild,author=member,channel=channel,id=101,webhook_id=None,type=discord.MessageType.default)
    return bot,guild,actor,member,channel,notice,message

class TrapTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from nexus_trap import _recent, _locks
        _recent.clear(); _locks.clear()
    async def test_bans_with_warning_and_notifies(self):
        bot,guild,actor,member,channel,notice,message=fixture()
        audit=AsyncMock()
        self.assertTrue(await handle_message(bot,message,{'trap_channel':channel.id,'trap_notice_id':notice.id},[],audit))
        guild.ban.assert_awaited_once(); member.send.assert_awaited_once(); audit.assert_awaited_once()
        self.assertEqual(guild.ban.call_args.kwargs['delete_message_seconds'],0)
        self.assertIn('DETECTED',member.send.call_args.kwargs['embed'].title)
        self.assertTrue(await handle_message(bot,message,{'trap_channel':channel.id,'trap_notice_id':notice.id},[],audit))
        guild.ban.assert_awaited_once(); member.send.assert_awaited_once()
    async def test_no_ban_without_warning_or_for_staff(self):
        bot,guild,actor,member,channel,notice,message=fixture(); cfg={'trap_channel':channel.id,'trap_notice_id':notice.id}
        notice.pinned=False
        self.assertFalse(await handle_message(bot,message,cfg,[]))
        notice.pinned=True;member.guild_permissions.administrator=True
        self.assertFalse(await handle_message(bot,message,cfg,[]))
        member.guild_permissions.administrator=False; message.id=99
        self.assertFalse(await handle_message(bot,message,cfg,[]))
        message.id=101; member.top_role=10
        self.assertFalse(await handle_message(bot,message,cfg,[]))
        guild.ban.assert_not_awaited()
    async def test_scope_and_dm_failure(self):
        bot,guild,actor,member,channel,notice,message=fixture(); cfg={'trap_channel':channel.id,'trap_notice_id':notice.id}
        self.assertFalse(await handle_message(bot,message,{},[]))
        self.assertFalse(await handle_message(bot,message,cfg,[member.id]))
        member.send.side_effect=discord.Forbidden(O(status=403,reason='Forbidden'),'DM disabled')
        self.assertTrue(await handle_message(bot,message,cfg,[]))
        guild.ban.assert_awaited_once()
    async def test_configure_pin_and_persist(self):
        bot,guild,actor,member,channel,notice,message=fixture();cfg={};invalidate=lambda _:None
        with tempfile.TemporaryDirectory() as d, patch('nexus_trap.check_channel'):
            file=Path(d)/'config.json'
            await configure(bot,guild,actor,channel,cfg,lambda:{GID:cfg},file,invalidate)
            notice.pin.assert_awaited_once();self.assertEqual(cfg['trap_notice_id'],notice.id);self.assertTrue(file.exists())
            await configure(bot,guild,actor,None,cfg,lambda:{GID:cfg},file,invalidate)
            self.assertIsNone(cfg['trap_channel']);notice.delete.assert_awaited_once()
    async def test_pin_failure_does_not_arm(self):
        bot,guild,actor,member,channel,notice,message=fixture();cfg={};notice.pin.side_effect=discord.Forbidden(O(status=403,reason='Forbidden'),'cannot pin')
        with tempfile.TemporaryDirectory() as d, patch('nexus_trap.check_channel'):
            with self.assertRaises(ValueError): await configure(bot,guild,actor,channel,cfg,lambda:{GID:cfg},Path(d)/'config.json',lambda _:None)
            self.assertFalse(cfg);notice.delete.assert_awaited_once()
    def test_config_and_links(self):
        self.assertEqual(validate_patch({'trap_channel':str(GID)}),{'trap_channel':GID})
        with patch.dict('os.environ',{'NEXUS_SUPPORT_URL':'https://discord.gg/example'}):
            self.assertEqual(links(support=True).children[0].url,'https://discord.gg/XmuCeFAKdy')

    async def test_dashboard_save_and_permissions(self):
        from dashboard_bridge import make_handler
        bot,guild,actor,member,channel,notice,message=fixture()
        bot.is_ready=lambda:True;bot.nexus_initialized=True;bot.get_guild=lambda gid:guild if gid==GID else None;bot.storage=O(enabled=True)
        guild.fetch_member=AsyncMock(return_value=actor);guild.text_channels=[channel];guild.name='Test';guild.icon=None;guild.member_count=3
        channel.name='trap';channel.permissions_for=lambda _:O(view_channel=True,send_messages=True)
        data={GID:{},GID+2:{'keep':True}}
        with tempfile.TemporaryDirectory() as d, patch('nexus_trap.check_channel'):
            h=make_handler(bot,lambda gid:data[gid],lambda:data,Path(d)/'config.json',lambda _:None,AsyncMock())
            result=await h('save',gid=GID,uid=actor.id,patch={'trap_channel':str(channel.id)})
            self.assertTrue(result['saved']);self.assertEqual(result['config']['trap_channel'],str(channel.id));self.assertEqual(data[GID+2],{'keep':True})
            guild.fetch_member.return_value=member
            with self.assertRaises(PermissionError): await h('save',gid=GID,uid=member.id,patch={'trap_channel':None})
    def test_animated_banners(self):
        from PIL import Image,ImageChops
        from dashboard import app
        for kind in ('trap','detected','onboarding'):
            with Image.open(Path('assets')/(kind+'.gif')) as im:
                self.assertEqual(im.n_frames,40);self.assertEqual(im.size,(720,192));frame=im.convert('RGB');im.seek(12);self.assertIsNotNone(ImageChops.difference(frame,im.convert('RGB')).getbbox())
            with app.test_client() as c:
                r=c.get('/studio/banner/'+kind);self.assertEqual(r.status_code,200);r.close()
