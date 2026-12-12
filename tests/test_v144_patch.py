import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
import discord
from nexus_name_style import payload,matches,apply_style
from nexus_v142_guard import global_action,global_notice,public_channel
import nexus_v14 as v

class StyleTests(unittest.IsolatedAsyncioTestCase):
    def test_validation(self):
        p=payload({'font':11,'effect':2,'colors':['#FF0000','#0000ff']});self.assertEqual(p['display_name_colors'],[0xff0000,255]);self.assertTrue(matches({'display_name_styles':{'font_id':11,'effect_id':2,'colors':[0xff0000,255]}},p));self.assertFalse(matches({},p));self.assertFalse(matches({'display_name_styles':{}},payload({'reset':True})))
        for bad in ({'font':13,'effect':1,'colors':['#ffffff']},{'font':1,'effect':2,'colors':['#ffffff']},{'font':True,'effect':1,'colors':['#ffffff']}):
            with self.assertRaises(ValueError):payload(bad)
    async def test_patch_and_verify(self):
        p={'font':11,'effect':6,'colors':['#abcdef']};expected=payload(p);http=NS(request=AsyncMock(side_effect=[{}, {'display_name_styles':{'font_id':11,'effect_id':6,'colors':[0xabcdef]}}]));bot=NS(http=http,user=NS(id=3));g=NS(id=5,me=NS(guild_permissions=NS(change_nickname=True)))
        self.assertEqual(await apply_style(bot,g,p),expected);self.assertEqual(http.request.call_args_list[0].args[0].method,'PATCH');self.assertEqual(http.request.call_args_list[0].kwargs['json'],expected)
        http.request=AsyncMock(return_value={})
        with self.assertRaises(ValueError):await apply_style(bot,g,p)
        g.me.guild_permissions.change_nickname=False
        with self.assertRaises(PermissionError):await apply_style(bot,g,p)

class LevelTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_and_guild_scope(self):
        g=NS(id=22,owner_id=3);member=NS(id=7,bot=False,guild=g);bot=NS(v12_get_cfg=lambda gid:{'v14':{'levels':{'enabled':True}}})
        with tempfile.TemporaryDirectory() as d,patch.object(v,'RUNTIME',str(Path(d)/'xp.json')),patch.object(v,'apply_level_rewards',new_callable=AsyncMock):
            with self.assertRaises(PermissionError):await v.set_level(bot,NS(id=4),member,25)
            self.assertEqual(await v.set_level(bot,NS(id=3),member,25),(0,62500));self.assertEqual(v.level_for(v.xp_data(22)['7']['xp']),25);self.assertEqual(v.xp_data(23),{})
    async def test_png_delivery_and_fallback(self):
        m=NS(id=7,display_name='Test',guild=NS(id=22,name='Guild'),display_avatar=NS(url='https://example.com/a.png'));e=v.level_embed(m,62500,25,1,24);self.assertIn('24 → 25',e.description);self.assertEqual(len(e.fields),4)
        dest=NS(send=AsyncMock())
        with patch.object(v,'rank',return_value=0),patch('nexus_rank_card.avatar_bytes',new_callable=AsyncMock,return_value=None):
            await v.send_rank_card(NS(),dest,m,62500,25,1,old=24);self.assertEqual(dest.send.call_args.kwargs['file'].filename,'nexus-rank.png')
            response=NS(status=403,reason='Forbidden');dest.send=AsyncMock(side_effect=[discord.Forbidden(response,'missing attachment permission'),None]);await v.send_rank_card(NS(),dest,m,62500,25,1,old=24);self.assertEqual(dest.send.await_count,2);self.assertEqual(dest.send.call_args.kwargs['file'].filename,'nexus-rank.png');self.assertIn('content',dest.send.call_args.kwargs)

class GlobalTests(unittest.IsolatedAsyncioTestCase):
    def test_mode_and_access(self):
        with tempfile.TemporaryDirectory() as d,patch('nexus_v142_guard.GLOBAL_FILE',str(Path(d)/'bans.json')):
            p={'action':'ban','id':'123456789012345678','reason':'Test reason','mode':'text','public':True}
            with self.assertRaises(PermissionError):global_action(2,p,[1])
            self.assertEqual(global_action(1,p,[1])['rows'][0]['mode'],'text')
            with self.assertRaises(ValueError):global_action(1,{**p,'mode':'unknown'},[1])
    async def test_text_gif_and_public_redaction(self):
        m=NS(display_name='Test',id=123,guild=NS(me=None),display_avatar=NS(url='https://example.com/a.png'));d=NS(send=AsyncMock());row={'reason':'private reason','mode':'text'}
        await global_notice(d,m,row,True,public=True);args=d.send.call_args.kwargs;self.assertNotIn('private reason',args['content']);self.assertEqual(args['file'].filename,'globalban_v142.gif')
        await global_notice(d,m,{**row,'mode':'embed'},True);self.assertIn('private reason',d.send.call_args.kwargs['embed'].fields[1].value)
if __name__=='__main__':unittest.main()
