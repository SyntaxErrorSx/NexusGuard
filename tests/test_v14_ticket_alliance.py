import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import discord
from discord.ext import commands
import nexus_v12 as v


def emoji(id, animated=False, available=True, usable=True):
    return NS(id=id, name='test'+str(id), animated=animated, available=available, is_usable=lambda:usable)

class TicketButtons(unittest.TestCase):
    def setUp(self):
        self.g=NS(emojis=[emoji(100),emoji(101,True),emoji(102,available=False),emoji(103,usable=False)])
    def test_custom_emojis(self):
        self.assertEqual(v.validate_ticket_buttons([' A ','B','C'],['100','101',''],self.g),(['A','B','C'],['100','101','']))
        self.assertEqual(list(v.ticket_emojis(self.g)),['100','101'])
    def test_wrong_server_unusable_and_missing_emoji(self):
        for value in ['999','102','103','<a:test:101>']:
            with self.subTest(value=value), self.assertRaises(ValueError):v.validate_ticket_buttons(['A'],[value],self.g)
    def test_limits(self):
        for labels,emojis in [([],[]),(['X']*11,['']*11),(['A'],[]),(['  '],['']),(['X'*61],[''])]:
            with self.subTest(labels=labels),self.assertRaises(ValueError):v.validate_ticket_buttons(labels,emojis,self.g)
        self.assertEqual(len(v.validate_ticket_buttons(['X']*10,['']*10,self.g)[0]),10)
    def test_migrate_and_downgrade(self):
        cfg={'v12_tickets':{'labels':['A','B','C','D'],'button_emojis':['100','101','','100']}}
        self.assertEqual(v.tickets_config(cfg,1)['button_emojis'],['100','101','','100'])
        self.assertEqual(v.tickets_config(cfg,0)['labels'],v.DEFAULT_LABELS)
        self.assertEqual(v.tickets_config(cfg,0)['button_emojis'],['']*3)
        self.assertEqual(v.tickets_config({'v12_tickets':{'labels':['A']}},1)['button_emojis'],[''])
        self.assertEqual(len(cfg['v12_tickets']['labels']),4)
    def test_old_panel(self):
        msg=NS(components=[NS(children=[NS(custom_id='nexus:v12:ticket:0',label='Support')])])
        self.assertTrue(v.ticket_button_matches(msg,0,'Support'))
        self.assertFalse(v.ticket_button_matches(msg,0,'Other'))
        self.assertFalse(v.ticket_button_matches(msg,1,'Support'))

class Integration(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_slots_and_animation(self):
        bot=commands.Bot(command_prefix='!',intents=discord.Intents.none())
        bot.tree.add_command(discord.app_commands.Group(name='bot',description='Bot'))
        v.install(bot,lambda _: {},lambda:{},'unused',lambda _:None,lambda:{},lambda:None)
        callbacks=bot.extra_events['on_ready']
        await next(c for c in callbacks if c.__name__=='register_views')()
        views=bot.persistent_views
        self.assertTrue(any(len(x.children)==10 for x in views))
        em=discord.PartialEmoji(name='sparkle',id=123456789012345678,animated=True)
        panel=v.TicketView(bot,['A']*10,[em]*10)
        self.assertEqual(len(panel.to_components()),2)
        self.assertTrue(panel.to_components()[1]['components'][4]['emoji']['animated'])
        i=NS(guild=NS(id=1),user=NS(bot=False),response=NS(defer=AsyncMock()),followup=NS(send=AsyncMock()),message=NS(components=[]))
        with patch('nexus_v12.rank',return_value=0):await panel.open_ticket(i,9)
        i.followup.send.assert_awaited_once()
        await bot.close()
    async def test_alliance_send_modes(self):
        for fmt in ('text','embed'):
            with self.subTest(fmt=fmt):
                cfg={'v12_alliance_channel':'123','v12_alliance_format':fmt};records={}
                c=NS(permissions_for=lambda _:NS(view_channel=True,send_messages=True,embed_links=True,attach_files=True),send=AsyncMock())
                g=NS(id=999,me=object(),get_channel=lambda _:c)
                b=NS(v12_get_cfg=lambda _:cfg,v12_alliances=lambda:records,v12_save_alliances=lambda:None)
                with patch('nexus_v12.rank',return_value=3),patch('nexus_privacy.staff_allowed',return_value=True),patch('discord.TextChannel',NS),patch('nexus_ui.banner',return_value={}):
                    await v.manage(b,g,NS(id=1),{'action':'alliance_add','server_id':'123456789012345678','name':'Aliado','description':'@everyone Texto','invite':'https://discord.gg/demo'})
                kw=c.send.await_args.kwargs
                self.assertFalse(kw['allowed_mentions'].everyone)
                if fmt=='text':self.assertEqual(kw['content'],'Aliado\n@everyone Texto\nhttps://discord.gg/demo');self.assertNotIn('embed',kw)
                else:self.assertIn('Aliado',kw['embed'].description);self.assertNotIn('content',kw)
                self.assertEqual(len(records[999]),1)
