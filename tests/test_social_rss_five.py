import tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
from test_social import S,ServiceTests
from nexus_social_sources import normalize,Sources,PublicRateLimit,ProviderError
from nexus_social_rss import parse_feed,feed_url,RSS_INTERVAL

Y='https://www.youtube.com/feeds/videos.xml?channel_id=UC'+'A'*22
R='rss:https://rss.app/feeds/test.xml'
class RSSYouTube(unittest.IsolatedAsyncioTestCase):
    async def test_native_and_external_youtube(self):
        self.assertEqual(normalize('youtube','rss:'+Y),'rss:'+Y)
        self.assertEqual(normalize('youtube',R),R)
        for bad in (Y+'&other=x',Y.replace('www.youtube.com','youtube.com.evil.test'),Y.replace('https','http'),Y.replace('channel_id','playlist_id')):
            with self.assertRaises(ValueError):feed_url(bad)
        with self.assertRaises(ValueError):normalize('tiktok','rss:'+Y)
        raw=b'<rss><channel><title>Creator</title><item><title>Short</title><link>https://www.youtube.com/shorts/abcdefghijk</link></item><item><link>https://youtu.be/abcdefghijk</link></item><item><link>https://www.youtube.com/watch?v=12345678901&amp;foo=bar</link></item></channel></rss>'
        self.assertEqual([x['id'] for x in parse_feed(raw,'youtube')],['abcdefghijk','12345678901'])
        atom=b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:videoId>abcdefghijk</yt:videoId><title>Video</title></entry></feed>'
        self.assertEqual(parse_feed(atom,'youtube')[0]['id'],'abcdefghijk')
        with patch('nexus_social_rss.fetch_rss',new_callable=AsyncMock,return_value=[]) as f:
            self.assertEqual(await Sources().fetch(None,'youtube','rss:'+Y),[]);f.assert_awaited_once_with('youtube',Y)
    def test_new_intervals(self):
        self.assertEqual(RSS_INTERVAL,120);self.assertEqual(S.NORMAL_INTERVALS,{'youtube':60,'instagram':120,'tiktok':120,'twitch':60,'kick':60})

class QueueTests(unittest.IsolatedAsyncioTestCase):
    def setup_service(self,rows):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        data={i:{S.KEY:[r]} for i,r in enumerate(rows)}; guilds=[NS(id=i,owner_id=i) for i in data]
        service=S.Social(NS(guilds=guilds),lambda gid:data[gid],lambda:data,Path(d.name)/'cfg.json',lambda _:None)
        service.publish=AsyncMock();return service
    def row(self,p='tiktok',a=R,**kw):return dict(id=p,platform=p,account=a,style={},channel='123456789012345678',initialized=True,seen=['old'])|kw
    async def test_baseline_manual_and_new_once(self):
        row=self.row(initialized=False,seen=[],manual_pending=True);s=self.setup_service([row]);s.sources.fetch=AsyncMock(return_value=[{'id':'old','title':'Old'}])
        with patch.object(S,'rank_for',return_value=0):
            await s.poll('public');s.publish.assert_awaited_once();self.assertFalse(row['manual_pending']);self.assertEqual(row['last_detected']['title'],'Old');self.assertTrue(row['last_sent'])
            s.public_due.clear();await s.poll('public');self.assertEqual(s.publish.await_count,1)
            row['manual_pending']=True;s.public_due.clear();s.sources.fetch.return_value=[{'id':'new'},{'id':'old'}];await s.poll('public');self.assertEqual(s.publish.await_count,2);self.assertFalse(row['manual_pending']);self.assertIn('new',row['seen'])
    async def test_failed_delivery_retries(self):
        row=self.row(manual_pending=True);s=self.setup_service([row]);s.sources.fetch=AsyncMock(return_value=[{'id':'new'}]);s.publish.side_effect=ProviderError('No channel')
        with patch.object(S,'rank_for',return_value=0):
            await s.poll('public');self.assertNotIn('new',row['seen']);self.assertTrue(row['manual_pending']);self.assertNotIn('last_sent',row)
            s.publish.side_effect=None;s.public_due.clear();await s.poll('public');self.assertFalse(row['manual_pending']);self.assertIn('new',row['seen'])
    async def test_initial_new_post_not_lost(self):
        row=self.row(initialized=False,seen=[],created_at=1000);s=self.setup_service([row]);s.sources.fetch=AsyncMock(return_value=[{'id':'new','published':1001},{'id':'old','published':999}])
        with patch.object(S,'rank_for',return_value=0):await s.poll('public')
        self.assertEqual(s.publish.await_args.args[-1]['id'],'new');self.assertEqual(row['seen'],['new','old'])
    async def test_shared_rss_host_cooldown_not_youtube_official(self):
        rows=[self.row('tiktok'),self.row('instagram','rss:https://rss.app/feeds/other.xml'),self.row('youtube','rss:'+Y)];s=self.setup_service(rows)
        async def f(session,p,a):
            if p=='tiktok':raise PublicRateLimit('HTTP 429','900')
            return [{'id':'new'}]
        s.sources.fetch=AsyncMock(side_effect=f)
        with patch.object(S,'rank_for',return_value=0):await s.poll('public');await s.poll('public')
        self.assertEqual([c.args[1] for c in s.sources.fetch.await_args_list],['tiktok','youtube']);self.assertGreater(s.public_blocked['rss.app']-time.monotonic(),899);self.assertIn('en pausa',s.public_pause_status('instagram',rows[1]['account']));self.assertIsNone(s.public_pause_status('youtube',rows[2]['account']))

class ManageQueue(unittest.TestCase):
    setUp=ServiceTests.setUp
    manage=ServiceTests.manage
    def test_queue_owner_and_persistence(self):
        result=self.manage(dict(self.payload,account='rss:'+Y));rid=result['items'][0]['id'];res=self.manage({'action':'send_latest','id':rid});self.assertTrue(res['items'][0]['manual_pending'])
        self.assertTrue(self.service.rows(123)[0]['manual_pending']);self.member.id=2
        with self.assertRaises(PermissionError):self.manage({'action':'send_latest','id':rid})
