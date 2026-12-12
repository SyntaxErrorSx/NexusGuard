import unittest
from unittest.mock import patch
from dashboard_fields import validate_patch
from nexus_integrations import lookup,IntegrationError
class DashboardTests(unittest.TestCase):
    def test_patch(self):
        self.assertEqual(validate_patch({'ai_enabled':False,'welcome_channel':'123456789012345678','palabras_prohibidas':['Spam','spam']}),{'ai_enabled':False,'welcome_channel':123456789012345678,'palabras_prohibidas':['spam']})
    def test_forbidden(self):
        for data in ({'owner':True},{'anti_alts':'false'},{'anti_alts_umbral':101},{'welcome_message':'{user.__class__}'},{'goodbye_message':'{mencion}'},{'welcome_image_url':'javascript:alert(1)'},{'ai_response_mode':'other'}):
            with self.subTest(data=data), self.assertRaises(ValueError): validate_patch(data)
    @patch('nexus_integrations.fetch')
    def test_github(self,f):
        f.return_value={'full_name':'org/repo','html_url':'https://github.com/org/repo','stargazers_count':3}
        self.assertEqual(lookup('github','org/repo')[0],'org/repo')
        f.assert_called_once()
    @patch('nexus_integrations.fetch')
    def test_no_arbitrary_hosts(self,f):
        with self.assertRaises(IntegrationError): lookup('tiktok','https://localhost/video/1')
        with self.assertRaises(IntegrationError): lookup('github','../../etc/passwd')
        f.assert_not_called()
    @patch('nexus_integrations.fetch')
    def test_roblox(self,f):
        f.return_value={'data':[{'name':'TestUser','displayName':'Test','id':123}]}
        self.assertEqual(lookup('roblox','TestUser')[2],'https://www.roblox.com/users/123/profile')
    @patch('nexus_integrations.fetch')
    def test_minecraft(self,f):
        f.return_value={'name':'Player','id':'uuid'}
        self.assertIn('uuid',lookup('minecraft','Player')[1])
    @patch('nexus_integrations.fetch')
    def test_tiktok(self,f):
        f.return_value={'title':'Test','author_name':'Creator'}
        self.assertIn('Creator',lookup('tiktok','https://www.tiktok.com/@creator/video/123')[1])
    @patch('nexus_integrations.fetch')
    @patch.dict('os.environ',{'SPOTIFY_CLIENT_ID':'mock','SPOTIFY_CLIENT_SECRET':'mock'})
    def test_spotify(self,f):
        f.side_effect=[{'access_token':'mock'},{'tracks':{'items':[{'name':'Track','artists':[{'name':'Artist'}],'external_urls':{'spotify':'https://open.spotify.com/track/test'}}]}}]
        self.assertIn('Artist',lookup('spotify','Track')[1])
    @patch('nexus_integrations.fetch')
    @patch.dict('os.environ',{'META_OEMBED_TOKEN':'mock'})
    def test_instagram(self,f):
        f.return_value={'title':'Public post','author_name':'Creator'}
        self.assertIn('Creator',lookup('instagram','https://www.instagram.com/p/test/')[1])
if __name__=='__main__':unittest.main()
