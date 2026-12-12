import asyncio, unittest
from unittest.mock import patch
from nexus_integrations import lookup,IntegrationError
class V9Tests(unittest.TestCase):
    @patch('nexus_integrations.fetch')
    def test_youtube(self,f):
        f.return_value={'title':'Video','author_name':'Creator'}
        self.assertEqual(lookup('youtube','https://youtu.be/abcdefghijk')[0],'Video')
        with self.assertRaises(IntegrationError): lookup('youtube','https://example.com/abcdefghijk')
    @patch('nexus_integrations.fetch')
    def test_discord(self,f):
        f.return_value={'guild':{'name':'Nexus'},'approximate_member_count':8}
        self.assertEqual(lookup('discord','https://discord.gg/test123')[0],'Nexus')
        with self.assertRaises(IntegrationError): lookup('discord','https://example.com/test123')
    def test_settings(self):
        from dashboard_fields import validate_patch
        self.assertEqual(validate_patch({'captcha':True,'rol_verificacion':'Miembro'}),{'captcha':True,'rol_verificacion':'Miembro'})
    def test_tree(self):
        import bot
        async def run():
            await bot.bot.add_cog(bot.Music(bot.bot))
            try:
                self.assertEqual(len(bot.bot.tree.get_commands()),100)
                self.assertEqual(len(bot.bot.tree.get_command('integraciones').commands),8)
                self.assertGreaterEqual(sum(not hasattr(x,'commands') for x in bot.bot.tree.walk_commands()),217)
                self.assertIsNotNone(bot.bot.tree.get_command('vercomandospremium'))
                self.assertIsNotNone(bot.bot.tree.get_command('bot').get_command('backup-seguro'))
            finally: await bot.bot.remove_cog('Music')
        asyncio.run(run())
