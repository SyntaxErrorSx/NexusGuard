import unittest,base64,io
from types import SimpleNamespace as NS
from unittest.mock import patch,AsyncMock
from PIL import Image
import discord
from nexus_v142_security import text_risk,zalgo,matches_image,rule_match,verification_role
from nexus_embed_studio import validate_style,uploaded_banner
from nexus_v142_restore import start,restore
import nexus_v14 as v

class SecurityTests(unittest.TestCase):
    def test_link_alone(self):self.assertFalse(text_risk('Mira https://example.org/video')['es_scam'])
    def test_text(self):self.assertTrue(text_risk('MrBeast regala $2500, usa el promo code en https://example.invalid')['es_scam'])
    def test_phishing(self):self.assertTrue(text_risk('verifica tu contraseña en https://example.invalid')['es_scam'])
    def test_zalgo(self):
        self.assertFalse(zalgo('Español, français, Việt Nam'));self.assertTrue(zalgo('a'+'\u0301'*7))
    def test_no_image_false_positive(self):
        b=io.BytesIO();Image.new('RGB',(90,90),'red').save(b,'PNG');self.assertFalse(matches_image(b.getvalue()))
    def test_spam_isolation(self):
        m=NS(content='texto',mentions=[],role_mentions=[],stickers=[],guild=NS(id=109),author=NS(id=100))
        self.assertEqual(rule_match(m,{'duplicate':True}),'');self.assertEqual(rule_match(m,{'duplicate':True}),'');self.assertEqual(rule_match(m,{'duplicate':True}),'Texto duplicado');m.guild.id=110;self.assertEqual(rule_match(m,{'duplicate':True}),'')
    def test_banner(self):
        b=io.BytesIO();Image.new('RGB',(20,10),'red').save(b,'PNG');raw=base64.b64encode(b.getvalue()).decode();s=validate_style({'banner_upload':raw,'banner_url':'https://example.org/test.gif'},[],[]);e=discord.Embed();opts=uploaded_banner(e,s['banner_upload']);self.assertTrue(e.image.url.startswith('attachment://'));opts['file'].close()
        with self.assertRaises(ValueError):validate_style({'banner_upload':'bad'},[],[])
        with self.assertRaises(ValueError):validate_style({'banner_url':'http://example.org'},[],[])

class RestoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_and_confirmation(self):
        g=NS(id=1,owner_id=2)
        with self.assertRaises(PermissionError):await start(NS(),g,NS(id=3),'x','1')
        with self.assertRaises(ValueError):await start(NS(),g,NS(id=2),'x','wrong')
    async def test_existing_structure_not_deleted(self):
        role=NS(id=3);c=NS(id=4);g=NS(id=1,me=NS(guild_permissions=discord.Permissions.all()),get_role=lambda _:role,get_channel=lambda _:c,create_role=AsyncMock(),create_text_channel=AsyncMock());job={'role_map':{},'channel_map':{},'errors':[],'created_count':0}
        data={'guild_id':'1','roles':[{'id':'3','position':1}],'channels':[{'id':'4','type':'text','position':0}]}
        with patch('nexus_v142_restore.atomic_json'):await restore(g,data,job)
        self.assertEqual(job['status'],'done');g.create_role.assert_not_awaited();g.create_text_channel.assert_not_awaited()
    async def test_form_publish(self):
        c=NS(send=AsyncMock(return_value=NS(jump_url='https://discord.com/channels/1/2/3')));g=NS(get_channel=lambda _:c)
        with patch('nexus_v14.channel',return_value='3'):
            out=await v.publish_form(g,NS(),{'id':'x','name':'test','description':'','panel_channel':'3'})
        self.assertTrue(out['url'].startswith('https://discord.com/'));self.assertEqual(c.send.call_args.kwargs['view'].children[0].custom_id,'ng142:form:x')
