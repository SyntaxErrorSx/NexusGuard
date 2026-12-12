"""Persistent code panel with private modal; legacy typed codes remain supported."""
import secrets
import string
import time
import io
import asyncio
import discord
from nexus_v142_security import verification_role


def captcha_message_options(cfg,embed):
    if cfg.get('captcha_display_mode','embed')!='text':return {'embed':embed}
    parts=[f'**{embed.title}**' if embed.title else '',embed.description or '']
    parts.extend(f'**{field.name}**\n{field.value}' for field in embed.fields)
    return {'content':'\n\n'.join(x for x in parts if x)[:2000]}


async def delete_captcha_prompt(message,delay=10):
    await asyncio.sleep(delay)
    try:await message.delete()
    except discord.HTTPException:pass


def roles_for(member,cfg):
    g=member.guild
    verified=g.get_role(int(cfg.get('captcha_verified_role') or 0))
    pending=g.get_role(int(cfg.get('captcha_pending_role') or 0))
    if not verification_role(g,verified) or not verification_role(g,pending) or verified==pending:
        raise ValueError('Configura roles de verificación seguros y distintos.')
    if verified not in member.roles and pending not in member.roles:
        raise ValueError('No tienes una verificación pendiente. Contacta al staff.')
    return verified,pending


class CodeModal(discord.ui.Modal):
    def __init__(self,service,code):
        super().__init__(title='NexusGuard · Código de acceso',timeout=300)
        self.service=service
        self.answer=discord.ui.TextInput(label='Escribe el código de la imagen',min_length=len(code),max_length=len(code),required=True)
        self.add_item(self.answer)
    async def on_submit(self,i):
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            await self.service.finish(i.user,i.channel_id,str(self.answer.value))
            msg=await i.followup.send('✅ Verificación completada. Bienvenido a la comunidad.',ephemeral=True,wait=True)
            asyncio.create_task(delete_captcha_prompt(msg,10))
        except (ValueError,discord.HTTPException) as exc:
            await i.followup.send(str(exc) if isinstance(exc,ValueError) else 'Discord rechazó el cambio de rol. Contacta al staff.',ephemeral=True)


def code_image(code):
    from PIL import Image,ImageDraw,ImageFont
    from nexus_rank_card import font
    im=Image.new('RGB',(440,135),'#101c19');d=ImageDraw.Draw(im)
    for _ in range(32):
        x=secrets.randbelow(440);y=secrets.randbelow(135);d.line((x,y,min(x+secrets.randbelow(40),439),min(y+10,134)),fill='#35554a',width=2)
    f=font(42,True);step=400/len(code)
    for i,ch in enumerate(code):d.text((20+step*(i+.5),67+secrets.randbelow(17)-8),ch,font=f,fill='#c9f8df',anchor='mm')
    out=io.BytesIO();im.save(out,format='PNG');out.seek(0);return out


class EnterCode(discord.ui.View):
    def __init__(self,service,uid,code):
        super().__init__(timeout=300);self.service=service;self.uid=uid;self.code=code
    @discord.ui.button(label='Introducir código',style=discord.ButtonStyle.primary)
    async def enter(self,i,button):
        if i.user.id!=self.uid:return await i.response.send_message('Este código no es tuyo.',ephemeral=True)
        await i.response.send_modal(CodeModal(self.service,self.code))


class Panel(discord.ui.View):
    def __init__(self,service):
        super().__init__(timeout=None);self.service=service
    @discord.ui.button(label='Verificarme · Actividad',style=discord.ButtonStyle.primary,emoji='🛡️',custom_id='nexus:verify:activity:v1')
    async def activity(self,i,button):
        try:
            cfg,_,_=self.service.check(i.user,i.channel_id)
            if not activity_available() or cfg.get('captcha_method','code') not in ('activity','both'):raise ValueError('Actividad no disponible. Usa el código tradicional.')
            await i.response.launch_activity()
        except (ValueError,discord.HTTPException) as exc:
            if not i.response.is_done():await i.response.send_message(str(exc) if isinstance(exc,ValueError) else 'No se pudo abrir la actividad. Usa el código tradicional.',ephemeral=True)
    @discord.ui.button(label='Verificarme · Código',style=discord.ButtonStyle.success,emoji='🔐',custom_id='nexus:verify:code:v1')
    async def code(self,i,button):
        try:
            value=self.service.start(i.user,i.channel_id)
            e=discord.Embed(title="✦ Código de verificación",description="Lee el código y pulsa Introducir código. Caduca en 5 minutos.",color=0xD4AF37);e.set_image(url="attachment://nexus-code.png")
            cfg=self.service.get_cfg(i.guild_id)
            await i.response.send_message(**captcha_message_options(cfg,e),file=discord.File(code_image(value),filename="nexus-code.png"),view=EnterCode(self.service,i.user.id,value),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        except ValueError as exc:await i.response.send_message(str(exc),ephemeral=True)


class VerificationService:
    def __init__(self,bot,get_cfg,persist,legacy_pending=None):
        self.bot=bot;self.get_cfg=get_cfg;self.persist=persist;self.pending={};self.locks={};self.legacy_pending=legacy_pending if legacy_pending is not None else {}
    def check(self,member,channel):
        if not isinstance(member,discord.Member) or member.bot:raise ValueError('Esta verificación es para miembros del servidor.')
        cfg=self.get_cfg(member.guild.id)
        if not cfg.get('captcha') or int(cfg.get('captcha_channel') or 0)!=channel:raise ValueError('Panel desactivado o canal incorrecto.')
        if cfg.get('raid_mode') or cfg.get('emergency_mode'):raise ValueError('La verificación está en pausa durante la protección del servidor.')
        verified,pending=roles_for(member,cfg)
        if verified in member.roles and pending not in member.roles:raise ValueError('Ya estás verificado.')
        if not pending or pending not in member.roles:raise ValueError('No tienes el rol pendiente de verificación.')
        return cfg,verified,pending
    def start(self,member,channel):
        cfg,_,_=self.check(member,channel); now=time.monotonic();key=(member.guild.id,member.id)
        self.pending={k:v for k,v in self.pending.items() if v['expires']>now}
        prior=self.pending.get(key)
        if prior and now-prior['issued']<45:raise ValueError('Espera 45 segundos antes de solicitar otro código.')
        if len(self.pending)>=4096:raise ValueError('Demasiadas verificaciones. Intenta más tarde.')
        code=''.join(secrets.choice(string.ascii_uppercase+string.digits) for _ in range(int(cfg.get('captcha_length') or 6)))
        self.pending[key]=dict(code=code,issued=now,expires=now+300,attempts=0,channel=channel)
        return code
    async def finish(self,member,channel,answer):
        key=(member.guild.id,member.id)
        if key in self.locks:raise ValueError('Ya se está procesando tu verificación.')
        self.locks[key]=True
        try:
            current=await member.guild.fetch_member(member.id);cfg,verified,pending=self.check(current,channel)
            row=self.pending.get(key)
            if not row or row['expires']<=time.monotonic() or row['channel']!=channel:raise ValueError('Código vencido. Abre el panel nuevamente.')
            if not secrets.compare_digest(row['code'],answer.strip().upper()):
                row['attempts']+=1
                if row['attempts']>=3:self.pending.pop(key,None)
                raise ValueError('Código incorrecto. Intenta nuevamente desde el panel.')
            self.pending.pop(key,None)
            added=verified not in current.roles
            if added:await current.add_roles(verified,reason='NexusGuard · verificación por panel')
            try:await current.remove_roles(pending,reason='NexusGuard · verificación completada')
            except discord.HTTPException:
                if added:await current.remove_roles(verified,reason='Revertir verificación incompleta')
                raise
            prior=self.legacy_pending.pop(key,None) or {}
            if prior.get('prompt'):asyncio.create_task(delete_captcha_prompt(prior['prompt'],0))
            record_verified(cfg,current.id,'code_panel',self.persist)
        finally:self.locks.pop(key,None)
    async def publish(self,guild,actor):
        cfg=self.get_cfg(guild.id);c=guild.get_channel(int(cfg.get('captcha_channel') or 0))
        if not cfg.get('captcha') or c not in guild.text_channels:raise ValueError('Activa CAPTCHA y guarda el canal de verificación primero.')
        v=guild.get_role(int(cfg.get('captcha_verified_role') or 0));p=guild.get_role(int(cfg.get('captcha_pending_role') or 0))
        if not v or not p or v==p:raise ValueError('Selecciona dos roles existentes y distintos: pendiente y verificado. Guarda cambios antes de publicar.')
        if not verification_role(guild,v):raise ValueError('El rol verificado no es asignable o tiene permisos privilegiados. Revisa su jerarquía y permisos de canal.')
        if not verification_role(guild,p):raise ValueError('El rol pendiente no es asignable o tiene permisos privilegiados. Revisa su jerarquía y permisos de canal.')
        if actor.id!=guild.owner_id and (actor.top_role<=v or actor.top_role<=p):raise PermissionError('Los roles deben estar debajo de tu rol.')
        if not c.permissions_for(actor).view_channel or not guild.me:raise ValueError('Canal no accesible para publicar.')
        perms=c.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links and perms.attach_files):raise ValueError('Faltan permisos de NexusGuard: Ver canal, Enviar mensajes, Insertar enlaces y Adjuntar archivos.')
        if not guild.me.guild_permissions.manage_roles:raise ValueError('NexusGuard necesita Gestionar roles para verificar miembros.')
        e=discord.Embed(title='✦ Verificación de seguridad',description='**Accede a la comunidad**\nPulsa Verificarme y escribe el código en la ventana privada. También puedes utilizar el método tradicional si recibiste un código por DM.\n\nNo compartas tus códigos. Si tienes problemas, contacta al staff.',color=0xD4AF37)
        e.set_footer(text='NexusGuard · Access Control');e.set_image(url='https://crimsonguard.onrender.com/studio/banner/security')
        view=Panel(self)
        has_activity=activity_available() and cfg.get('captcha_method','code') in ('activity','both')
        if not has_activity:view.remove_item(view.activity)
        else:e.description+='\nTambién puedes abrir la actividad de Discord y mantener pulsado el círculo hasta completar la verificación.'
        from nexus_embed_studio import event_style
        event_style(e,self.bot,guild,'evento verificación')
        try:
            msg=await c.send(**captcha_message_options(cfg,e),view=view,allowed_mentions=discord.AllowedMentions.none())
        except discord.Forbidden as exc:
            raise PermissionError('Discord no permite publicar en ese canal. Revisa Ver canal, Enviar mensajes e Insertar enlaces.') from exc
        except discord.HTTPException as exc:
            import logging
            logging.getLogger(__name__).warning('Verification publish rejected: guild=%s HTTP=%s code=%s',guild.id,exc.status,exc.code)
            raise ValueError(f'Discord rechazó el panel (HTTP {exc.status}, código {exc.code}). Revisa los permisos y la Actividad.') from exc
        return {'url':msg.jump_url,'activity':has_activity}


def record_verified(cfg,uid,method,persist):
    rows=cfg.setdefault('verification_history',{})
    rows[str(uid)]={'at':int(time.time()),'method':method}
    while len(rows)>2000:rows.pop(min(rows,key=lambda x:rows[x]['at']))
    try:persist()
    except OSError:
        import logging
        logging.getLogger(__name__).exception('Verificación confirmada por Discord; guardado local pendiente')


def activity_available():
    import os
    from pathlib import Path
    return bool(os.getenv('DISCORD_CLIENT_ID') and os.getenv('DISCORD_CLIENT_SECRET')) and os.getenv('NEXUS_VERIFICATION_ACTIVITY','0')=='1' and (Path(__file__).resolve().parent/'static'/'verification-activity.bundle.js').is_file()


async def activity_member(bot,uid,instance_id):
    import re
    if not activity_available() or not isinstance(instance_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,200}',instance_id):raise ValueError('Actividad no disponible.')
    from discord.http import Route
    try:
        info=await bot.http.request(Route('GET','/applications/{application_id}/activity-instances/{instance_id}',application_id=bot.application_id,instance_id=instance_id))
    except discord.HTTPException:raise ValueError('Discord no confirmó la actividad. Usa el código tradicional.') from None
    location=info.get('location',{})
    if str(info.get('application_id'))!=str(bot.application_id) or str(uid) not in {str(x) for x in info.get('users',[])}:raise PermissionError('No perteneces a esta actividad.')
    gid=str(location.get('guild_id',''));cid=str(location.get('channel_id',''))
    if not gid.isdigit() or not cid.isdigit():raise ValueError('Abre la actividad desde el canal de verificación.')
    guild=bot.get_guild(int(gid))
    if not guild:raise LookupError('Servidor no disponible.')
    try:member=await guild.fetch_member(uid)
    except discord.HTTPException:raise PermissionError('No perteneces al servidor.') from None
    return member,int(cid)


async def activity_action(service,uid,instance_id,action,challenge=''):
    member,channel=await activity_member(service.bot,uid,instance_id)
    cfg,_,_=service.check(member,channel)
    if cfg.get('captcha_method','code') not in ('activity','both'):raise ValueError('La actividad no está habilitada en este servidor.')
    key=(member.guild.id,uid);now=time.monotonic()
    if not hasattr(service,'activity_pending'):service.activity_pending={}
    rows=service.activity_pending
    for k in list(rows):
        if rows[k]['expires']<=now:rows.pop(k,None)
    if action=='start':
        if key in service.locks:raise ValueError('Verificación en curso.')
        if key in rows and now-rows[key]['start']<1:raise ValueError('Espera un momento.')
        if len(rows)>=4096:raise ValueError('Intenta más tarde.')
        value=secrets.token_urlsafe(24);rows[key]={'challenge':value,'start':now,'expires':now+60,'instance':instance_id,'channel':channel}
        return {'challenge':value,'hold_ms':4000,'guild':member.guild.name}
    if action!='finish':raise ValueError('Acción inválida.')
    if key in service.locks:raise ValueError('Verificación en curso.')
    row=rows.get(key)
    if not row or row['instance']!=instance_id or row['channel']!=channel or not isinstance(challenge,str) or not secrets.compare_digest(row['challenge'],challenge) or now-row['start']<4:raise ValueError('Desafío inválido o incompleto.')
    service.locks[key]=True;rows.pop(key,None)
    try:
        current=await member.guild.fetch_member(uid);cfg,verified,pending=service.check(current,channel)
        added=verified not in current.roles
        if added:await current.add_roles(verified,reason='NexusGuard · Activity')
        try:await current.remove_roles(pending,reason='NexusGuard · Activity completada')
        except discord.HTTPException:
            if added:await current.remove_roles(verified,reason='Revertir verificación incompleta')
            raise
        prior=service.legacy_pending.pop(key,None) or {}
        if prior.get('prompt'):asyncio.create_task(delete_captcha_prompt(prior['prompt'],0))
        service.pending.pop(key,None)
        record_verified(cfg,uid,'activity',service.persist)
        return {'verified':True}
    finally:service.locks.pop(key,None)
