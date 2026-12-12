"""Test the exact sync function without connecting to Discord."""
import ast
import asyncio
import discord
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock

class SyncTests(unittest.IsolatedAsyncioTestCase):
    def helper(self, responses):
        tree=Obj(sync=AsyncMock(side_effect=responses),copy_global_to=Mock(),get_commands=Mock(return_value=[]))
        bot=Obj(tree=tree,guilds=[],get_guild=Mock(return_value=None))
        source=ast.parse((Path(__file__).resolve().parents[1]/'bot.py').read_text())
        fn=next(n for n in source.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='sync_nexus_commands')
        scope={'bot':bot,'print':Mock(),'discord':discord,'asyncio':asyncio}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'bot.py','exec'),scope)
        return bot,scope[fn.name]
    def commands(self):
        return [Obj(name='ia',options=[Obj(name=n) for n in ('preguntar','estado','limpiar','configurar','proveedor')]), Obj(name='integraciones',options=[Obj(name=n) for n in ('spotify','instagram','tiktok','roblox','github','minecraft','youtube','discord')])]
    async def test_global_and_guild(self):
        bot,sync=self.helper([self.commands(),self.commands()]); guild=Obj(id=123)
        results,errors=await sync(guild)
        self.assertFalse(errors); self.assertEqual(len(results),2)
        bot.tree.copy_global_to.assert_called_once_with(guild=guild)
        self.assertIn('proveedor',bot.nexus_sync_status)
    async def test_global_error_guild_continues(self):
        bot,sync=self.helper([RuntimeError('secret should not appear'),self.commands()]); guild=Obj(id=123)
        results,errors=await sync(guild)
        self.assertEqual(len(results),1); self.assertEqual(len(errors),1)
        self.assertNotIn('secret',bot.nexus_sync_status)
    async def test_missing_group(self):
        bot,sync=self.helper([[]]); results,errors=await sync()
        self.assertTrue(errors); self.assertIn('NO registrado',results[0]); bot.tree.copy_global_to.assert_not_called()
