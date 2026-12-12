import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch,AsyncMock
from datetime import datetime,timezone
import discord
import nexus_community_live as c
import nexus_v14 as v
import nexus_disaster_recovery as b
import nexus_native_automod as a
from nexus_minigames import Game,Lobby
from dashboard_fields import validate_patch

class NewCommunityTests(unittest.IsolatedAsyncioTestCase):
    def test_count_sequence(self):
        s,ok,_=c.count_step({},1,1);self.assertTrue(ok)
        s,ok,_=c.count_step(s,2,2);self.assertTrue(ok)
        s,ok,expected=c.count_step(s,2,3);self.assertFalse(ok);self.assertEqual(expected,3);self.assertEqual(s['last'],0)
        self.assertTrue(c.count_step(s,2,1)[1]);self.assertFalse(c.count_step(s,3,9)[1])
    async def test_count_persists(self):
        with tempfile.TemporaryDirectory() as t,patch.object(c,'COUNT_FILE',str(Path(t)/'count.json')):
            ch=NS(id=10,permissions_for=lambda _:NS(send_messages=True),send=AsyncMock());g=NS(id=20,me=NS())
            cfg={'games_enabled':True,'games_count':True,'games_count_channel':10}
            for uid,num in [(1,'1'),(2,'2'),(2,'3')]:
                m=NS(content=num,channel=ch,guild=g,author=NS(id=uid),add_reaction=AsyncMock());self.assertTrue(await c.counting_message(m,cfg))
            self.assertEqual(c.read_json(c.COUNT_FILE,{})['20:10']['last'],0);m.add_reaction.assert_awaited_once_with('❌');ch.send.assert_awaited_once()
    def test_weekly_votes(self):
        with tempfile.TemporaryDirectory() as t,patch.object(v,'RUNTIME',str(Path(t)/'runtime.json')):
            c.record_vote(10,1,2,1,1000000);c.record_vote(10,1,2,-1,1000001);c.record_vote(10,3,2,1,1000002);c.record_vote(11,1,2,1,1000003)
            self.assertEqual(c.weekly_counts(v.runtime(10)['weekly_votes'],1000004),{'2':[1,1]});self.assertEqual(c.weekly_counts(v.runtime(11)['weekly_votes'],1000004),{'2':[1,0]});self.assertEqual(c.weekly_counts(v.runtime(10)['weekly_votes'],2000000),{})
    def test_quota_limits_and_reset(self):
        with patch.object(b,'schedule',return_value={'quota_month':'2026-11','quota_used':5}):
            self.assertEqual(b.backup_quota(1,0,datetime(2026,11,30,tzinfo=timezone.utc))['remaining'],0)
            self.assertEqual(b.backup_quota(1,0,datetime(2026,12,1,tzinfo=timezone.utc))['remaining'],5)
        self.assertEqual([b.quota_limit(i) for i in range(5)],[5,5,5,15,50])
    def test_fields(self):
        p={'games_count':True,'games_count_channel':'123456789012345678','votes_mode':'text','games_akinator_engine':'online','captcha_method':'both'}
        self.assertTrue(validate_patch(p)['games_count']);self.assertEqual(validate_patch(p)['votes_mode'],'text')
        with self.assertRaises(ValueError):validate_patch({'games_akinator_engine':'other'})
    async def test_afk_nickname_restore(self):
        with tempfile.TemporaryDirectory() as t,patch.object(v,'RUNTIME',str(Path(t)/'runtime.json')),patch.object(v,'personal',return_value={}):
            g=NS(id=1,owner_id=2,name='Guild',me=NS(top_role=10,guild_permissions=NS(manage_nicknames=True)))
            m=NS(id=3,guild=g,nick='Original',name='Name',top_role=1,display_name='Original',edit=AsyncMock(),send=AsyncMock())
            g.get_member=lambda uid:m if uid==3 else None
            await v.set_afk(None,m,'Estudiando');self.assertEqual(m.edit.await_args.kwargs['nick'],'(AFK) Original');m.nick='(AFK) Original'
            await v.clear_afk(None,g,3,m);self.assertEqual(m.edit.await_args.kwargs['nick'],'Original');self.assertFalse(v.runtime(1)['afk']);m.send.assert_awaited_once()
    async def test_automod_owner_and_real_api(self):
        with tempfile.TemporaryDirectory() as t,patch.object(a,'FILE',str(Path(t)/'automod.json')):
            rule=NS(creator_id=9,id=6,name='NexusGuard',enabled=True,trigger=NS(type=discord.AutoModRuleTriggerType.mention_spam))
            g=NS(id=1,owner_id=2,me=NS(guild_permissions=NS(manage_guild=True)),fetch_automod_rules=AsyncMock(side_effect=[[],[rule]]),create_automod_rule=AsyncMock())
            bot=NS(user=NS(id=9),guilds=[g]);p={'action':'create','preset':'mentions','words':[]}
            with self.assertRaises(PermissionError):await a.manage(bot,g,NS(id=3,guild_permissions=NS(administrator=True)),p)
            r=await a.manage(bot,g,NS(id=2),p);self.assertEqual(r['active'],1);g.create_automod_rule.assert_awaited_once();self.assertTrue(g.create_automod_rule.await_args.kwargs['enabled'])
    async def test_game_rounds_and_lobby(self):
        v=Game(1,'trivia',{},lambda *a:True);i=NS(response=NS(edit_message=AsyncMock()))
        for _ in range(5):await v.answer(i,v.trivia[2])
        self.assertEqual(v.score,5);self.assertTrue(v.finished);self.assertEqual(Lobby(AsyncMock()).timeout,None)
