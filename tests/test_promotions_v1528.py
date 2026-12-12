import asyncio,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock,patch
import nexus_announcements as a
import nexus_commerce as c

class RetryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        p=patch.object(c,'FILE',str(Path(tmp.name)/'ledger.json'));p.start();self.addCleanup(p.stop)
        now=int(time.time());d=c.load();d['campaign']=dict(title='Navidad',enabled=True,start=now-20,end=now+300,discount=50,items=['bits200'])
        a.observe_ledger(d,now);a.announce_campaign(d,now);c.save(d)
        self.bot=O(guilds=[O(id=1,owner_id=2,owner='owner')],nexus_promotion_wake=asyncio.Event())
        self.args=(self.bot,lambda _: {},lambda _:None,lambda _:None)
    async def test_rejected_owner_retry_only(self):
        with patch.object(a,'candidates',return_value=['channel']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
            send.side_effect=[True,a.DeliveryRejected(403,50007)]
            await a.process_promotion_queue(*self.args)
            d=c.load();self.assertEqual(d['last_price_notice']['reasons'],{'g:1':'sent','u:2':'HTTP 403 / Discord 50007'})
            self.assertTrue(a.announce_campaign(d));c.save(d)
            send.reset_mock();send.side_effect=[True]
            await a.process_promotion_queue(*self.args)
            self.assertEqual(send.await_count,1);self.assertEqual(send.await_args.args[0],'owner')
            self.assertEqual(c.load()['last_price_notice']['sent'],2)
            with self.assertRaises(ValueError):a.announce_campaign(c.load())
    async def test_rejected_first_channel_fallback(self):
        with patch.object(a,'candidates',return_value=['first','second']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
            send.side_effect=[a.DeliveryRejected(403,50013),True,True]
            await a.process_promotion_queue(*self.args)
            self.assertEqual([x.args[0] for x in send.await_args_list],['first','second','owner'])
            self.assertEqual(c.load()['last_price_notice']['sent'],2)
    async def test_existing_queue_wakes_without_duplicate(self):
        with patch.object(c,'owner'):
            await c.action(self.bot,'123456789012345678',{'action':'announce_campaign'})
        self.assertTrue(self.bot.nexus_promotion_wake.is_set())
        self.assertEqual(len(c.load()['price_notices']),1)
    async def test_ambiguous_delivery_not_repeated(self):
        with patch.object(a,'candidates',return_value=['channel']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
            send.side_effect=[a.DeliveryRejected(500),True]
            await a.process_promotion_queue(*self.args)
            self.assertEqual(c.load()['last_price_notice']['unknown'],1)
            with self.assertRaises(ValueError):a.announce_campaign(c.load())
    def test_stopped_worker_visible(self):
        self.assertEqual(a.notice_summary(c.load(),self.bot)['worker']['state'],'stopped')
