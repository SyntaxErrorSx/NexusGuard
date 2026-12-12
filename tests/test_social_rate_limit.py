import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from email.utils import formatdate

from nexus_social_sources import PublicRateLimit
from nexus_social_browser import read_profile
from test_social import S

class RateLimitTests(unittest.IsolatedAsyncioTestCase):
    def test_retry_after(self):
        self.assertGreaterEqual(PublicRateLimit('HTTP 429','7200').retry_after,7200)
        self.assertGreaterEqual(PublicRateLimit('HTTP 429',formatdate(time.time()+3600,usegmt=True)).retry_after,3599)
        self.assertEqual(PublicRateLimit('HTTP 429','invalid').retry_after,0)

    async def test_browser_header(self):
        page=SimpleNamespace(goto=AsyncMock(return_value=SimpleNamespace(status=429,headers={'retry-after':'7200'})))
        with self.assertRaises(PublicRateLimit) as ctx:
            await read_profile(page,'instagram','creator')
        self.assertGreaterEqual(ctx.exception.retry_after,7200)

    async def test_platform_pause_and_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            rows=[dict(id=str(i),platform=p,account=a,channel='123456789012345678',style={},initialized=True,seen=['old']) for i,(p,a) in enumerate([('instagram','rss:https://rss.app/feeds/creator.xml'),('instagram','rss:https://rss.app/feeds/other.xml'),('tiktok','rss:https://rsshub.app/tiktok/user/creator'),('youtube','UC'+'A'*22)])]
            guilds=[SimpleNamespace(id=i,owner_id=i) for i in range(4)]
            data={i:{S.KEY:[row]} for i,row in enumerate(rows)}
            service=S.Social(SimpleNamespace(guilds=guilds),lambda gid:data[gid],lambda:data,Path(folder)/'guild_configs.json',lambda _:None)
            async def fetch(session,platform,account):
                if platform=='instagram':raise PublicRateLimit('HTTP 429','7200')
                return [{'id':'old'}]
            service.sources.fetch=AsyncMock(side_effect=fetch);service.publish=AsyncMock()
            with patch.object(S,'rank_for',return_value=0):
                await service.poll()
                self.assertEqual(sum(c.args[1]=='instagram' for c in service.sources.fetch.await_args_list),1)
                self.assertGreater(service.public_blocked['rss.app']-time.monotonic(),7199)
                self.assertIsNone(service.last.get((1,'1')))
                self.assertIn('en pausa',service.public_pause_status('instagram','rss:https://rss.app/feeds/creator.xml'))
                await service.poll()
                self.assertTrue(any(c.args[1]=='tiktok' for c in service.sources.fetch.await_args_list))
                self.assertTrue(any(c.args[1]=='youtube' for c in service.sources.fetch.await_args_list))
                self.assertEqual(sum(c.args[1]=='instagram' for c in service.sources.fetch.await_args_list),1)
                self.assertEqual(rows[0]['seen'],['old']);service.publish.assert_not_awaited()
                service.public_blocked['rss.app']=0;service.public_due.clear()
                service.sources.fetch.side_effect=lambda *a: [{'id':'old'}]
                await service.poll();await service.poll()
                self.assertIsNone(service.public_pause_status('instagram','rss:https://rss.app/feeds/creator.xml'))
                self.assertNotIn('rss.app',service.public_strikes)
