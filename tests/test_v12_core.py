import unittest, tempfile, os
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import patch
from nexus_v12 import violation, filter_config, domain, invite_code, tickets_config, create_backup, DEFAULT_LABELS
from nexus_premium_features import QUOTAS
from dashboard_fields import validate_patch
from nexus_storage import table_for, read_json

class V12(unittest.TestCase):
    def test_free_filters(self):
        cfg={'anti_links':True,'anti_invite':True,'link_mode':'allow','link_domains':['youtube.com'],'invite_mode':'allow','invite_codes':['ABC']}
        self.assertEqual(violation('https://youtube.com/watch?v=1',cfg,0)[1],'antilinks')
        self.assertEqual(violation('discord.gg/ABC',cfg,0)[1],'antiinvite')
        self.assertIsNone(violation('https://youtube.com discord.gg/ABC',cfg,0,staff=True))
    def test_premium_filters(self):
        cfg={'anti_links':True,'anti_invite':True,'link_mode':'allow','link_domains':['youtube.com'],'invite_mode':'allow','invite_codes':['ABC']}
        self.assertIsNone(violation('https://www.youtube.com/watch?v=1',cfg,1))
        self.assertIsNone(violation('https://sub.youtube.com/a',cfg,1))
        self.assertEqual(violation('https://youtube.com.bad.example/a',cfg,1)[1],'antilinks')
        self.assertEqual(violation('https://bad.example/?q=youtube.com',cfg,1)[1],'antilinks')
        self.assertIsNone(violation('discord.gg/ABC',cfg,1))
        self.assertEqual(violation('discord.gg/abc',cfg,1)[1],'antiinvite')
    def test_deny_lists(self):
        cfg={'anti_links':True,'anti_invite':True,'link_mode':'deny','link_domains':['bad.example'],'invite_mode':'deny','invite_codes':['bad']}
        self.assertIsNone(violation('good.example discord.gg/good',cfg,4))
        self.assertEqual(violation('bad.example',cfg,4)[1],'antilinks')
        self.assertEqual(violation('discord.com/invite/bad',cfg,4)[1],'antiinvite')
    def test_independent_switches(self):
        self.assertIsNone(violation('https://example.com',{'anti_links':False},0))
        self.assertIsNone(violation('discord.gg/ABC',{'anti_invite':False},0))
        a={'anti_links':True};b={'anti_links':False}
        self.assertIsNotNone(violation('www.example.com',a,0));self.assertIsNone(violation('www.example.com',b,0))
        self.assertIsNone(violation('correo user@example.com',a,0))
        self.assertIsNotNone(violation('https://127.0.0.1:8000',a,0))
        self.assertEqual(violation('https://notdiscord.gg/ABC',a,0)[1],'antilinks')
    def test_canonical_input(self):
        self.assertEqual(domain('https://www.YouTube.com/@Example'),'youtube.com')
        self.assertEqual(invite_code('https://discord.gg/AbC'),'AbC')
        self.assertEqual(validate_patch({'link_domains':['www.YOUTUBE.COM','youtube.com'],'invite_codes':['AbC']}),{'link_domains':['youtube.com'],'invite_codes':['AbC']})
        for val in ('https://localhost','javascript:alert(1)','bad'):
            with self.assertRaises(ValueError):domain(val)
    def test_no_mutation_or_shared_lists(self):
        raw={'link_domains':['example.com'],'link_mode':'allow'}
        data=filter_config(raw,4);data['link_domains'].append('other.com')
        self.assertEqual(raw['link_domains'],['example.com']);self.assertEqual(filter_config(raw,0)['link_domains'],[])
    def test_quotas(self):
        self.assertEqual(QUOTAS[1],(1,1,1));self.assertEqual(QUOTAS[2],(5,5,2));self.assertEqual(QUOTAS[3],(10,10,2));self.assertEqual(QUOTAS[4],(100,100,5))
    def test_ticket_downgrade(self):
        cfg={'v12_tickets':{'channel':'123','labels':['A','B','C'],'title':'Custom','banner':'https://example.com/banner.gif','upload':'abc'}}
        self.assertEqual(tickets_config(cfg,1)['labels'],['A','B','C']);self.assertTrue(tickets_config(cfg,1)['has_upload'])
        self.assertEqual(tickets_config(cfg,0)['labels'],DEFAULT_LABELS);self.assertFalse(tickets_config(cfg,0)['has_upload']);self.assertEqual(tickets_config(cfg,0)['channel'],'123')
    def test_backup_scope_and_retention(self):
        g=O(id=123,name='A',roles=[],channels=[])
        with tempfile.TemporaryDirectory() as td:
            old=os.getcwd();os.chdir(td)
            try:
                for _ in range(6):create_backup(g)
                self.assertEqual(len(read_json('v12_backup_123.json',[])),5)
                self.assertEqual(table_for('v12_backup_123.json'),'ng_backups')
                self.assertFalse(Path('backup_123.json').exists())
                self.assertEqual(read_json('v12_backup_123.json',[])[0]['guild_id'],'123')
            finally:os.chdir(old)
