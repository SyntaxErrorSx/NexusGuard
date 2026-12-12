import unittest,base64,io
from pathlib import Path
from types import SimpleNamespace as NS
from PIL import Image
from nexus_v142_guard import credential_kind,redact,change_config,custom_risk,suffix_risk,scam_config
from nexus_v142_security import image_bait,text_risk,matches_image

class PatchTests(unittest.TestCase):
    def test_supplied_credentials(self):
        samples=['test_api_key_9f8e7d6c5b4a3f2e1d0c9b8a','sk-proj-fake'+'0'*45,'sk_test_51P'+'0'*20+'fakekey','AIzaSyFakeKeyForTestingPurposes000000000','AKIAIOSFODNN7EXAMPLE']
        for s in samples:
            with self.subTest(s=s):self.assertTrue(credential_kind(s));self.assertNotIn(s,redact(s))
    def test_optional_generic(self):
        for s,flag in [('abcd1234'*4,'protect_generic'),('550e8400-e29b-41d4-a716-44665544000','protect_uuid'),('550e8400-e29b-41d4-a716-446655440000','protect_uuid')]:
            self.assertIsNone(credential_kind(s));self.assertTrue(credential_kind(s,{flag:True}));self.assertNotIn(s,redact(s))
    def test_no_plain_numeric_ids(self):self.assertIsNone(credential_kind('1'*32,{'protect_generic':True}))
    def test_domain_suffix(self):
        c={};change_config(c,{'action':'save','enabled':True,'credential':True,'generic':True,'uuid':True,'domains':['.vercel.app','.netlify.app'],'phrases':[]})
        self.assertEqual(scam_config(c)['domains'],['.vercel.app','.netlify.app']);self.assertTrue(custom_risk('https://foo.vercel.app/path',c));self.assertTrue(suffix_risk('foo.netlify.app',c));self.assertTrue(custom_risk('https://vercel.app',c));self.assertFalse(custom_risk('https://evil-vercel.app',c));self.assertFalse(custom_risk('https://vercel.app.example.org',c));self.assertTrue(scam_config(c)['uuid'])
    def test_reported_domain(self):self.assertTrue(custom_risk('dicsordgifts.one',{}))
    def test_image_bait(self):
        a=NS(content_type=None,filename='image.png');self.assertTrue(image_bait('Nitro gratis',[a]));self.assertFalse(image_bait('¿Existe Nitro gratis?',[a]));self.assertFalse(image_bait('Nitro gratis',[]));self.assertFalse(image_bait('foto',[a]))
    def test_phishing(self):self.assertTrue(text_risk('Nitro gratis https://gift.example')['es_scam']);self.assertFalse(text_risk('Nitro gratis https://discord.com')['es_scam']);self.assertFalse(text_risk('https://foo.vercel.app')['es_scam'])
    def test_reference(self):self.assertTrue(matches_image(Path('static/scam-examples/example-4.png').read_bytes()))
    def test_reference_upload(self):
        c={};raw=Path('static/scam-examples/example-4.png').read_bytes();change_config(c,{'action':'image_add','data':base64.b64encode(raw).decode()});self.assertTrue(matches_image(raw,c['scam_custom_images']));change_config(c,{'action':'image_remove','index':0});self.assertEqual(c['scam_custom_images'],[])
    def test_gif(self):
        with Image.open('static/level-up-v143.gif') as im:self.assertEqual(im.format,'GIF');self.assertGreater(im.n_frames,1)
if __name__=='__main__':unittest.main()
