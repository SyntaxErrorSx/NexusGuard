import asyncio,time,unittest
from unittest.mock import AsyncMock,patch
from test_social_rss_five import QueueTests,ManageQueue,R
from test_social import S
from nexus_social_rss import parse_feed
from nexus_social_sources import PublicRateLimit

class RefreshTests(unittest.IsolatedAsyncioTestCase):
    setup_service=QueueTests.setup_service
    row=QueueTests.row
    async def test_refresh_rechecks_existing_feed_sends_once_and_followup(self):
        row=self.row();s=self.setup_service([row]);s.sources.fetch=AsyncMock(return_value=[{'id':'old'}]);key=('tiktok',R)
        with patch.object(S,'rank_for',return_value=0):
            await s.poll('public');s.publish.assert_not_awaited()
            self.assertGreater(s.public_due[key]-time.monotonic(),119)
            s.request_check(0,row);await s.poll('public');self.assertEqual(s.sources.fetch.await_count,1)
            s.last_started[key]-=31;s.sources.fetch.return_value=[{'id':'new','title':'New','thumbnail':'https://cdn.example.com/video.jpg'},{'id':'old'}]
            await s.poll('public');s.publish.assert_awaited_once();self.assertEqual(row['last_detected']['id'],'new');self.assertFalse(key in s.requested);self.assertLessEqual(s.public_due[key]-time.monotonic(),30)
            s.public_due[key]=0;await s.poll('public');s.publish.assert_awaited_once();self.assertGreater(s.public_due[key]-time.monotonic(),119)
    async def test_request_cannot_override_429(self):
        row=self.row();s=self.setup_service([row]);s.sources.fetch=AsyncMock(side_effect=PublicRateLimit('HTTP 429','600'))
        with patch.object(S,'rank_for',return_value=0):
            await s.poll('public');s.request_check(0,row);await s.poll('public');self.assertEqual(s.sources.fetch.await_count,1);self.assertGreater(s.due_for(('tiktok',R))-time.monotonic(),599)
    async def test_concurrent_poll_no_duplicate(self):
        row=self.row();s=self.setup_service([row]);started=asyncio.Event();release=asyncio.Event()
        async def fetch(*args):started.set();await release.wait();return [{'id':'new'}]
        s.sources.fetch=AsyncMock(side_effect=fetch)
        with patch.object(S,'rank_for',return_value=0):
            t=asyncio.create_task(s.poll('public'));await started.wait();await s.poll('public');release.set();await t
        s.publish.assert_awaited_once();self.assertEqual(s.sources.fetch.await_count,1)
    def test_cover_from_html_media_and_caption(self):
        raw=b'''<rss xmlns:media="http://search.yahoo.com/mrss/"><channel><title>Creator</title><item><title>New</title><link>https://www.tiktok.com/@creator/video/1234567890123456789</link><description><![CDATA[<p>My caption</p><img src="https://cdn.example.com/cover.jpg">]]></description></item><item><title>Other</title><link>https://www.tiktok.com/@creator/video/1234567890123456790</link><media:content medium="image" url="https://cdn.example.com/other.jpg"/></item></channel></rss>'''
        rows=parse_feed(raw,'tiktok');self.assertEqual(rows[0]['thumbnail'],'https://cdn.example.com/cover.jpg');self.assertEqual(rows[0]['description'],'My caption');self.assertEqual(rows[1]['thumbnail'],'https://cdn.example.com/other.jpg')
    def test_embed_uses_large_cover(self):
        import discord
        # Service is isolated in unit tests; exercise the real Embed implementation.
        with patch.object(S,'discord',discord):
            e,v=S.create_notice('tiktok',{'id':'x','title':'Title','creator':'@creator','description':'Caption','url':'https://www.tiktok.com/@creator/video/1234567890123456789','thumbnail':'https://cdn.example.com/cover.jpg'}, {})
        self.assertEqual(e.image.url,'https://cdn.example.com/cover.jpg');self.assertIn('Caption',e.description);self.assertEqual(v.children[0].url,'https://www.tiktok.com/@creator/video/1234567890123456789')

class RefreshManageTests(unittest.TestCase):
    setUp=ManageQueue.setUp
    manage=ManageQueue.manage
    def test_existing_row_refresh_preserves_history(self):
        res=self.manage(dict(self.payload,account=R,platform='tiktok'));rid=res['items'][0]['id'];row=self.service.rows(123)[0];row['seen']=['known'];row['initialized']=True
        res=self.manage({'action':'refresh','id':rid});self.assertTrue(res['items'][0]['refresh_pending']);self.assertEqual(row['seen'],['known']);self.assertTrue(row['initialized']);self.member.id=2
        with self.assertRaises(PermissionError):self.manage({'action':'refresh','id':rid})
