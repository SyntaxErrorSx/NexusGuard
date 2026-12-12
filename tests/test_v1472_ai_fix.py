"""Regression tests for AI routing, review quota isolation and delivery fallback."""
import ast
import os
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
from nexus_ai import AIService, AIError, message_prompt, channel_allowed

BOT=123456789012345678
ROOT=Path(__file__).resolve().parents[1]

def msg(content='hola',ref=None,mentions=()):
    return NS(content=content,reference=ref,mentions=mentions)

class TestRouting(unittest.TestCase):
    def test_mention(self):
        self.assertEqual(message_prompt(msg(f'<@{BOT}> hola'),BOT),'hola')
        self.assertEqual(message_prompt(msg(f'<@!{BOT}>'),BOT),'')
        self.assertIsNone(message_prompt(msg('hola'),BOT))
    def test_reply(self):
        self.assertEqual(message_prompt(msg(ref=NS(resolved=NS(author=NS(id=BOT)))),BOT),'hola')
        self.assertEqual(message_prompt(msg(ref=NS(resolved=None),mentions=[NS(id=BOT)]),BOT),'hola')
        self.assertIsNone(message_prompt(msg(ref=NS(resolved=NS(author=NS(id=42)))),BOT))
        self.assertIsNone(message_prompt(msg(mentions=[NS(id=BOT)]),BOT))
    def test_channel(self):
        self.assertTrue(channel_allowed(str(BOT),BOT));self.assertTrue(channel_allowed(None,BOT));self.assertFalse(channel_allowed('42',BOT))
    def test_order(self):
        src=(ROOT/'bot.py').read_text(); tree=ast.parse(src)
        fn=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='on_message'); code=ast.get_source_segment(src,fn)
        for check in ('protect_message(message','v14_moderate(bot,message)','custom_prefix_message(bot,message)'):
            self.assertLess(code.index(check),code.index('await nexus_ai_mention(message)'))
        self.assertLess(code.index('await nexus_ai_mention(message)'),code.index('await premium_reply(bot,message)'))
    def test_review_skips_chat(self):
        src=(ROOT/'nexus_ai_review.py').read_text();node=next(n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name=='queue_review');env={'message_prompt':message_prompt}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'review','exec'),env)
        # No fields other than content: early skip must precede attachment/permission work.
        env['queue_review'](NS(user=NS(id=BOT)),msg(f'<@{BOT}> mira https://example.com'),{'ai_review_links':True},None)

class TestBudget(unittest.TestCase):
    def service(self,**env):
        with patch.dict(os.environ,env,clear=True):return AIService()
    def test_chat_after_review_same_user(self):
        s=self.service();scope=(1,2,3);self.assertTrue(s.reserve_review(scope));self.assertNotIn((1,3),s.last);s.reserve(scope);self.assertIn(scope,s.active);self.assertIn(scope,s.review_active)
    def test_review_keeps_capacity(self):
        s=self.service(NEXUS_AI_CONCURRENCY='2',NEXUS_AI_GUILD_REQUESTS_PER_MINUTE='3');self.assertTrue(s.reserve_review((1,2,3)));self.assertFalse(s.reserve_review((1,2,4)));s.reserve((1,2,5));self.assertFalse(s.reserve_review((2,2,6)))
    def test_review_disabled_at_single_slot(self):
        s=self.service(NEXUS_AI_CONCURRENCY='1');self.assertFalse(s.reserve_review((1,2,3)));s.reserve((1,2,3))
    def test_chat_limits_still_apply(self):
        s=self.service();s.reserve((1,2,3));s.active.clear()
        with self.assertRaises(AIError):s.reserve((1,2,3))

class FakeHTTP(Exception):
    status=403

class TestDelivery(unittest.IsolatedAsyncioTestCase):
    async def test_failed_embed_delivers_real_answer(self):
        src=(ROOT/'nexus_ai_discord.py').read_text(); tree=ast.parse(src);install=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='install_ai')
        funcs=[n for n in install.body if isinstance(n,ast.AsyncFunctionDef) and n.name in ('send_embed_reply','send_text_reply')]
        banner=Mock(side_effect=ValueError('bad style'));env={'discord':NS(HTTPException=FakeHTTP),'log':Mock(),'auto_banner':banner,'plain_answer_text':lambda t:t,'NO_MENTIONS':None}
        exec(compile(ast.Module(body=funcs,type_ignores=[]),'delivery','exec'),env)
        m=NS(guild=NS(id=1),channel=NS(id=2,send=AsyncMock(side_effect=FakeHTTP())),reply=AsyncMock())
        e=NS(image=NS(url='attachment://ai.gif'),set_image=Mock())
        await env['send_embed_reply'](m,e,'Respuesta real')
        e.set_image.assert_called_once_with(url=None);m.reply.assert_awaited_once_with('Respuesta real',mention_author=False,allowed_mentions=None)

if __name__=='__main__':unittest.main()
