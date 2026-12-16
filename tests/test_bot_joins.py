import unittest, tempfile
from pathlib import Path
from types import SimpleNamespace as O
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch, MagicMock
import discord
from nexus_bot_joins import (LOCAL, LOCAL_MODE, GLOBAL, can_configure, channel_ok, save_channel, notify_member, notify_nexus, arrival_embed)
from nexus_storage import read_json
from dashboard_fields import validate_patch

class JoinTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.permissions=O(view_channel=True,send_messages=True,embed_links=True,attach_files=True)
        self.g=O(id=123456789012345678,name='Nexus',owner_id=1,me=O(id=99),icon=None,member_count=25)
        self.c=MagicMock(spec=discord.TextChannel);self.c.id=234567890123456789;self.c.guild=self.g;self.c.permissions_for.return_value=self.permissions;self.c.send=AsyncMock()
        self.g.owner=O(id=1)
        self.g.get_channel=lambda cid:self.c if cid==self.c.id else None
        self.member=O(bot=True,id=555,guild=self.g,display_name='Test bot',name='Test',public_flags=O(verified_bot=True),display_avatar=O(url='https://cdn.discordapp.com/avatar.png'),created_at=datetime.now(timezone.utc))
        self.bot=O(user=O(id=99,display_avatar=self.member.display_avatar),guilds=[self.g],get_guild=lambda gid:self.g if gid==self.g.id else None)
    def test_permissions(self):
        self.assertTrue(can_configure(self.g,O(id=1,guild_permissions=O(administrator=False))))
        self.assertFalse(can_configure(self.g,O(id=2,guild_permissions=O(administrator=False))))
        self.assertTrue(channel_ok(self.g,self.c));self.permissions.attach_files=False;self.assertFalse(channel_ok(self.g,self.c))
    def test_save_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'guild_configs.json'; data={self.g.id:{'preserved':True},42:{LOCAL:12,GLOBAL:20}}
            get=lambda gid:data.setdefault(gid,{})
            save_channel(data,get,p,self.g.id,self.c.id);self.assertEqual(data[42][LOCAL],12);self.assertTrue(data[self.g.id]['preserved'])
            save_channel(data,get,p,self.g.id,self.c.id,mode='text');self.assertEqual(data[self.g.id][LOCAL_MODE],'text')
            save_channel(data,get,p,self.g.id,self.c.id,mode='global');self.assertNotIn(LOCAL_MODE,data[self.g.id])
            save_channel(data,get,p,self.g.id,self.c.id,True);self.assertNotIn(GLOBAL,data[42]);self.assertEqual(read_json(p,{})[str(self.g.id)][GLOBAL],self.c.id)
            with patch('nexus_bot_joins.atomic_json',side_effect=OSError):
                with self.assertRaises(OSError):save_channel(data,get,p,self.g.id,None)
            self.assertEqual(data[self.g.id][LOCAL],self.c.id)
            self.assertEqual(validate_patch({LOCAL:str(self.c.id)})[LOCAL],self.c.id)
    async def test_local_event(self):
        self.assertTrue(await notify_member(self.bot,self.member,self.c.id));self.c.send.assert_awaited_once();kw=self.c.send.call_args.kwargs
        self.assertIn('Verificado',kw['embed'].fields[1].value);self.assertEqual(kw['embed'].image.url,'attachment://welcome.gif');self.assertFalse(kw['allowed_mentions'].everyone)
        self.member.bot=False;self.assertFalse(await notify_member(self.bot,self.member,self.c.id));self.member.bot=True;self.member.id=99;self.assertFalse(await notify_member(self.bot,self.member,self.c.id));self.c.send.assert_awaited_once()

    async def test_local_text_mode_keeps_welcome_gif_without_embed_permission(self):
        self.permissions.embed_links=False
        attached=MagicMock()
        with patch('nexus_bot_joins.banner',return_value={'file':attached}):
            self.assertTrue(await notify_member(self.bot,self.member,self.c.id,'text'))
        self.c.send.assert_awaited_once()
        kw=self.c.send.call_args.kwargs
        self.assertIn('Nuevo bot en la comunidad',kw['content'])
        self.assertIn('Test bot',kw['content'])
        self.assertNotIn('embed',kw)
        self.assertIs(kw['file'],attached)
        attached.close.assert_called_once()

    async def test_global_event(self):
        joined=O(id=111,name='Nueva comunidad',member_count=100,icon=None,owner=O(id=45,name='Owner'),owner_id=45)
        self.c.members=[self.g.me];self.g.chunked=True;self.g.members=[self.g.me]
        with patch('nexus_control_center.OWNER_IDS',[self.g.owner_id]):
            self.assertTrue(await notify_nexus(self.bot,joined,{self.g.id:{GLOBAL:self.c.id}}));self.assertIn('Nueva comunidad',self.c.send.call_args.kwargs['embed'].description)
            self.assertIn('45',next(f.value for f in self.c.send.call_args.kwargs['embed'].fields if f.name=='Propietario'))
        self.c.send.reset_mock();self.assertFalse(await notify_nexus(self.bot,joined,{self.g.id:{LOCAL:self.c.id}}));self.c.send.assert_not_awaited()
    async def test_disabled_or_missing_channel(self):
        self.assertFalse(await notify_member(self.bot,self.member,None));self.assertFalse(await notify_member(self.bot,self.member,123));self.c.send.assert_not_awaited()
