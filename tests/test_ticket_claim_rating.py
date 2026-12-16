import unittest
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import nexus_v12 as v
from nexus_ticket_archive import build_topic, ticket_meta, owner_id, case_number, claimed_by, ticket_staff, close_ticket
from nexus_owner_panel import emoji_catalog


class TicketEnhancements(unittest.TestCase):
    def test_legacy_ticket_topic_still_resolves(self):
        channel = NS(topic='Nexus Ticket:123456789012345678')
        self.assertEqual(owner_id(channel), 123456789012345678)
        self.assertIsNone(case_number(channel))
        self.assertIsNone(claimed_by(channel))

    def test_case_and_claim_metadata_round_trip(self):
        topic = build_topic(123456789012345678, 7, 987654321098765432)
        channel = NS(topic=topic)
        self.assertEqual(ticket_meta(channel), {
            'owner_id': 123456789012345678,
            'case': 7,
            'claimed_by': 987654321098765432,
        })
        self.assertEqual(owner_id(channel), 123456789012345678)
        self.assertEqual(case_number(channel), 7)
        self.assertEqual(claimed_by(channel), 987654321098765432)

    def test_claim_metadata_can_be_added_to_old_ticket(self):
        channel = NS(topic=build_topic(123, None, 456))
        self.assertEqual(owner_id(channel), 123)
        self.assertEqual(claimed_by(channel), 456)

    def test_ticket_channel_names_are_readable_and_unique(self):
        self.assertEqual(v.ticket_channel_name('Pepe Sápata', 1), 'ticket-pepe-sapata')
        existing = [NS(name='ticket-pepe-sapata')]
        self.assertEqual(v.ticket_channel_name('Pepe Sápata', 2, existing), 'ticket-pepe-sapata-caso-2')
        self.assertEqual(v.ticket_channel_name('🔥', 3), 'ticket-caso-3')

    def test_premium_ticket_settings_are_gated(self):
        cfg = {'v12_tickets': {
            'format': 'text',
            'reviews_channel': '123',
            'reviews_format': 'text',
            'labels': ['Ayuda'],
            'button_emojis': [''],
        }}
        premium = v.tickets_config(cfg, 1)
        free = v.tickets_config(cfg, 0)
        self.assertEqual(premium['format'], 'text')
        self.assertEqual(premium['reviews_channel'], '123')
        self.assertEqual(premium['reviews_format'], 'text')
        self.assertEqual(free['format'], 'embed')
        self.assertEqual(free['reviews_channel'], '')
        self.assertEqual(free['labels'], v.DEFAULT_LABELS)
        # Downgrading only hides custom controls; it does not destroy saved settings.
        self.assertEqual(cfg['v12_tickets']['format'], 'text')
        self.assertEqual(cfg['v12_tickets']['reviews_channel'], '123')

    def test_support_role_can_claim_without_admin_permission(self):
        actor = NS(id=44, roles=[NS(id=55)])
        guild = NS(id=1, owner_id=1)
        cfg = {'v12_tickets': {'role': '55'}}
        with patch('nexus_privacy.staff_allowed', return_value=False):
            self.assertTrue(ticket_staff(actor, guild, cfg))
            self.assertFalse(ticket_staff(NS(id=45, roles=[]), guild, cfg))

    def test_owner_emoji_catalog_includes_preview_asset(self):
        emoji = NS(id=123, name='NexusWave', animated=True, url='https://cdn.discordapp.com/emojis/123.gif')
        emoji.__str__ = lambda: '<a:NexusWave:123>'
        bot = NS(emojis=[emoji])
        with patch('config.OWNER_IDS', {9}):
            result = emoji_catalog(bot, 9)
        self.assertEqual(result['emojis'][0]['id'], '123')
        self.assertTrue(result['emojis'][0]['animated'])
        self.assertTrue(result['emojis'][0]['url'].endswith('.gif'))


class TicketReviewCloseFlow(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        guild = NS(id=1, name='Nexus')
        actor = NS(id=22)
        channel = NS(id=200, guild=guild, name='ticket-pepe', topic=build_topic(22, 1, 33),
                     last_message_id=7, delete=AsyncMock())
        destination = NS(id=300, send=AsyncMock())
        cfg = {'v12_tickets': {'transcripts': '300', 'reviews_channel': '301'},
               'v12_open_tickets': {'200': '22'}}
        bot = NS(v12_ticket_lock=asyncio.Lock(), v12_get_cfg=lambda _: cfg)
        return guild, actor, channel, destination, cfg, bot

    async def test_review_is_delivered_before_ticket_deletion(self):
        guild, actor, channel, destination, cfg, bot = self.fixture()
        class FakeEmbed:
            def __init__(self, **kwargs): pass
            def set_footer(self, **kwargs): pass
            def set_image(self, **kwargs): pass
        class FakeFile:
            def __init__(self, *args, **kwargs): pass
            def close(self): pass
        class FakeAllowedMentions:
            @staticmethod
            def none(): return object()
        fake_discord = NS(Embed=FakeEmbed, File=FakeFile, AllowedMentions=FakeAllowedMentions)
        with patch.dict('sys.modules', {'discord': fake_discord}), patch('nexus_ticket_archive.is_ticket', return_value=True), patch('nexus_ticket_archive.ticket_staff', return_value=True), patch('nexus_ticket_archive.archive_destination', return_value=destination), patch('nexus_ticket_archive.latest_message_id', new=AsyncMock(return_value=7)), patch('nexus_ticket_archive.transcript', new=AsyncMock(return_value=b'archive')), patch('nexus_ticket_archive._send_review', new=AsyncMock(return_value=True)), patch('nexus_v12.save_cfg'):
            result = await close_ticket(bot, channel, actor, review={'rating': 5, 'comment': 'Muy buena atención'})
        self.assertTrue(result['closed'])
        self.assertTrue(result['review_sent'])
        channel.delete.assert_awaited_once()
        self.assertNotIn('200', cfg['v12_open_tickets'])

    async def test_ticket_stays_open_when_review_cannot_be_sent(self):
        guild, actor, channel, destination, cfg, bot = self.fixture()
        class FakeEmbed:
            def __init__(self, **kwargs): pass
            def set_footer(self, **kwargs): pass
            def set_image(self, **kwargs): pass
        class FakeFile:
            def __init__(self, *args, **kwargs): pass
            def close(self): pass
        class FakeAllowedMentions:
            @staticmethod
            def none(): return object()
        fake_discord = NS(Embed=FakeEmbed, File=FakeFile, AllowedMentions=FakeAllowedMentions)
        with patch.dict('sys.modules', {'discord': fake_discord}), patch('nexus_ticket_archive.is_ticket', return_value=True), patch('nexus_ticket_archive.ticket_staff', return_value=True), patch('nexus_ticket_archive.archive_destination', return_value=destination), patch('nexus_ticket_archive.latest_message_id', new=AsyncMock(return_value=7)), patch('nexus_ticket_archive.transcript', new=AsyncMock(return_value=b'archive')), patch('nexus_ticket_archive._send_review', new=AsyncMock(return_value=False)), patch('nexus_v12.save_cfg'):
            with self.assertRaisesRegex(ValueError, 'valoración'):
                await close_ticket(bot, channel, actor, review={'rating': 4, 'comment': ''})
        channel.delete.assert_not_awaited()
        self.assertIn('200', cfg['v12_open_tickets'])


if __name__ == '__main__':
    unittest.main()
