import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, Mock, patch

import nexus_announcements as a
import nexus_commerce as c
from nexus_delegation import access, can_publish_community


class CommunityPermissions(unittest.TestCase):
    def test_native_permissions_and_exclusions(self):
        guild=O(id=10,owner_id=1)
        for uid,admin,manage,expected in [(1,False,False,True),(2,True,False,True),(3,False,True,True),(4,False,False,False),(5,False,False,False),(6,True,True,False),(7,False,True,True)]:
            with self.subTest(uid=uid), patch('nexus_delegation.policy',return_value={'admins':['4','7'],'excluded':['6']}):
                member=O(id=uid,guild_permissions=O(administrator=admin,manage_guild=manage))
                self.assertEqual(can_publish_community(guild,member,access(guild,member)),expected)


class DMPromotions(unittest.IsolatedAsyncioTestCase):
    async def test_member_with_guild_can_receive_banner(self):
        import discord
        # Real Embed and AllowedMentions, Member-like recipient (no permissions_for).
        member=O(guild=O(me=object()),send=AsyncMock())
        embed=discord.Embed(title='Oferta')
        file=Mock()
        with patch('nexus_ui.banner',return_value={'file':file}):
            self.assertTrue(await a.send(member,embed,'special_offer',retry_limits=True))
        member.send.assert_awaited_once()
        self.assertIs(member.send.await_args.kwargs['file'],file)
        file.close.assert_called_once()

    async def test_channel_without_attachment_uses_url(self):
        import discord
        channel=O(guild=O(me=object()),permissions_for=Mock(return_value=O(attach_files=False)),send=AsyncMock())
        embed=discord.Embed(title='Oferta')
        with patch('nexus_ui.banner') as banner:
            self.assertTrue(await a.send(channel,embed,'special_offer',retry_limits=True))
        banner.assert_not_called()
        self.assertEqual(embed.image.url,a.ORIGIN+'/static/special_offer.gif')

    async def test_retry_unknown_dms_only_with_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,'FILE',str(Path(tmp)/'ledger.json')):
            now=int(time.time()); d=c.load()
            d['campaign']=dict(title='Navidad',enabled=True,start=now-20,end=now+300,discount=50,items=['bits200'])
            a.observe_ledger(d,now);a.announce_campaign(d,now);c.save(d)
            bot=O(guilds=[O(id=1,owner_id=2,owner='owner'),O(id=3,owner_id=2,owner='owner')])
            args=(bot,lambda _: {},lambda _:None,lambda _:None)
            with patch.object(a,'candidates',return_value=['channel']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
                send.side_effect=[True,AttributeError('permissions_for'),True]
                await a.process_promotion_queue(*args)
                d=c.load(); self.assertEqual(d['last_price_notice']['unknown'],1)
                with self.assertRaises(ValueError):a.announce_campaign(d)
                self.assertTrue(a.announce_campaign(d,retry_unknown_dms=True));c.save(d)
                send.reset_mock();send.side_effect=[True]
                await a.process_promotion_queue(*args)
                self.assertEqual(send.await_count,1);self.assertEqual(send.await_args.args[0],'owner')
                result=a.notice_summary(c.load());self.assertEqual((result['dm_sent'],result['guild_sent']),(1,2))
                with self.assertRaises(ValueError):a.announce_campaign(c.load(),retry_unknown_dms=True)
