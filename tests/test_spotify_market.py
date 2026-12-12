import os
import unittest
from unittest.mock import patch
from nexus_integrations import lookup, IntegrationError

class SpotifyMarketTests(unittest.TestCase):
    def test_market(self):
        song={'name':'Track','artists':[{'name':'Artist'}],'external_urls':{'spotify':'https://open.spotify.com/track/test'}}
        for market in ('CO','MX'):
            with patch.dict(os.environ,{'SPOTIFY_CLIENT_ID':'test','SPOTIFY_CLIENT_SECRET':'test','SPOTIFY_MARKET':market}),patch('nexus_integrations.fetch',side_effect=[{'access_token':'test'},{'tracks':{'items':[song]}}]) as fetch:
                self.assertEqual(lookup('spotify','Track').title,'Resultados de Spotify')
                self.assertEqual(fetch.call_args.kwargs['params']['market'],market)
    def test_missing_credentials(self):
        with patch.dict(os.environ,{},clear=True),patch('nexus_integrations.fetch') as fetch:
            with self.assertRaises(IntegrationError):lookup('spotify','Track')
            fetch.assert_not_called()
