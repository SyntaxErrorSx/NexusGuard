import ast
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import discord
from nexus_presence import DEFAULT_STREAM_URL, ROTATION_MINUTES, TITLES, rotate_presence, stream_url, streaming_activity


class PresenceTests(unittest.IsolatedAsyncioTestCase):
    def test_rotation(self):
        self.assertEqual(ROTATION_MINUTES, 5)
        self.assertEqual(streaming_activity(0).name, 'NexusGuard ©')
        self.assertTrue(streaming_activity(1).name.startswith('Activo'))
        self.assertEqual(len(set(TITLES)), len(TITLES))
        self.assertEqual(streaming_activity(len(TITLES)).name, TITLES[0])

    def test_discord_payload(self):
        for index, title in enumerate(TITLES):
            data = streaming_activity(index).to_dict()
            self.assertEqual(data['type'], 1)
            self.assertEqual(data['name'], title)
            self.assertEqual(data['url'], DEFAULT_STREAM_URL)

    def test_url_validation(self):
        for bad in ('', 'http://youtube.com/@x', 'https://youtube.com.evil.invalid/x', 'https://example.com/x', 'https://youtube.com@evil.invalid/x', 'https://youtube.com/', 'https://[bad', 'https://youtube.com/a b'):
            self.assertEqual(stream_url(bad), DEFAULT_STREAM_URL)
        self.assertEqual(stream_url('https://www.twitch.tv/example'), 'https://www.twitch.tv/example')
        self.assertEqual(stream_url('https://www.youtube.com/watch?v=abcdefghijk'), 'https://www.youtube.com/watch?v=abcdefghijk')

    async def test_dual_presence(self):
        bot = AsyncMock()
        await rotate_presence(bot, 1)
        bot.ws.send_as_json.assert_awaited_once()
        payload = bot.ws.send_as_json.call_args.args[0]
        self.assertEqual(payload['op'], 3)
        self.assertEqual(payload['d']['status'], 'online')
        stream, custom = payload['d']['activities']
        self.assertEqual(stream['type'], 1)
        self.assertEqual(stream['name'], TITLES[1])
        self.assertEqual(stream['url'], DEFAULT_STREAM_URL)
        self.assertEqual(custom['type'], 4)
        self.assertIn('Protegiendo', custom['state'])
        self.assertIn('Vigilando', custom['state'])
        bot.change_presence.assert_not_called()

    async def test_streaming_fallback(self):
        bot = AsyncMock()
        bot.ws = None
        await rotate_presence(bot, 1)
        bot.change_presence.assert_awaited_once()
        self.assertEqual(bot.change_presence.call_args.kwargs['activity'].name, TITLES[1])

    def test_only_one_presence_writer(self):
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'bot.py').read_text())
        self.assertFalse(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'change_presence' for n in ast.walk(tree)))
        loop = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'status_loop')
        self.assertTrue(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'rotate_presence' for n in ast.walk(loop)))
