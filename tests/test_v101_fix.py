import time, unittest
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, patch
import discord
import dashboard
from nexus_ui import access_denied, auto_banner, send_access_denied, COMMAND_BANNERS
from nexus_embed_studio import BANNERS
from dashboard_bridge import make_handler
from pathlib import Path

GID=123456789012345678
UID=223456789012345678

class Fix(unittest.IsolatedAsyncioTestCase):
    async def test_denied_ban_private(self):
        import bot
        i=O(user=O(id=UID,guild_permissions=O(administrator=False)),guild=O(owner_id=1),response=O(is_done=lambda:False,send_message=AsyncMock()),channel=None)
        with patch('config.OWNER_IDS',[]): await bot.moderation_slash(i,'ban',123,'reason',10)
        kw=i.response.send_message.call_args.kwargs
        self.assertTrue(kw['ephemeral']); self.assertEqual(kw['file'].filename,'security.gif'); self.assertIn('Acceso restringido',kw['embed'].title)
    async def test_denied_followup(self):
        i=O(response=O(is_done=lambda:True),followup=O(send=AsyncMock()),guild=None,channel=None)
        await send_access_denied(i,'Jerarquía de roles')
        self.assertTrue(i.followup.send.call_args.kwargs['ephemeral'])
        self.assertIn('Jerarquía',i.followup.send.call_args.kwargs['embed'].description)
    def test_denial_overrides_success_banner(self):
        e=access_denied('Solo staff'); opts=auto_banner(e,kind='ban')
        try: self.assertEqual(opts['file'].filename,'security.gif')
        finally: opts['file'].close()
    async def test_coins_balance(self):
        import bot
        m=O(id=UID,display_name='Usuario',display_avatar=O(url='https://cdn.discordapp.com/avatar.png'))
        ctx=O(author=m,send=AsyncMock())
        with patch.object(bot,'obtener_economia',AsyncMock(return_value={'coins':950,'bank':100})): await bot.cmd_coins.callback(ctx)
        e=ctx.send.call_args.kwargs['embed']; self.assertEqual(e.fields[0].value,'**950**');self.assertEqual(e.fields[2].value,'**1.050 monedas**');self.assertEqual(e.thumbnail.url,m.display_avatar.url)
        opts=auto_banner(e,kind=COMMAND_BANNERS['coins'])
        try: self.assertEqual(opts['file'].filename,'coins.gif')
        finally: opts['file'].close()
        self.assertIn('coins',BANNERS)
    def test_banner_route(self):
        with dashboard.app.test_client() as c:
            r=c.get('/studio/banner/coins'); self.assertEqual(r.status_code,200);self.assertEqual(r.mimetype,'image/gif');self.assertTrue(r.data.startswith(b'GIF89a'));r.close()
    def test_oauth_rate_limit_message(self):
        with patch.object(dashboard.requests,'get',return_value=O(status_code=429)):
            from werkzeug.exceptions import ServiceUnavailable
            with self.assertRaises(ServiceUnavailable) as exc:dashboard.discord_get('/users/@me/guilds','fake')
            self.assertIn('limitó',exc.exception.description)
    def test_save_does_not_use_oauth_list_and_requires_csrf(self):
        with dashboard.app.test_client() as c, patch.dict(dashboard._sessions,{'sid-test':dict(token='fake',profile={'id':str(UID)},csrf='csrf-test',expires=time.monotonic()+60)}), patch.object(dashboard,'authorized_guilds',side_effect=AssertionError('No OAuth list needed')),patch.object(dashboard,'bridge',return_value={'saved':True}) as bridge:
            with c.session_transaction() as sess: sess['sid']='sid-test'
            url='/api/embed-studio/'+str(GID);payload={'path':'coins','style':{'title':'Nuevo'}}
            self.assertEqual(c.post(url,json=payload).status_code,403);bridge.assert_not_called()
            self.assertEqual(c.post(url,json=payload,headers={'X-CSRF-Token':'csrf-test'}).status_code,200)
            bridge.assert_called_once_with('embed_save',gid=GID,uid=UID,**payload)
    async def test_live_permissions_reject_unauthorized(self):
        user=O(id=UID,guild_permissions=O(administrator=False,manage_guild=False));g=O(id=GID,owner_id=1,fetch_member=AsyncMock(return_value=user))
        b=O(is_ready=lambda:True,nexus_initialized=True,get_guild=lambda _:g)
        handler=make_handler(b,lambda _:self.fail('No data access'),lambda:{},Path('unused'),lambda _:None,AsyncMock())
        with self.assertRaises(PermissionError):await handler('embed_save',gid=GID,uid=UID,path='coins',style={})
        g.fetch_member.assert_awaited_once_with(UID)
