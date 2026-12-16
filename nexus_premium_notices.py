"""Owner-configurable Premium expiry reminders and safe self-service cancellation."""
import time
from pathlib import Path
from nexus_storage import read_json, atomic_json

FILE='ng_premium_notice_settings.json'
URL='https://www.nexusforms.lat/premium'
SUPPORT='https://www.nexusforms.lat/pagos-soporte'
DEFAULT='Hola {user}. Tu suscripción **{plan}** de Nexus Premium vence en **{days} días** ({expires}). Si vence, perderás los beneficios incluidos. Puedes renovarla o cancelar la suscripción y continuar usando NexusGuard gratis. Gracias por apoyar Nexus Studios ©.'

def settings():
    row=read_json(FILE,{})
    if not isinstance(row,dict): row={}
    return {'message':row.get('message',DEFAULT),'format':row.get('format','embed') if row.get('format') in ('embed','text') else 'embed'}

def save(message,fmt):
    if not isinstance(message,str) or not message.strip() or len(message)>1800: raise ValueError('El mensaje debe tener entre 1 y 1800 caracteres.')
    if fmt not in ('embed','text'): raise ValueError('Formato inválido.')
    atomic_json(FILE,{'message':message.strip(),'format':fmt})
    return settings()

def is_subscription_product(product):
    """Return whether a grant represents a time-limited Premium entitlement.

    ``days`` covers finite-duration products such as the 30-day server plan,
    which is time-limited even though it is not an auto-renewing monthly plan.
    Wallet top-ups have neither a duration nor an entitlement grant.
    """
    if not isinstance(product, dict):
        return False
    return bool(
        product.get('months') or product.get('personal') or product.get('annual')
        or product.get('days') or product.get('category') in ('personal', 'ai', 'server', 'pack', 'annual')
    )


def subscription_rows(uid, now=None):
    import nexus_commerce as c
    now=time.time() if now is None else now
    d=c.load(); rows=[]
    for gid,g in d.get('grants',{}).items():
        p=g.get('product',{})
        is_subscription=is_subscription_product(p)
        if g.get('user')==str(uid) and is_subscription and not g.get('revoked') and g.get('expires',0)>now:
            rows.append({'id':gid,'name':p.get('name','Nexus Premium'),'start':g.get('start',0),'expires':int(g['expires']),'active':g.get('start',0)<=now,'queued':g.get('start',0)>now,'product':p})
    rows.sort(key=lambda x:(x['expires'],x['name']))
    return rows

def revoke_grant(uid, grant_id):
    import nexus_commerce as c
    d=c.load();g=d.get('grants',{}).get(str(grant_id))
    if not g or g.get('user')!=str(uid) or g.get('revoked') or g.get('expires',0)<=time.time():
        raise ValueError('La suscripción ya no está activa o no pertenece a tu cuenta.')
    g['revoked']=True;g['revoked_at']=int(time.time());g['revoked_by']=str(uid);c.save(d)
    return True

async def expiry_check(bot):
    import discord
    from datetime import datetime, timezone
    now=time.time(); cfg=settings(); sent=0
    import nexus_commerce as c
    d=c.load(); changed=False
    for uid,g in list(d.get('grants',{}).items()):
        if g.get('revoked') or g.get('reminder_sent'): continue
        product=g.get('product',{})
        if not is_subscription_product(product): continue
        expires=int(g.get('expires',0)); days=(expires-now)/86400
        if not 5 <= days <= 10 or g.get('start',0)>now: continue
        try:
            user=bot.get_user(int(g['user'])) or await bot.fetch_user(int(g['user']))
            day_count=max(5,min(10,int(days+0.999)))
            exp=datetime.fromtimestamp(expires,timezone.utc).strftime('%d/%m/%Y')
            message=cfg['message'].replace('{user}',discord.utils.escape_mentions(user.mention)).replace('{plan}',discord.utils.escape_markdown(str(product.get('name','Nexus Premium')))).replace('{days}',str(day_count)).replace('{expires}',exp)
            view=ReminderView(int(g['user']),str(uid),bot)
            if cfg['format']=='text':
                import os
                path=os.path.join(os.path.dirname(__file__),'assets','premium.gif')
                kwargs={}
                try:
                    f=discord.File(path,filename='premium.gif');kwargs={'file':f}
                    await user.send(content=message[:1900],view=view,allowed_mentions=discord.AllowedMentions.none(),**kwargs)
                finally:
                    if 'file' in kwargs: kwargs['file'].close()
            else:
                e=discord.Embed(title='✦ Tu Premium está por vencer',description=message[:4000],color=0xD4AF37)
                e.add_field(name='Suscripción',value=str(product.get('name','Nexus Premium'))[:200])
                e.add_field(name='Vencimiento',value=f'<t:{expires}:F> · <t:{expires}:R>',inline=False)
                from nexus_ui import banner
                opts=banner(e,'premium')
                try: await user.send(embed=e,view=view,allowed_mentions=discord.AllowedMentions.none(),**opts)
                finally:
                    if 'file' in opts: opts['file'].close()
            g['reminder_sent']=True;g['reminder_sent_at']=int(now);changed=True;sent+=1
        except Exception:
            continue
    if changed:c.save(d)
    # Legacy personal memberships use their own ledger; notify them too.
    try:
        legacy=bot.premium.read(); legacy_changed=False
        for user_id,row in legacy.items():
            if not isinstance(row,dict) or row.get('revoked') or row.get('reminder_sent'):continue
            plan=row.get('plan');expires=int(row.get('expires') or 0);days=(expires-now)/86400
            if plan not in ('aegis','sovereign','ascendant','eternity') or not 5<=days<=10:continue
            try:
                user=bot.get_user(int(user_id)) or await bot.fetch_user(int(user_id))
                from nexus_premium import PLANS
                day_count=max(5,min(10,int(days+0.999)));exp=datetime.fromtimestamp(expires,timezone.utc).strftime('%d/%m/%Y')
                message=cfg['message'].replace('{user}',discord.utils.escape_mentions(user.mention)).replace('{plan}',discord.utils.escape_markdown(PLANS[plan]['name'])).replace('{days}',str(day_count)).replace('{expires}',exp)
                view=ReminderView(int(user_id),'legacy',bot)
                if cfg['format']=='text':
                    import os
                    path=os.path.join(os.path.dirname(__file__),'assets','premium.gif');f=discord.File(path,filename='premium.gif')
                    try:await user.send(content=message[:1900],view=view,allowed_mentions=discord.AllowedMentions.none(),file=f)
                    finally:f.close()
                else:
                    e=discord.Embed(title='✦ Tu Premium está por vencer',description=message[:4000],color=0xD4AF37)
                    e.add_field(name='Suscripción',value=PLANS[plan]['name']);e.add_field(name='Vencimiento',value=f'<t:{expires}:F> · <t:{expires}:R>',inline=False)
                    from nexus_ui import banner
                    opts=banner(e,'premium')
                    try:await user.send(embed=e,view=view,allowed_mentions=discord.AllowedMentions.none(),**opts)
                    finally:
                        if 'file' in opts:opts['file'].close()
                row['reminder_sent']=True;row['reminder_sent_at']=int(now);legacy_changed=True;sent+=1
            except Exception:continue
        if legacy_changed:atomic_json(bot.premium.path,legacy)
    except Exception:
        pass
    return sent


def install_views():
    import discord
    class ConfirmView(discord.ui.View):
        def __init__(self,uid,gid,bot=None): super().__init__(timeout=120);self.uid=uid;self.gid=gid;self.bot=bot
        @discord.ui.button(label='Confirmar cancelación',style=discord.ButtonStyle.danger)
        async def confirm(self,i,button):
            if i.user.id!=self.uid:return await i.response.send_message('Esta confirmación pertenece a otra cuenta.',ephemeral=True)
            try:
                if self.gid=='legacy':
                    if not self.bot:raise ValueError('No se pudo validar la membresía clásica.')
                    self.bot.premium.revoke(self.uid,self.uid)
                else:revoke_grant(self.uid,self.gid)
            except ValueError as exc:return await i.response.send_message(str(exc),ephemeral=True)
            await i.response.edit_message(content='Suscripción cancelada. Tus beneficios asociados se desactivarán; puedes seguir usando NexusGuard gratis.',embed=None,view=None)
    class ReminderView(discord.ui.View):
        def __init__(self,uid,gid,bot=None):
            super().__init__(timeout=604800);self.uid=uid;self.gid=gid;self.bot=bot
            self.add_item(discord.ui.Button(label='Renovar Premium',style=discord.ButtonStyle.link,url=URL))
            self.add_item(discord.ui.Button(label='Abrir soporte',style=discord.ButtonStyle.link,url=SUPPORT))
        @discord.ui.button(label='Cancelar esta suscripción',style=discord.ButtonStyle.danger)
        async def cancel(self,i,button):
            if i.user.id!=self.uid:return await i.response.send_message('Este botón pertenece a otra cuenta.',ephemeral=True)
            await i.response.send_message('¿Confirmas que quieres cancelar esta suscripción y perder sus beneficios?',view=ConfirmView(self.uid,self.gid,self.bot),ephemeral=True)
    class StatusCancelView(discord.ui.View):
        def __init__(self,uid,gid,name,bot=None):
            super().__init__(timeout=120);self.uid=uid;self.gid=gid;self.name=name;self.bot=bot
        @discord.ui.button(label='Cancelar esta suscripción',style=discord.ButtonStyle.danger)
        async def cancel(self,i,button):
            if i.user.id!=self.uid:return await i.response.send_message('Esta opción pertenece a otra cuenta.',ephemeral=True)
            await i.response.send_message(f'¿Confirmas cancelar **{self.name}**? Los beneficios de esta suscripción se desactivarán.',view=ConfirmView(self.uid,self.gid,self.bot),ephemeral=True)
    return ReminderView,StatusCancelView,ConfirmView

ReminderView,StatusCancelView,ConfirmCancelView=install_views()
