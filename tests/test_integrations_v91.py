import os
import unittest
from unittest.mock import patch
from nexus_integrations import lookup, integration_enabled, IntegrationError

class IntegrationV91Tests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_availability(self):
        self.assertFalse(integration_enabled('spotify'))
        self.assertFalse(integration_enabled('instagram'))
        self.assertTrue(integration_enabled('roblox'))
        from dashboard import app
        client=app.test_client()
        html=client.get('/').get_data(as_text=True)
        self.assertEqual(html.count('Desactivado '),2)
        self.assertEqual(html.count('Disponible '),6)
        self.assertIn('https://crimsonguard.onrender.com/static/share-banner.jpg',html)
        response=client.get('/static/share-banner.jpg')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,'image/jpeg')
        response.close()

    @patch.dict(os.environ, {'SPOTIFY_CLIENT_ID':'test','SPOTIFY_CLIENT_SECRET':'test','META_OEMBED_TOKEN':'test'},clear=True)
    def test_configured(self):
        self.assertTrue(integration_enabled('spotify'))
        self.assertTrue(integration_enabled('instagram'))

    @patch('nexus_integrations.fetch')
    def test_roblox_profile(self,f):
        def fake(url,**kwargs):
            if url.endswith('/usernames/users'): return {'data':[{'id':123,'name':'Player','displayName':'Display'}]}
            if url.endswith('/friends/count'): return {'count':23}
            if url.endswith('/followers/count'): return {'count':1000}
            if url.endswith('/followings/count'): return {'count':0}
            if url.endswith('/avatar-headshot'): return {'data':[{'state':'Completed','imageUrl':'https://tr.rbxcdn.com/example.png'}]}
            return {'created':'2020-01-02T00:00:00Z','description':'Hola','displayName':'Display'}
        f.side_effect=fake
        r=lookup('roblox','Player')
        self.assertEqual(r.thumbnail,'https://tr.rbxcdn.com/example.png')
        self.assertIn('**Amigos / conexiones:** 23',r.description)
        self.assertIn('**Seguidores:** 1.000',r.description)
        self.assertIn('**Siguiendo:** 0',r.description)
        self.assertIn('2020-01-02',r.description)

    @patch('nexus_integrations.fetch')
    def test_roblox_partial(self,f):
        def fake(url,**kwargs):
            if url.endswith('/usernames/users'): return {'data':[{'id':123,'name':'Player','displayName':'Player'}]}
            raise IntegrationError('HTTP 429')
        f.side_effect=fake
        r=lookup('roblox','Player')
        self.assertIn('**Seguidores:** No disponible',r.description)
        self.assertEqual(r.thumbnail,'')

    @patch('nexus_integrations.fetch')
    def test_github_user(self,f):
        f.return_value={'login':'user','name':'User','html_url':'https://github.com/user','followers':12,'following':0,'public_repos':5,'avatar_url':'https://avatars.githubusercontent.com/u/1'}
        r=lookup('github','user')
        self.assertIn('**Seguidores:** 12',r.description)
        self.assertTrue(r.thumbnail.startswith('https://'))

    @patch('nexus_integrations.fetch')
    def test_minecraft_skin(self,f):
        f.return_value={'name':'Player','id':'a'*32}
        self.assertTrue(lookup('minecraft','Player').thumbnail.startswith('https://crafatar.com/avatars/'))

    @patch('nexus_integrations.fetch')
    def test_tiktok_thumbnail(self,f):
        f.return_value={'title':'Public','author_name':'Creator','thumbnail_url':'https://example.com/image.jpg'}
        self.assertEqual(lookup('tiktok','https://www.tiktok.com/@creator/video/123').thumbnail,'https://example.com/image.jpg')

    @patch('nexus_integrations.fetch')
    def test_discord_icon(self,f):
        f.return_value={'guild':{'id':'123','icon':'aabb','name':'Nexus'},'approximate_member_count':42,'approximate_presence_count':0}
        r=lookup('discord','https://discord.gg/nexus')
        self.assertIn('**Miembros aproximados:** 42',r.description)
        self.assertIn('**En línea:** 0',r.description)
        self.assertEqual(r.thumbnail,'https://cdn.discordapp.com/icons/123/aabb.png?size=256')
