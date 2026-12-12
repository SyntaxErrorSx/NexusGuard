import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import nexus_announcements as a
import nexus_commerce as c

class MonitorRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_restart_and_single_worker(self):
        bot=O(is_closed=lambda:False,nexus_promotion_args=(None,None,None,None))
        gate=asyncio.Event()
        async def worker(*args): await gate.wait()
        with patch.object(a,'promotion_worker',side_effect=worker):
            first=a.ensure_promotion_worker(bot)
            self.assertIs(first,a.ensure_promotion_worker(bot))
            gate.set(); await first; gate.clear()
            a.wake_worker(bot)
            second=bot.nexus_promotion_task
            self.assertIsNot(first,second)
            self.assertIs(second,a.ensure_promotion_worker(bot))
            gate.set(); await second
    async def test_ready_before_unrelated_initialization(self):
        bot=O(is_closed=lambda:False,is_ready=lambda:True,nexus_initialized=False,nexus_promotion_ready=True)
        called=asyncio.Event()
        async def process(*args): called.set()
        with patch.object(a,'process_promotion_queue',side_effect=process):
            task=asyncio.create_task(a.promotion_worker(bot,None,None,None))
            try: await asyncio.wait_for(called.wait(),1)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError): await task
    async def test_wait_for_restored_configuration(self):
        bot=O(is_closed=lambda:False,is_ready=lambda:True,nexus_initialized=False,nexus_promotion_ready=False)
        with patch.object(a,'process_promotion_queue',new_callable=AsyncMock) as process:
            task=asyncio.create_task(a.promotion_worker(bot,None,None,None))
            try:
                await asyncio.sleep(0)
                self.assertEqual(bot.nexus_promotion_health['state'],'waiting_init')
                process.assert_not_awaited()
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError): await task
    async def test_active_offer_survives_24_hour_downtime(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,'FILE',str(Path(tmp)/'ledger.json')):
            now=int(time.time()); d=c.load(); a.observe_ledger(d,now-172801)
            d['campaign']=dict(title='Navidad',enabled=True,start=now-172800,end=now+3600,discount=40,items=['bits200'])
            a.observe_ledger(d,now-172800);c.save(d)
            bot=O(guilds=[O(id=1,owner_id=2,owner='owner')])
            with patch.object(a,'candidates',return_value=['channel']),patch.object(a,'offer_embed',return_value='embed'),patch.object(a,'send',new_callable=AsyncMock,return_value=True) as send,patch.object(a.asyncio,'sleep',new_callable=AsyncMock):
                await a.process_promotion_queue(bot,lambda _: {},lambda _:None,lambda _:None)
                self.assertEqual(send.await_count,2)
                self.assertEqual(c.load()['last_price_notice']['sent'],2)
