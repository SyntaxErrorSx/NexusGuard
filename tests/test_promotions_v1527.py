import tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch,AsyncMock
import nexus_commerce as c
import nexus_announcements as a

class Promotions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        p=patch.object(c,'FILE',str(Path(temp.name)/'ledger.json'));p.start();self.addCleanup(p.stop)
        self.now=int(time.time()); self.d=c.load()
    def campaign(self,title='Navidad',start=None):
        return dict(title=title,enabled=True,start=self.now-100 if start is None else start,end=self.now+3600,discount=20,items=['bits200'])
    def test_new_title_same_discount_and_no_repeat(self):
        self.d['campaign']=self.campaign('Black Friday')
        self.assertFalse(a.observe_ledger(self.d,self.now))
        self.d['campaign']['title']='Navidad'
        self.assertTrue(a.observe_ledger(self.d,self.now))
        self.assertEqual(self.d['price_notices'][0]['changes'][0]['new'],159)
        self.assertFalse(a.observe_ledger(self.d,self.now))
    def test_manual_once_and_only_active(self):
        with self.assertRaises(ValueError):a.announce_campaign(self.d,self.now)
        self.d['campaign']=self.campaign();a.observe_ledger(self.d,self.now)
        self.assertTrue(a.announce_campaign(self.d,self.now))
        self.d['price_notices']=[]
        with self.assertRaises(ValueError):a.announce_campaign(self.d,self.now)
    async def test_owner_api(self):
        self.d['campaign']=self.campaign();c.save(self.d)
        with patch.object(c,'owner',side_effect=PermissionError):
            with self.assertRaises(PermissionError):await c.action(None,'123456789012345678',{'action':'announce_campaign'})
        with patch.object(c,'owner'):
            result=await c.action(None,'123456789012345678',{'action':'announce_campaign'})
            self.assertTrue(result['notice_queued'])
    async def test_deferred_target_retried_without_duplicate_owner(self):
        self.d['campaign']=self.campaign();a.observe_ledger(self.d,self.now);a.announce_campaign(self.d,self.now);c.save(self.d)
        guild=O(id=1,owner_id=2,owner='owner');bot=O(guilds=[guild]);args=(bot,lambda _: {},lambda _:None,lambda _:None)
        with patch.object(a,'candidates',return_value=['channel']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
            send.side_effect=[a.DeliveryDeferred(60),True]
            await a.process_promotion_queue(*args)
            row=c.load()['price_notices'][0];self.assertEqual(row['attempted'],['u:2']);self.assertIn('g:1',row['retry_at'])
            await a.process_promotion_queue(*args);self.assertEqual(send.await_count,2)
            d=c.load();d['price_notices'][0]['retry_at']['g:1']=0;c.save(d)
            send.side_effect=[True];await a.process_promotion_queue(*args)
            self.assertEqual(send.await_count,3);self.assertFalse(c.load()['price_notices'])
    async def test_superseded_campaign_not_sent(self):
        self.d['campaign']=self.campaign('Black Friday');a.observe_ledger(self.d,self.now);a.announce_campaign(self.d,self.now);self.d['campaign']['title']='Navidad';c.save(self.d)
        with patch.object(a,'candidates',return_value=[]):
            await a.process_promotion_queue(O(guilds=[]),lambda _: {},lambda _:None,lambda _:None)
        self.assertEqual([x['title'] for x in c.load()['price_notices']],['Navidad'])

    async def test_discount_20_to_50_via_owner_api(self):
        self.d['campaign']=self.campaign();a.observe_ledger(self.d,self.now);c.save(self.d)
        payload=dict(self.d['campaign'],action='campaign',discount=50)
        with patch.object(c,'owner'):
            result=await c.action(None,'123456789012345678',payload)
            self.assertTrue(result['notice_queued'])
            status=await c.action(None,'123456789012345678',{'action':'notice_status'})
            self.assertEqual(status['queued'],1)
        change=c.load()['price_notices'][0]['changes'][0]
        self.assertEqual((change['old'],change['new']),(159,100))
    async def test_no_channel_visible_in_summary(self):
        self.d['campaign']=self.campaign();a.observe_ledger(self.d,self.now);a.announce_campaign(self.d,self.now);c.save(self.d)
        bot=O(guilds=[O(id=1,owner_id=2,owner='owner')])
        with patch.object(a,'candidates',return_value=[]),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock,return_value=True),patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
            await a.process_promotion_queue(bot,lambda _: {},lambda _:None,lambda _:None)
        last=a.notice_summary(c.load())['last'];self.assertEqual((last['sent'],last['failed']),(1,1))
