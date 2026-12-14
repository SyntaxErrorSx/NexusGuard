import unittest
from types import SimpleNamespace
from nexus_arcade import blocked_reason
from nexus_premium_features import nickname_matches

class DuelIdentityHotfix(unittest.TestCase):
    def setUp(self):
        self.cfg=dict(games_enabled=True,games_competitive=True,games_poker=True,games_channel=123)
    def test_enabled(self):
        self.assertIsNone(blocked_reason(self.cfg,123,'poker'))
        self.assertIsNone(blocked_reason(self.cfg,'123','poker'))
    def test_flags(self):
        for flag,word in [('games_enabled','Minigames activos'),('games_competitive','Duelos competitivos'),('games_poker','Póker')]:
            self.assertIn(word,blocked_reason(dict(self.cfg,**{flag:False}),123,'poker'))
    def test_channel(self):
        self.assertIn('<#123>',blocked_reason(self.cfg,456,'poker'))
        self.assertIn('Selecciona',blocked_reason(dict(self.cfg,games_channel=None),123,'poker'))
    def test_security(self):
        for key in ('raid_mode','lockdown_mode','emergency_mode'):
            self.assertIn('seguridad',blocked_reason(dict(self.cfg,**{key:True}),123,'poker'))
        self.assertIn('mantenimiento',blocked_reason(self.cfg,123,'poker',True))
    def test_nick_confirmation(self):
        self.assertTrue(nickname_matches(SimpleNamespace(nick='𝕹𝖊𝖝𝖚𝖘'),'𝕹𝖊𝖝𝖚𝖘'))
        self.assertFalse(nickname_matches(SimpleNamespace(nick='Nexus'),'𝕹𝖊𝖝𝖚𝖘'))
        self.assertTrue(nickname_matches(SimpleNamespace(nick=None),None))
        self.assertTrue(nickname_matches(SimpleNamespace(nick=''),None))
        self.assertFalse(nickname_matches(None,None))
