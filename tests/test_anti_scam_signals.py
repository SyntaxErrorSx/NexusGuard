import unittest
from nexus_v142_security import text_risk

class ScamSignalTests(unittest.TestCase):
    def test_normal_creator_links_are_not_flagged(self):
        for body in ('Nuevo vídeo: https://www.youtube.com/watch?v=abc123', 'Mira mi perfil https://www.instagram.com/creator/'):
            self.assertFalse(text_risk(body)['es_scam'])

    def test_nitro_phishing_shortener_is_flagged(self):
        result=text_risk('FREE NITRO — verify your account now https://bit.ly/claim-now')
        self.assertTrue(result['es_scam'])
        self.assertIn('shortener_campaign', result['razones'])

    def test_userinfo_spoof_is_flagged(self):
        result=text_risk('Discord reward: login to claim https://discord.com@evil.example/login')
        self.assertTrue(result['es_scam'])
        self.assertIn('brand_spoof', result['razones'])

    def test_external_link_alone_is_not_flagged(self):
        self.assertFalse(text_risk('Documentación: https://example.org/guide')['es_scam'])

if __name__=='__main__':unittest.main()
