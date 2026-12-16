import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import AsyncMock, MagicMock, patch
import discord
from nexus_audit_logs import AuditEvents, effective, staff_channel, clean, validate_channels
from dashboard_fields import validate_patch

GID=123456789012345678; CID=GID+1; DEST=GID+2; UID=GID+3

def fixture():
    p=O(view_channel=True,send_messages=True,embed_links=True,attach_files=True)
    default=O(id=GID); me=O(id=UID+1); actor=O(id=UID,bot=False,guild_permissions=O(administrator=True),display_avatar=O(url='https://example.com/avatar.png'))
    guild=O(id=GID,owner_id=UID,default_role=default,me=me,name='Test',icon=None,member_count=4)
    source=MagicMock(spec=discord.TextChannel); source.guild=guild;source.id=CID;source.mention='<#'+str(CID)+'>';source.permissions_for.return_value=p
    dest=MagicMock(spec=discord.TextChannel);dest.guild=guild;dest.id=DEST;dest.name='logs';dest.mention='<#'+str(DEST)+'>';dest.overwrites={};dest.send=AsyncMock();dest.permissions_for.side_effect=lambda target:O(view_channel=False) if target is default else p
    guild.get_channel=lambda i:{CID:source,DEST:dest}.get(i);guild.get_member=lambda i:actor if i==UID else None
    guild.fetch_member=AsyncMock(return_value=actor);guild.text_channels=[dest]
    cfg={ 'audit_log_general':DEST,'audit_log_voice':DEST,'audit_log_staff':DEST,'audit_log_content':True }
    bot=O(nexus_initialized=True,get_guild=lambda i:guild if i==GID else None,is_ready=lambda:True,storage=O(enabled=True))
    events=AuditEvents(bot,lambda i:cfg,lambda _:None)
    return bot,guild,actor,source,dest,cfg,events

class AuditTests(unittest.IsolatedAsyncioTestCase):
    def test_inheritance_and_validation(self):
        self.assertEqual(effective({},'edit',DEST),DEST); self.assertIsNone(effective({'audit_log_edit':None},'edit',DEST));self.assertIsNone(effective({},'voice',DEST))
        self.assertEqual(validate_patch({'audit_log_general':str(DEST),'audit_log_content':True}),{'audit_log_general':DEST,'audit_log_content':True})
        self.assertNotIn('sb_secret_abcdef12345678',clean('sb_secret_abcdef12345678'));self.assertNotIn('https://example.com',clean('https://example.com'))
    async def test_private_destination(self):
        bot,g,actor,source,dest,cfg,e=fixture()
        self.assertTrue(staff_channel(g,dest,actor));self.assertFalse(staff_channel(g,source,actor))
        await validate_channels(g,actor,{'audit_log_general':DEST})
        with self.assertRaises(ValueError):await validate_channels(g,actor,{'audit_log_general':CID})
        with self.assertRaises(PermissionError):await validate_channels(g,O(id=UID+8,guild_permissions=O(administrator=False)),{'audit_log_general':DEST})
    async def test_edit_before_after_and_privacy(self):
        bot,g,actor,source,dest,cfg,e=fixture();m=O(author=actor,content='Hola',webhook_id=None)
        p=O(guild_id=GID,channel_id=CID,message_id=UID+10,data={'content':'Nuevo'},cached_message=m)
        await e.edit(p);kw=dest.send.call_args.kwargs; self.assertEqual(kw['file'].filename,'logs_edit.gif');fields={f.name:f.value for f in kw['embed'].fields};self.assertEqual(fields['Antes'],'Hola'); self.assertEqual(fields['Después'],'Nuevo')
        dest.send.reset_mock();source.permissions_for.return_value=O(view_channel=False);await e.edit(p);dest.send.assert_not_awaited()
    async def test_text_mode_keeps_section_gif(self):
        bot,g,actor,source,dest,cfg,e=fixture();cfg['audit_log_edit_format']='text'
        m=O(author=actor,content='Antes',webhook_id=None)
        p=O(guild_id=GID,channel_id=CID,message_id=UID+10,data={'content':'Después'},cached_message=m)
        await e.edit(p)
        kw=dest.send.call_args.kwargs
        self.assertIn('content',kw);self.assertNotIn('embed',kw)
        self.assertIn('Mensaje editado',kw['content']);self.assertIn('Antes',kw['content']);self.assertIn('Después',kw['content'])
        self.assertEqual(kw['file'].filename,'logs_edit.gif')

    async def test_deleted_no_false_attribution(self):
        bot,g,actor,source,dest,cfg,e=fixture();p=O(guild_id=GID,channel_id=CID,message_id=UID+10,cached_message=O(author=actor,content='Hola',webhook_id=None))
        await e.delete(p); fields={f.name:f.value for f in dest.send.call_args.kwargs['embed'].fields};self.assertIn('No confirmado',fields['Eliminado por']);self.assertIn(str(UID),fields['Autor original'])
        cfg['audit_log_content']=False;p.cached_message=None;await e.delete(p); fields={f.name:f.value for f in dest.send.call_args.kwargs['embed'].fields};self.assertNotIn('Contenido anterior',fields);self.assertEqual(fields['Autor original'],'No disponible')
    async def test_command_no_arguments_and_voice(self):
        bot,g,actor,source,dest,cfg,e=fixture();actor.guild=g
        i=O(type=discord.InteractionType.application_command,user=actor,guild=g,channel=source,data={'name':'bot','options':[{'type':1,'name':'logs','options':[{'type':3,'name':'token','value':'secret'}]}]})
        await e.interaction(i);kw=dest.send.call_args.kwargs;self.assertIn('/bot logs',str(kw['embed'].to_dict()));self.assertNotIn('secret',str(kw['embed'].to_dict()))
        voice=MagicMock(spec=discord.VoiceChannel);voice.guild=g;voice.mention='<#123>';voice.permissions_for.return_value=O(view_channel=True)
        await e.voice(actor,O(channel=None),O(channel=voice));self.assertEqual(dest.send.call_args.kwargs['file'].filename,'logs_voice.gif')
    async def test_native_admin_action(self):
        bot,g,actor,source,dest,cfg,e=fixture()
        entry=O(guild=g,user_id=UID,action=discord.AuditLogAction.kick,target=O(id=UID+7))
        await e.native(entry); fields={f.name:f.value for f in dest.send.call_args.kwargs['embed'].fields}
        self.assertIn(str(UID),fields['Responsable']);self.assertEqual(fields['Acción'],'kick')
        dest.send.reset_mock();entry.user_id=UID+9;await e.native(entry);dest.send.assert_not_awaited()
    async def test_web_save_scope_and_notice(self):
        from dashboard_bridge import make_handler
        bot,g,actor,source,dest,cfg,e=fixture(); all_data={GID:cfg,GID+5:{'keep':True}}
        with tempfile.TemporaryDirectory() as temp:
            f=Path(temp)/'cfg.json';h=make_handler(bot,lambda i:all_data[i],lambda:all_data,f,lambda _:None,AsyncMock())
            r=await h('save',gid=GID,uid=UID,patch={'audit_log_staff':str(DEST),'audit_log_content':False});self.assertTrue(r['saved']);self.assertEqual(r['config']['audit_log_staff'],str(DEST));self.assertFalse(r['config']['audit_log_content']);self.assertEqual(all_data[GID+5],{'keep':True});self.assertTrue(f.exists());self.assertEqual(dest.send.call_args.kwargs['file'].filename,'logs_configured.gif')
    def test_gifs_and_routes(self):
        from PIL import Image,ImageChops
        from dashboard import app
        for k in ('configured','general','edit','delete','voice','staff'):
            with Image.open('assets/logs_'+k+'.gif') as im:
                self.assertEqual(im.size,(720,192));self.assertEqual(im.n_frames,32);start=im.convert('RGB');im.seek(10);self.assertIsNotNone(ImageChops.difference(start,im.convert('RGB')).getbbox())
            with app.test_client() as c:
                r=c.get('/studio/banner/logs_'+k);self.assertEqual(r.status_code,200);r.close()
