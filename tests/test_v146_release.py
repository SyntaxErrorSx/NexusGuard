import unittest, ast
from pathlib import Path
from PIL import Image
from nexus_social_public import parse_public
from nexus_social_sources import normalize,event,ProviderError
from nexus_ai_review import link_metadata,verdict,image_bytes
from nexus_v142_security import matches_image
from dashboard_fields import validate_patch,FIELDS
class ReleaseTests(unittest.TestCase):
 def test_public_normalize(self):
  self.assertEqual(normalize('tiktok','public:@Creator'),'public:creator')
  for bad in ['public:https://evil.example','public:../foo','public:..']:
   with self.assertRaises(ValueError):normalize('instagram',bad)
 def test_tiktok_ownership(self):
  html='<a href="/@creator/video/1234567890123456789">ok</a><a href="/@other/video/1234567890123456788">no</a>'
  self.assertEqual([x['id'] for x in parse_public('tiktok','creator',html)],['1234567890123456789'])
 def test_public_empty_error(self):
  with self.assertRaises(ProviderError):parse_public('instagram','creator','<html>Login</html>')
 def test_instagram_profile(self):
  html='<script>{"username":"creator"}</script><a href="/reel/abcde123/">reel</a>'
  self.assertEqual(parse_public('instagram','creator',html)[0]['url'],'https://www.instagram.com/reel/abcde123/')
 def test_publish_time(self):
  e=event('youtube','abc','test','','https://www.youtube.com/watch?v=abcdefghijk','test',published='2026-11-27T12:00:00Z')
  self.assertEqual(e['published'],1795780800)
 def test_review_privacy(self):
  self.assertEqual(link_metadata('https://example.org/secret?token=abc#private'),['example.org'])
  self.assertEqual(verdict('{"risk":"high","category":"phishing"}'),'phishing')
  self.assertIsNone(verdict('{"risk":"low","category":"phishing"}'));self.assertIsNone(verdict('bad'))
 def test_scam_reference(self):
  self.assertTrue(matches_image(Path('static/scam-examples/example-5.png').read_bytes()))
 def test_gif(self):
  with Image.open('assets/ia_detected_v146.gif') as im:self.assertEqual(im.format,'GIF');self.assertGreater(im.n_frames,1)
 def test_settings(self):
  self.assertTrue(validate_patch({'games_enabled':True,'games_channel':'123456789012345678','games_guess':True})['games_enabled'])
  self.assertIn('ai_review_media',FIELDS)
  with self.assertRaises(ValueError):validate_patch({'games_enabled':'true'})
 def test_scam_warning_timeout(self):
  root=ast.parse(Path('bot.py').read_text());fn=next(n for n in root.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='manejar_scam');self.assertIn("'delete_after': 10",ast.unparse(fn))
