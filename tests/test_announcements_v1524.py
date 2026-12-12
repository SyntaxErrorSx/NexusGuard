import unittest
from types import SimpleNamespace as O
from nexus_announcements import candidates, observe, observe_ledger
import nexus_commerce as c

class Channel:
    def __init__(self,i,name,public=True,writable=True,kind='text',category=''):
        self.id=i; self.name=name; self.public=public; self.writable=writable; self.position=i
        self.type=O(name=kind); self.category=O(name=category)
    def permissions_for(self,member):
        return O(view_channel=self.public if member=='everyone' else True,send_messages=self.writable,embed_links=True)

class AnnouncementTests(unittest.TestCase):
    def test_channel_priority_and_logs(self):
        channels=[Channel(1,'general'),Channel(2,'anuncios'),Channel(3,'audit'),Channel(4,'noticias',writable=False),Channel(5,'comunicados'),Channel(6,'staff',False),Channel(7,'chat',category='logs'),Channel(8,'logs-seguridad'),Channel(9,'privado',False)]
        g=O(me='bot',default_role='everyone',text_channels=channels,system_channel=channels[0])
        cfg={'audit_log_general':'5'}
        self.assertEqual([x.id for x in candidates(g,cfg,5,3)],[2,1])
        self.assertEqual([x.id for x in candidates(g,cfg,2,3,admin=True)],[6,2,1])
        self.assertEqual([x.id for x in candidates(g,{},5,3,5)],[2,1])
    def test_native_news(self):
        ch=Channel(9,'not-a-name',kind='news');g=O(me='bot',default_role='everyone',text_channels=[ch],system_channel=None)
        self.assertEqual(candidates(g,{}),[ch])
    def test_baseline_and_reductions(self):
        d={};p={'x':{'name':'X','total':100}}
        self.assertFalse(observe(d,p,{},1));self.assertFalse(observe(d,p,{},2))
        p['x']['total']=80
        self.assertTrue(observe(d,p,{'title':'Black Friday','end':30},3));self.assertEqual(d['price_notices'][0]['title'],'Black Friday')
        self.assertFalse(observe(d,p,{},4));self.assertEqual(len(d['price_notices']),1)
        p['x']['total']=120;self.assertFalse(observe(d,p,{},5))
        p['x']['enabled']=False;p['x']['total']=50;self.assertFalse(observe(d,p,{},6))
    def test_scheduled_campaign_and_effective_price(self):
        d={'catalog':{},'campaign':{}}
        observe_ledger(d,10)
        d['campaign']={'enabled':True,'title':'Navidad','start':20,'end':40,'discount':20,'items':['bits200']}
        self.assertFalse(observe_ledger(d,19));self.assertTrue(observe_ledger(d,20))
        self.assertEqual(d['price_notices'][0]['changes'],[{'key':'bits200','name':'200 NexusBits','old':199,'new':159}])
        self.assertFalse(observe_ledger(d,40));self.assertEqual(len(d['price_notices']),1)
    def test_no_notification_on_disabled_or_new_product(self):
        d={}; observe(d,{'x':{'name':'X','total':100}}, {},1)
        self.assertFalse(observe(d,{'x':{'name':'X','total':50,'enabled':False},'y':{'name':'Y','total':10}}, {},2))

if __name__=='__main__':unittest.main()
