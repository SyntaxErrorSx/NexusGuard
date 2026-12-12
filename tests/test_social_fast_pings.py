import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from test_social import S
from nexus_social_sources import PublicRateLimit

class MassMentionTests(unittest.TestCase):
    def test_validate_permission_and_invalid_values(self):
        guild=NS(owner_id=1)
        channel=NS(permissions_for=lambda member:NS(mention_everyone=member.id==2))
        for value in ('everyone','here'):
            self.assertEqual(S.validate_mass_mention(guild,channel,NS(id=1),value),value)
            self.assertEqual(S.validate_mass_mention(guild,channel,NS(id=2),value),value)
            with self.assertRaises(PermissionError):S.validate_mass_mention(guild,channel,NS(id=3),value)
        for value in ('@everyone','both',[],None,True):
            with self.assertRaises(ValueError):S.validate_mass_mention(guild,channel,NS(id=1),value)
        self.assertEqual(S.validate_mass_mention(guild,channel,NS(id=3),''),'')

class PublishTests(unittest.IsolatedAsyncioTestCase):
    async def test_mass_mention_and_roles_without_user_mentions(self):
        role=NS(id=987654321098765432,mentionable=True)
        guild=NS(id=123,me=object(),roles=[role]); channel=S.discord.TextChannel();channel.guild=guild
        channel.id=123456789012345678;channel.send=AsyncMock();guild.get_channel=lambda _:channel
        perms=NS(view_channel=True,send_messages=True,embed_links=True,attach_files=True,mention_everyone=True)
        channel.permissions_for=lambda _:perms
        class AllowedMentions:
            def __init__(self,**kw):self.kw=kw
            @classmethod
            def none(cls):return cls(everyone=False,roles=False,users=False,replied_user=False)
        service=S.Social(None,None,None,None,None)
        with patch.object(S.discord,'AllowedMentions',AllowedMentions,create=True),patch.object(S,'create_notice',return_value=('embed','view')),patch.object(S,'rank_for',return_value=0):
            for platform in S.PLATFORMS:
                for mass in ('everyone','here',''):
                    row=dict(platform=platform,channel=str(channel.id),style={},role_ids=[str(role.id)],mass_mention=mass)
                    await service.publish(guild,row,{'title':'@everyone <@123>'})
                    args=channel.send.await_args.kwargs
                    self.assertEqual(args['content'],('' if not mass else '@'+mass+' ')+f'<@&{role.id}>')
                    self.assertEqual(args['allowed_mentions'].kw,dict(everyone=bool(mass),users=False,roles=[role],replied_user=False))
            perms.mention_everyone=False
            await service.publish(guild,dict(platform='youtube',channel=str(channel.id),style={},mass_mention='everyone'),{})
            self.assertIsNone(channel.send.await_args.kwargs['content'])
            self.assertFalse(channel.send.await_args.kwargs['allowed_mentions'].kw['everyone'])

class FastPollTests(unittest.IsolatedAsyncioTestCase):
    def setup_service(self, specs):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        guilds=[NS(id=i,owner_id=i) for i in range(len(specs))]
        rows=[dict(id=str(i),platform=p,account=a,channel='123456789012345678',style={},initialized=True,seen=['old']) for i,(p,a) in enumerate(specs)]
        data={g.id:{S.KEY:[row]} for g,row in zip(guilds,rows)}
        service=S.Social(NS(guilds=guilds),lambda gid:data[gid],lambda:data,Path(folder.name)/'cfg.json',lambda _:None)
        service.publish=AsyncMock();return service,rows
    async def test_youtube_not_blocked_by_slow_other_network(self):
        service,rows=self.setup_service([('instagram','rss:https://rss.app/feeds/test.xml'),('youtube','UC'+'A'*22),('twitch','creator')]);entered=asyncio.Event();release=asyncio.Event()
        async def fetch(session,platform,account):
            if platform=='instagram':entered.set();await release.wait()
            return [{'id':'new'},{'id':'old'}]
        service.sources.fetch=AsyncMock(side_effect=fetch)
        with patch.object(S,'rank_for',return_value=0):
            slow=asyncio.create_task(service.poll('public'))
            try:
                await asyncio.wait_for(entered.wait(),1)
                await asyncio.wait_for(service.poll('youtube'),1)
                self.assertEqual(rows[1]['seen'],['new','old'])
                self.assertEqual(rows[0]['seen'],['old']);self.assertEqual(rows[2]['seen'],['old'])
                self.assertGreaterEqual(service.normal_due[('youtube','UC'+'A'*22)]-time.monotonic(),29)
                await service.poll('youtube');self.assertEqual(service.publish.await_count,1)
                await service.poll('twitch');self.assertEqual(rows[2]['seen'],['new','old'])
            finally:
                release.set();await slow
        self.assertEqual(rows[0]['seen'],['new','old'])
        self.assertGreater(service.public_due[('instagram','rss:https://rss.app/feeds/test.xml')]-time.monotonic(),29)
    async def test_api_cooldown_does_not_block_other_platform(self):
        service,_=self.setup_service([('youtube','UC'+'A'*22),('twitch','creator')])
        async def fetch(session,platform,account):
            if platform=='youtube':raise PublicRateLimit('HTTP 429','900')
            return [{'id':'new'}]
        service.sources.fetch=AsyncMock(side_effect=fetch)
        with patch.object(S,'rank_for',return_value=0):
            await service.poll('youtube');await service.poll('youtube');await service.poll('twitch')
        self.assertGreater(service.normal_blocked['youtube']-time.monotonic(),899)
        self.assertEqual(service.sources.fetch.await_count,2);service.publish.assert_awaited_once()
