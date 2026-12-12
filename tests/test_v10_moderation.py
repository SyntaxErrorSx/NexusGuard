import unittest
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
from pathlib import Path
from nexus_moderation import bot_blocked,allowed_bot,perform,list_members,sanction_embed
from dashboard_fields import validate_patch
try:
    from PIL import Image, ImageChops
except ImportError:
    Image=ImageChops=None
import discord

UID=123456789012345678

def fixture(admin=True,target_role=2):
    p=O(administrator=True,ban_members=True,kick_members=True,moderate_members=True,manage_roles=True)
    actor=O(id=UID+1,guild_permissions=O(administrator=admin,ban_members=True,kick_members=True,moderate_members=True,manage_roles=True),top_role=8)
    target=O(id=UID,top_role=target_role,bot=False,guild_permissions=O(administrator=False),roles=[],timeout=AsyncMock(),kick=AsyncMock(),ban=AsyncMock(),is_timed_out=lambda:True,display_avatar=O(url='https://cdn.discordapp.com/test.png'),display_name='Member',timed_out_until=None)
    guild=O(id=UID+2,owner_id=UID+3,me=O(id=UID+4,top_role=10,guild_permissions=p,display_avatar=O(url='https://cdn.discordapp.com/test.png')),fetch_member=AsyncMock(return_value=target),fetch_ban=AsyncMock(return_value=O(user=target)),unban=AsyncMock(),name='Nexus')
    return guild,actor,target

class V10(unittest.IsolatedAsyncioTestCase):
    def test_flags_and_whitelist(self):
        a=O(bot=True,public_flags=O(verified_bot=True)); b=O(bot=True,public_flags=O(verified_bot=False))
        self.assertFalse(bot_blocked({'anti_bots_externos':False},a));self.assertFalse(bot_blocked({'anti_bots_verified':False},a));self.assertTrue(bot_blocked({'anti_bots_verified':False},b));self.assertFalse(bot_blocked({},O(bot=False)))
        self.assertTrue(allowed_bot({}, {1:{UID}},1,UID));self.assertFalse(allowed_bot({'anti_bots_allowlist':[]},{1:{UID}},1,UID));self.assertFalse(allowed_bot({}, {1:{UID}},2,UID))
    async def test_actions(self):
        g,a,t=fixture(); await perform(g,a,'ban',str(UID),'Motivo',10);t.ban.assert_awaited_once();self.assertEqual(t.ban.call_args.kwargs['delete_message_seconds'],0)
        await perform(g,a,'kick',str(UID),'Motivo',10);t.kick.assert_awaited_once()
        await perform(g,a,'mute',str(UID),'Motivo',10);self.assertEqual(t.timeout.call_args.args[0].total_seconds(),600)
        await perform(g,a,'unmute',str(UID),'Motivo',10);self.assertIsNone(t.timeout.call_args.args[0]);await perform(g,a,'unban',str(UID),'Motivo',10);g.unban.assert_awaited_once()
    async def test_denials(self):
        g,a,t=fixture(admin=False)
        with self.assertRaises(PermissionError):await perform(g,a,'ban',str(UID),'x',10)
        g,a,t=fixture(target_role=9)
        with self.assertRaises(PermissionError):await perform(g,a,'kick',str(UID),'x',10)
        t.kick.assert_not_awaited()
        with self.assertRaises(PermissionError):await perform(g,a,'ban',str(g.owner_id),'x',10)
        with self.assertRaises(ValueError):await perform(g,a,'mute',str(UID),'x',40321)
    async def test_bans_id(self):
        g,a,t=fixture();g.fetch_ban.return_value=O(user=t,reason='Razón');result=await list_members(g,a,'banned',str(UID));self.assertEqual(result['rows'][0]['id'],str(UID));self.assertEqual(result['rows'][0]['reason'],'Razón')
    def test_validate_whitelist(self):
        self.assertEqual(validate_patch({'anti_bots_allowlist':[str(UID),str(UID)]})['anti_bots_allowlist'],[str(UID)])
        with self.assertRaises(ValueError):validate_patch({'anti_bots_allowlist':['invalid']})
    @unittest.skipIf(Image is None, "Pillow solo es necesario para validar GIF")
    def test_motion(self):
        for k in ('ban','kick','mute','restore','dashboard','antibots'):
            with Image.open(Path('assets')/(k+'.gif')) as im:
                self.assertEqual(im.n_frames,32);self.assertEqual(im.size,(640,160));self.assertEqual(im.info['loop'],0);a=im.convert('RGB');im.seek(12);self.assertIsNotNone(ImageChops.difference(a,im.convert('RGB')).getbbox())
    def test_embed(self):
        g,a,t=fixture();e=sanction_embed(g,a,t,'mute','Motivo',10);self.assertIn('Silencio',e.title);self.assertTrue(any(f.name=='Duración' for f in e.fields))
