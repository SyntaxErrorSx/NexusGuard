import unittest, tempfile, base64
from pathlib import Path
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace as NS
from nexus_v142_guard import credential_kind, redact, custom_risk, change_config, global_action, protect_message, scam_config
from nexus_v142_security import matches_image

class GuardTests(unittest.TestCase):
    def test_credential_and_redaction(self):
        value='api_key = '+('X'*32)
        self.assertTrue(credential_kind(value));self.assertNotIn('X'*32,redact(value))
        self.assertIsNone(credential_kind('Please do not share your API key'))
    def test_rules(self):
        cfg={};change_config(cfg,{'action':'save','enabled':True,'credential':True,'domains':['https://blocked.example/test'],'phrases':['fake reward message']})
        self.assertTrue(custom_risk('https://sub.blocked.example/path',cfg));self.assertFalse(custom_risk('https://blocked.example.safe.org',cfg));self.assertTrue(custom_risk('FAKE REWARD MESSAGE',cfg))
        self.assertTrue(scam_config(cfg)['credential'])
        with self.assertRaises(ValueError):change_config(cfg,{'action':'save','enabled':True,'credential':True,'domains':['localhost'],'phrases':[]})
    def test_image(self):
        raw=Path('static/scam-examples/example-1.png').read_bytes();self.assertTrue(matches_image(raw))
        cfg={};change_config(cfg,{'action':'image_add','data':base64.b64encode(raw).decode()});self.assertEqual(len(cfg['scam_custom_images']),1)
        change_config(cfg,{'action':'image_remove','index':0});self.assertEqual(cfg['scam_custom_images'],[])
    def test_owner_and_persistence(self):
        with tempfile.TemporaryDirectory() as d,patch('nexus_v142_guard.GLOBAL_FILE',str(Path(d)/'bans.json')):
            with self.assertRaises(PermissionError):global_action(3,{'action':'list'},[1])
            target='123456789012345678';global_action(1,{'action':'ban','id':target,'reason':'Test reason'},[1]);self.assertEqual(global_action(1,{'action':'list'},[1])['rows'][0]['reason'],'Test reason');self.assertEqual(global_action(1,{'action':'remove','id':target},[1])['rows'],[])
    def test_legal_and_owner_routes(self):
        from dashboard import app
        c=app.test_client();self.assertEqual(c.get('/terminos').status_code,200);self.assertEqual(c.get('/privacidad.html').headers['Location'],'/privacidad');self.assertEqual(c.get('/api/v142/global').status_code,401)
        with patch('dashboard.current',return_value={'profile':{'id':'123456789012345678'},'csrf':'x'}),patch('config.OWNER_IDS',[]):self.assertEqual(c.get('/api/v142/global').status_code,403)

class MessageTests(unittest.IsolatedAsyncioTestCase):
    async def test_delete_no_secret_in_notice(self):
        m=NS(content='api_key='+('X'*32),delete=AsyncMock(),author=NS())
        with patch('nexus_v142_guard.send_notice',new_callable=AsyncMock) as n:
            self.assertTrue(await protect_message(m,{'protectuser':True}));m.delete.assert_awaited_once();self.assertNotIn('X'*32,str(n.call_args))
