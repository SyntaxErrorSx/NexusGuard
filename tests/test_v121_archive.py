import io, unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
from nexus_ticket_archive import settings,validate_minutes,expired,transcript,close_ticket,owner_id
from nexus_guild_legacy import rows,next_id

async def iterable(values):
    for v in values:yield v

class Archive(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        guild=O(id=100,name='Nexus',owner_id=1)
        actor=O(id=42)
        message=O(id=7,author=O(id=42,bot=False),created_at=datetime.now(timezone.utc)-timedelta(minutes=15),content='Hola soporte',attachments=[],embeds=[],stickers=[])
        channel=O(id=200,guild=guild,name='ticket-42',topic='Nexus Ticket:42',last_message_id=7,created_at=message.created_at,history=lambda **k:iterable([message]),delete=AsyncMock())
        dest=O(id=300,send=AsyncMock())
        import asyncio
        cfg={'v12_tickets':{'transcripts':'300','auto_close_minutes':5},'v12_open_tickets':{'200':'42'}}
        bot=O(v12_ticket_lock=asyncio.Lock(),v12_get_cfg=lambda _:cfg)
        return guild,actor,channel,dest,bot,cfg
    def test_limits(self):
        for invalid in (True,-1,1,4,10081,'foo'):
            with self.assertRaises(ValueError):validate_minutes(invalid)
        self.assertEqual(validate_minutes('5'),5);self.assertEqual(settings({})['auto_close_minutes'],0)
        self.assertTrue(expired(datetime.now(timezone.utc)-timedelta(minutes=6),5));self.assertFalse(expired(datetime.now(timezone.utc),5))
    async def test_export(self):
        _,_,c,_,_,_=self.fixture();data=(await transcript(c)).decode();self.assertIn('Hola soporte',data);self.assertIn('Solicitante: 42',data)
    async def test_archive_first(self):
        g,a,c,d,b,cfg=self.fixture()
        async def delete(**kw):self.assertTrue(d.send.await_count)
        c.delete.side_effect=delete
        with patch('nexus_ticket_archive.is_ticket',return_value=True),patch('nexus_ticket_archive.archive_destination',return_value=d),patch('nexus_v12.save_cfg'):
            self.assertTrue(await close_ticket(b,c,a));self.assertFalse(cfg['v12_open_tickets'])
    async def test_fail_closed(self):
        g,a,c,d,b,cfg=self.fixture();d.send.side_effect=RuntimeError('network')
        with patch('nexus_ticket_archive.is_ticket',return_value=True),patch('nexus_ticket_archive.archive_destination',return_value=d),patch('nexus_v12.save_cfg'):
            with self.assertRaises(RuntimeError):await close_ticket(b,c,a)
        c.delete.assert_not_awaited();self.assertIn('200',cfg['v12_open_tickets'])
    async def test_auto_requires_registry(self):
        g,a,c,d,b,cfg=self.fixture();cfg['v12_open_tickets']={}
        with patch('nexus_ticket_archive.is_ticket',return_value=True),patch('nexus_ticket_archive.archive_destination',return_value=d):
            self.assertFalse(await close_ticket(b,c,automatic=True))
        c.delete.assert_not_awaited()
    async def test_auto_archive(self):
        g,a,c,d,b,cfg=self.fixture()
        with patch('nexus_ticket_archive.is_ticket',return_value=True),patch('nexus_ticket_archive.archive_destination',return_value=d),patch('nexus_v12.save_cfg'):
            self.assertTrue(await close_ticket(b,c,automatic=True))
        c.delete.assert_awaited_once()
    async def test_new_message_retains_channel(self):
        g,a,c,d,b,cfg=self.fixture()
        async def send(**kw):c.last_message_id=8
        d.send.side_effect=send
        with patch('nexus_ticket_archive.is_ticket',return_value=True),patch('nexus_ticket_archive.archive_destination',return_value=d):
            with self.assertRaises(ValueError):await close_ticket(b,c,a)
        c.delete.assert_not_awaited()
    def test_records_isolation(self):
        a,b={},{};rows(a,'faq').append({'tag':'test'});self.assertEqual(rows(b,'faq'),[]);rows(a,'reports').append({'id':1});self.assertEqual(next_id(rows(b,'reports')),1)
    def test_warns_isolation(self):
        import bot
        with patch.object(bot,'guild_configs',{}),patch.object(bot,'guardar_guild_configs'):
            a,b=O(id=1),O(id=2);bot.record_guild_warn(a,7,{'razon':'a'});self.assertEqual(len(bot.guild_warns(a,7)),1);self.assertEqual(bot.guild_warns(b,7),[]);bot.clear_guild_warns(b,7);self.assertEqual(len(bot.guild_warns(a,7)),1)
    def test_legacy_embed_banner(self):
        from nexus_ui import NexusEmbed,studio_embed
        e=studio_embed('AntiLinks DESACTIVADO','Todos los enlaces permitidos.',kind='success');self.assertIn('antilinks_v12',e.to_dict()['image']['url']);self.assertIn('Todos',e.description);self.assertNotIn('OPERACIÓN COMPLETADA',e.description)
        e.set_image(url='https://example.org/image.png');self.assertEqual(e.to_dict()['image']['url'],'https://example.org/image.png')
