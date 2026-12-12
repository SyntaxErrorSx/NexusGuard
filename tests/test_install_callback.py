"""Regression tests for install redirects versus OAuth login."""
import unittest
from unittest.mock import patch, Mock
import time
import dashboard as d

GUILD = '123456789012345678'

class InstallCallbackTests(unittest.TestCase):
    def setUp(self):
        self.client = d.app.test_client()
        self.addCleanup(patch.stopall)
        self.token = patch.object(d, 'oauth_token').start()
        self.current = patch.object(d, 'current', return_value=None).start()
        patch.object(d, 'render_template', return_value='error').start()

    def set_session(self, **values):
        with self.client.session_transaction() as s:
            s.update(values)

    def assert_dashboard(self, **query):
        r = self.client.get('/callback', query_string=query)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.location, '/dashboard')
        self.token.assert_not_called()

    def test_install_without_state(self):
        self.assert_dashboard(guild_id=GUILD, permissions='8')
        with self.client.session_transaction() as s:
            self.assertNotIn('sid', s)

    def test_install_code_not_exchanged(self):
        self.set_session(sid='existing')
        self.assert_dashboard(guild_id=GUILD, permissions='8', code='install-code')
        with self.client.session_transaction() as s:
            self.assertEqual(s['sid'], 'existing')

    def test_install_preserves_pending_login(self):
        self.set_session(state='pending', state_at=time.time())
        self.assert_dashboard(guild_id=GUILD)
        with self.client.session_transaction() as s:
            self.assertEqual(s['state'], 'pending')

    def test_existing_session_return_without_guild(self):
        self.current.return_value = {'profile': {'id': GUILD}}
        self.set_session(sid='existing')
        self.assert_dashboard(code='unbound')

    def test_anonymous_code_only_rejected(self):
        self.assertEqual(self.client.get('/callback?code=unbound').status_code, 400)
        self.token.assert_not_called()

    def test_invalid_state_rejected_even_with_guild(self):
        self.set_session(state='expected', state_at=time.time())
        r = self.client.get('/callback', query_string={'guild_id': GUILD, 'state': 'wrong', 'code': 'fake'})
        self.assertEqual(r.status_code, 400)
        self.token.assert_not_called()

    def test_expired_login_rejected(self):
        self.set_session(state='expected', state_at=time.time()-601)
        self.assertEqual(self.client.get('/callback?state=expected&code=fake').status_code, 400)
        self.token.assert_not_called()

    def test_foreign_issuer_rejected(self):
        self.assertEqual(self.client.get('/callback', query_string={'guild_id': GUILD, 'iss': 'https://example.org'}).status_code, 400)
        self.token.assert_not_called()

    def test_cancelled_return_rejected(self):
        self.assertEqual(self.client.get('/callback', query_string={'guild_id': GUILD, 'error': 'access_denied'}).status_code, 400)
        self.token.assert_not_called()

    def test_valid_login_reaches_exchange(self):
        from werkzeug.exceptions import ServiceUnavailable
        self.token.side_effect = ServiceUnavailable()
        self.set_session(state='expected', state_at=time.time())
        self.assertEqual(self.client.get('/callback?state=expected&code=fake').status_code, 503)
        self.token.assert_called_once_with({'grant_type':'authorization_code','code':'fake','redirect_uri':d.REDIRECT})
        with self.client.session_transaction() as s:
            self.assertNotIn('state', s)

if __name__ == '__main__':
    unittest.main()
