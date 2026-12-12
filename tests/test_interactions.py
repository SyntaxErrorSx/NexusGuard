"""Exercise the actual functions with Discord HTTP and context doubles (no credentials)."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock

ROOT=Path(__file__).resolve().parents[1]
class HTTPException(Exception):
    def __init__(self,code,status=404): self.code=code; self.status=status
class InteractionResponded(Exception): pass
class CheckFailure(Exception): pass

class InteractionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.no_mentions=object()
        self.discord=Obj(HTTPException=HTTPException,InteractionResponded=InteractionResponded,AllowedMentions=Obj(none=lambda:self.no_mentions))
        self.scope={'discord':self.discord,'commands':Obj(CheckFailure=CheckFailure),'log':Mock(),'embed_err':lambda *a:a,'print':Mock()}
        tree=ast.parse((ROOT/'nexus_ui.py').read_text())
        names={'MODAL_COMMANDS','PRIVATE_DEFER','InteractionUnavailable','stale_interaction','acknowledge_hybrid'}
        nodes=[n for n in tree.body if getattr(n,'name',None) in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets)]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'nexus_ui.py','exec'),self.scope)
        tree=ast.parse((ROOT/'bot.py').read_text())
        n=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='cmd_say'); n.decorator_list=[]
        exec(compile(ast.Module(body=[n],type_ignores=[]),'bot.py','exec'),self.scope)
    def interaction(self,done=False,error=None):
        return Obj(response=Obj(is_done=Mock(return_value=done),defer=AsyncMock(side_effect=error)),edit_original_response=AsyncMock())
    async def test_say_defer_is_private(self):
        i=self.interaction(); self.assertTrue(await self.scope['acknowledge_hybrid'](i,'say')); i.response.defer.assert_awaited_once_with(ephemeral=True,thinking=True)
    async def test_modal_and_already_acknowledged(self):
        for name,done in [('anuncio',False),('play',True)]:
            i=self.interaction(done); self.assertTrue(await self.scope['acknowledge_hybrid'](i,name)); i.response.defer.assert_not_awaited()
    async def test_expired_and_duplicate_abort(self):
        for code in (10062,40060):
            i=self.interaction(error=HTTPException(code)); self.assertFalse(await self.scope['acknowledge_hybrid'](i,'play'))
    async def test_other_error_propagates(self):
        with self.assertRaises(HTTPException): await self.scope['acknowledge_hybrid'](self.interaction(error=HTTPException(50013,403)),'play')
    async def test_say_channel_only_and_private_confirmation(self):
        ctx=Obj(interaction=self.interaction(True),channel=Obj(send=AsyncMock()),send=AsyncMock(),message=Obj(delete=AsyncMock()))
        await self.scope['cmd_say'](ctx,mensaje='**Hola**')
        ctx.channel.send.assert_awaited_once_with('**Hola**',allowed_mentions=self.no_mentions); ctx.send.assert_not_awaited(); ctx.message.delete.assert_not_awaited(); ctx.interaction.edit_original_response.assert_awaited_once()
    async def test_failed_say_not_confirmed(self):
        ctx=Obj(interaction=self.interaction(True),channel=Obj(send=AsyncMock(side_effect=HTTPException(50013,403))),send=AsyncMock())
        await self.scope['cmd_say'](ctx,mensaje='hola'); ctx.interaction.edit_original_response.assert_not_awaited(); self.assertTrue(ctx.send.await_args.kwargs['ephemeral'])
    async def test_stale_confirmation_does_not_repeat_post(self):
        i=self.interaction(True); i.edit_original_response.side_effect=HTTPException(10062)
        ctx=Obj(interaction=i,channel=Obj(send=AsyncMock()),send=AsyncMock())
        await self.scope['cmd_say'](ctx,mensaje='hola'); ctx.channel.send.assert_awaited_once(); ctx.send.assert_not_awaited()
