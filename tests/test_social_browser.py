import os
import shutil
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from nexus_social_browser import allowed_request, same_profile, profile_url, read_profile
from nexus_social_public import fetch_public
from nexus_social_sources import ProviderError, Sources


class PublicBrowserTests(unittest.IsolatedAsyncioTestCase):
    def test_url_and_resource_restrictions(self):
        self.assertEqual(profile_url('tiktok','creator'),'https://www.tiktok.com/@creator/')
        for handle in ('..','evil.com/a','a?b'):
            with self.assertRaises(ProviderError): profile_url('instagram',handle)
        self.assertTrue(same_profile('instagram','creator','https://www.instagram.com/creator/?hl=en'))
        self.assertFalse(same_profile('instagram','creator','https://www.instagram.com/accounts/login/'))
        self.assertFalse(same_profile('instagram','creator','https://instagram.com.evil.test/creator/'))
        self.assertTrue(allowed_request('tiktok','https://www.tiktok.com/@creator/','GET','document'))
        for url in ('http://tiktok.com','https://127.0.0.1/','https://tiktok.com.evil.test','https://tiktok.com:1234','https://user@tiktok.com'):
            self.assertFalse(allowed_request('tiktok',url,'GET','document'))
        self.assertFalse(allowed_request('instagram','https://www.instagram.com/','POST','xhr'))
        self.assertFalse(allowed_request('instagram','https://www.instagram.com/','GET','media'))

    async def test_browser_default_and_legacy_opt_in(self):
        with patch.dict(os.environ,{'NEXUS_SOCIAL_PUBLIC_MODE':'browser'}), patch('nexus_social_browser.fetch_browser',new_callable=AsyncMock) as browser:
            browser.return_value=[]
            with self.assertRaises(ProviderError):await Sources().fetch(None,'tiktok','public:creator')
            browser.assert_not_awaited()
        with patch.dict(os.environ,{'NEXUS_SOCIAL_PUBLIC_MODE':'http'}), patch('nexus_social_public.fetch_public_http',new_callable=AsyncMock) as http:
            await fetch_public(None,'instagram','creator')
            http.assert_awaited_once_with(None,'instagram','creator')

    async def test_browser_errors_do_not_fallback(self):
        with patch.dict(os.environ,{'NEXUS_SOCIAL_PUBLIC_MODE':'browser'}), patch('nexus_social_browser.fetch_browser',new_callable=AsyncMock,side_effect=ProviderError('HTTP 429')), patch('nexus_social_public.fetch_public_http',new_callable=AsyncMock) as http:
            with self.assertRaisesRegex(ProviderError,'429'): await fetch_public(None,'instagram','creator')
            http.assert_not_awaited()


@unittest.skipUnless(shutil.which('chromium') or os.getenv('NEXUS_SOCIAL_CHROMIUM_PATH'), 'requires system Chromium for offline integration fixtures')
class ChromiumFixtureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from playwright.async_api import async_playwright
        self.pw=await async_playwright().start()
        self.addAsyncCleanup(self.pw.stop)
        self.browser=await self.pw.chromium.launch(headless=True,executable_path=os.getenv('NEXUS_SOCIAL_CHROMIUM_PATH') or shutil.which('chromium'))
        self.addAsyncCleanup(self.browser.close)
        self.raw_page=await self.browser.new_page()
        # Render fixtures in-memory; no external or localhost navigation is required.
        self.page=SimpleNamespace(locator=self.raw_page.locator, evaluate=self.raw_page.evaluate, content=self.raw_page.content)

    async def fixture(self, body, status=200):
        async def goto(url, **kwargs):
            self.page.url=url
            await self.raw_page.set_content(body,wait_until='domcontentloaded')
            return SimpleNamespace(status=status)
        self.page.goto=goto

    async def test_tiktok_dynamic_links(self):
        await self.fixture('''<html><body><script>setTimeout(()=>{document.body.insertAdjacentHTML('beforeend','<a href="/@creator/video/1234567890123456789">video</a><a href="/@other/video/1234567890123456790">other</a>')},150)</script></body></html>''')
        rows=await read_profile(self.page,'tiktok','creator')
        self.assertEqual([x['id'] for x in rows],['1234567890123456789'])

    async def test_instagram_dynamic_grid(self):
        await self.fixture('''<html><head><link rel="canonical" href="https://www.instagram.com/creator/"></head><body><main><h2>creator</h2><article></article></main><aside><a href="/reel/suggested1/">recommendation</a></aside><script>setTimeout(()=>{document.querySelector('article').innerHTML='<a href="/reel/abcde123/">video</a>'},150)</script></body></html>''')
        rows=await read_profile(self.page,'instagram','creator')
        self.assertEqual([x['id'] for x in rows],['abcde123'])

    async def test_rate_limit(self):
        await self.fixture('blocked',429)
        with self.assertRaisesRegex(ProviderError,'429'): await read_profile(self.page,'tiktok','creator')

    async def test_login_required(self):
        await self.fixture('<main><a href="/reel/abcde123/">video</a><input type="password"></main>')
        with self.assertRaisesRegex(ProviderError,'login'): await read_profile(self.page,'instagram','creator')

class PublicPollTests(unittest.IsolatedAsyncioTestCase):
    async def test_rss_baseline_shared_and_dedup(self):
        import tempfile
        import time
        from pathlib import Path
        from test_social import S
        with tempfile.TemporaryDirectory() as folder:
            rows=[dict(id='r'+str(g),platform='tiktok',account='rss:https://rss.app/feeds/creator.xml',channel='123456789012345678',style={},initialized=False,seen=[]) for g in (1,2)]
            data={i:{S.KEY:[row]} for i,row in zip((1,2),rows)}
            bot=SimpleNamespace(guilds=[SimpleNamespace(id=i,owner_id=i) for i in (1,2)])
            service=S.Social(bot,lambda gid:data[gid],lambda:data,Path(folder)/'guild_configs.json',lambda _:None)
            service.sources.fetch=AsyncMock(return_value=[{'id':'old'}]);service.publish=AsyncMock()
            key=('tiktok','rss:https://rss.app/feeds/creator.xml')
            with patch.object(S,'rank_for',return_value=0):
                await service.poll()
                service.sources.fetch.assert_awaited_once();service.publish.assert_not_awaited()
                self.assertGreater(service.public_due[key]-time.monotonic(),118)
                await service.poll();service.sources.fetch.assert_awaited_once()
                service.public_due[key]=0
                service.sources.fetch.return_value=[{'id':'new'},{'id':'old'}]
                await service.poll();self.assertEqual(service.publish.await_count,2)
                service.public_due[key]=0;await service.poll();self.assertEqual(service.publish.await_count,2)
                service.public_due[key]=0;service.sources.fetch.side_effect=ProviderError('Navegador: HTTP 429')
                await service.poll()
                self.assertGreater(service.public_due[key]-time.monotonic(),298)
                self.assertTrue(all(row['seen']==['new','old'] for row in rows))
                self.assertIn('429',service.errors[(1,'r1')])
