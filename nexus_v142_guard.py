"""V14.2: owner-only global bans and local credential / phishing protection."""
import re, time, base64, binascii
from urllib.parse import urlsplit
from nexus_storage import read_json, atomic_json
from nexus_v142_security import URL_RE, image_hash, SAMPLES, text_risk

GLOBAL_FILE='ng_global_bans.json'
DEFAULT_DOMAINS=['discord-nitro.example','steam-gift.example','claim-reward.example','dicsordgifts.one']
DEFAULT_TEXT=['nitro gratis verifica tu cuenta','free nitro verify your account','reclama tu premio inicia sesión','scan the qr code to claim nitro','escanea el código qr para reclamar nitro']
# Match high-confidence formats only. No validation against providers or secret transmission.
CREDENTIALS=(
 ('Discord token',r'(?<![\w.-])(?:[A-Za-z0-9_-]{23,28}\.[A-Za-z0-9_-]{6,8}\.[A-Za-z0-9_-]{25,110}|mfa\.[A-Za-z0-9_-]{70,100})(?![\w.-])'),
 ('Discord webhook',r'https?://(?:canary\.|ptb\.)?discord(?:app)?\.com/api(?:/v\d+)?/webhooks/\d{15,22}/[\w-]{40,}'),
 ('OpenAI / compatible',r'\bsk-(?:proj-|svcacct-|ant-api\d+-|or-v1-)?[A-Za-z0-9_-]{25,}\b'),
 ('Google API / Firebase',r'\bAIza[A-Za-z0-9_-]{30,40}\b'),
 ('Stripe test',r'\b(?:sk_test_|rk_test_)[A-Za-z0-9]{20,}\b'),
 ('Generic API key',r'(?i)\b(?:test_api_key_|api_key_|api_token_)[A-Za-z0-9]{20,}\b'),
 ('GitHub',r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b'),
 ('AWS',r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
 ('Supabase / Stripe / Groq / Nexus',r'\b(?:sb_secret_|sk_live_|rk_live_|gsk_|nxf_live_)[A-Za-z0-9_-]{16,}\b'),
 ('Slack',r'\bxox[baprs]-[A-Za-z0-9-]{18,}\b'),
 ('Telegram bot',r'(?<!\d)\d{8,12}:[A-Za-z0-9_-]{35}(?![\w-])'),
 ('Private key',r'-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----'),
 ('Credential assignment',r'(?i)\b(?:api[_ -]?key|client[_ -]?secret|access[_ -]?token|bot[_ -]?token|secret[_ -]?key)\b\s*[:=]\s*[\"\']?[A-Za-z0-9_./+\-]{24,}')
)
PATTERNS=[(n,re.compile(p)) for n,p in CREDENTIALS]
GENERIC=re.compile(r'(?<![\w-])(?=[A-Za-z0-9]{32}(?![\w-]))(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*[0-9])[A-Za-z0-9]{32}')
UUID=re.compile(r'(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{11,12}\b')
def credential_kind(body,config=None):
    body=body or '';c=config or {}
    return next((n for n,p in PATTERNS if p.search(body)),None) or ('Clave alfanumérica genérica' if c.get('protect_generic') and GENERIC.search(body) else None) or ('UUID v4 / similar' if c.get('protect_uuid') and UUID.search(body) else None)
def redact(body):
    if credential_kind(body,{'protect_generic':True,'protect_uuid':True}):return '[Contenido oculto: posible credencial]'
    return body

def scam_config(c):
    return {'enabled':bool(c.get('anti_scam',True)), 'credential':bool(c.get('protectuser',False)), 'generic':bool(c.get('protect_generic',False)), 'uuid':bool(c.get('protect_uuid',False)), 'image_bait':bool(c.get('scam_image_bait',True)), 'image_bait_sanction':bool(c.get('scam_image_bait_sanction',True)), 'scam_action':scam_action(c), 'scam_timeout_hours':scam_timeout_hours(c), 'suffix_sanction':bool(c.get('scam_suffix_sanction',True)), 'domains':c.get('scam_custom_domains',[]),'phrases':c.get('scam_custom_phrases',[]),'images':c.get('scam_custom_images',[]),'default_domains':DEFAULT_DOMAINS,'default_phrases':DEFAULT_TEXT,'default_image_count':len(SAMPLES)}

def host_of(s):
    s=s.strip().lower().replace('[.]','.');s=s[1:] if s.startswith('.') else s
    p=urlsplit(s if '://' in s else 'https://'+s)
    h=(p.hostname or '').lower().rstrip('.')
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',h) or p.username or p.password:raise ValueError('Dominio inválido')
    return h

def suffix_risk(body,c):
    for u in URL_RE.findall(body or ''):
        try:h=host_of(u)
        except ValueError:continue
        if any(d.startswith('.') and (h==d[1:] or h.endswith(d)) for d in c.get('scam_custom_domains',[])):return True
    return False

SCAM_ACTIONS = ('delete','warn','mute','kick','ban')

def scam_action(c):
    action = str(c.get('anti_scam_accion') or 'mute').strip().lower()
    return action if action in SCAM_ACTIONS else 'mute'

def scam_timeout_hours(c):
    value=c.get('scam_timeout_hours',14)
    return value if type(value) is int and 1<=value<=672 else 14

def custom_risk(body,c,*,include_suffix=True):
    s=scam_config(c); norm=' '.join((body or '').casefold().split())
    if any(' '.join(x.casefold().split()) in norm for x in DEFAULT_TEXT+s['phrases'] if x):return True
    domains=DEFAULT_DOMAINS+[d for d in s['domains'] if include_suffix or not d.startswith('.')]
    for u in URL_RE.findall(body or ''):
        try:h=host_of(u)
        except ValueError:continue
        if any(h==d.lstrip('.') or h.endswith('.'+d.lstrip('.')) for d in domains):return True
    return False

async def detect_scam(message,c):
    """Use the same detection priority for new and edited messages."""
    from nexus_v142_security import attachment_risk,image_bait
    body=message.content or ''
    result=text_risk(body)
    if result['es_scam']:return result
    if custom_risk(body,c,include_suffix=False):
        return {'es_scam':True,'puntaje':3,'patrones':1}
    if message.attachments and await attachment_risk(message,c.get('scam_custom_images',[])):
        return {'es_scam':True,'puntaje':3,'patrones':1}
    if c.get('scam_image_bait',True) and image_bait(body,message.attachments):
        return {'es_scam':True,'puntaje':3,'patrones':1,'image_bait':True,
                'delete_only':not c.get('scam_image_bait_sanction',True)}
    if suffix_risk(body,c):
        return {'es_scam':True,'puntaje':3,'patrones':1,'suffix_only':True,'delete_only':not c.get('scam_suffix_sanction',True)}
    return result

def effective_scam_action(c,result):
    if result.get('delete_only'):return 'delete'
    action=scam_action(c)
    # An ambiguous promotional caption is not enough for a kick or ban.
    if (result.get('image_bait') or result.get('suffix_only')) and action in ('kick','ban'):return 'mute'
    return action

def change_config(c,p):
    if not isinstance(p,dict):raise ValueError('Solicitud inválida')
    op=p.get('action')
    if op=='list':return
    if op=='save':
        if type(p.get('enabled')) is not bool or type(p.get('credential')) is not bool:raise ValueError('Estado inválido')
        domains=p.get('domains');phrases=p.get('phrases')
        if not isinstance(domains,list) or not isinstance(phrases,list) or len(domains)>50 or len(phrases)>50:raise ValueError('Máximo 50 reglas por tipo')
        if any(not isinstance(x,str) or len(x)>200 or credential_kind(x,{'protect_generic':True,'protect_uuid':True}) for x in domains+phrases):raise ValueError('Regla inválida')
        action=p.get('scam_action',scam_action(c))
        if action not in SCAM_ACTIONS:raise ValueError('Acción AntiScam inválida')
        hours=p.get('scam_timeout_hours',scam_timeout_hours(c))
        if type(hours) is not int or not 1<=hours<=672:raise ValueError('Timeout: entre 1 y 672 horas')
        for field,key,default in [('suffix_sanction','scam_suffix_sanction',True),('generic','protect_generic',False),('uuid','protect_uuid',False),('image_bait','scam_image_bait',True),('image_bait_sanction','scam_image_bait_sanction',True)]:
            value=p.get(field,c.get(key,default))
            if type(value) is not bool:raise ValueError('Estado inválido')
            c[key]=value
        c.update(anti_scam=p['enabled'],anti_scam_accion=action,scam_timeout_hours=hours,protectuser=p['credential'],scam_custom_domains=list(dict.fromkeys(('.' if x.strip().startswith('.') else '')+host_of(x.strip()) for x in domains if x.strip())),scam_custom_phrases=list(dict.fromkeys(x.strip() for x in phrases if len(x.strip())>=8)))
    elif op=='image_add':
        rows=list(c.get('scam_custom_images',[]))
        if len(rows)>=20:raise ValueError('Máximo 20 imágenes')
        try:
            raw=base64.b64decode(p.get('data',''),validate=True)
            if len(raw)>1048576:raise ValueError()
            h,v=image_hash(raw)
        except Exception:raise ValueError('Imagen inválida o mayor de 1 MB') from None
        pair=[h,v]
        if pair not in rows:rows.append(pair)
        c['scam_custom_images']=rows
    elif op=='image_remove':
        rows=list(c.get('scam_custom_images',[]));idx=p.get('index')
        if type(idx) is not int or not 0<=idx<len(rows):raise ValueError('Imagen inexistente')
        rows.pop(idx);c['scam_custom_images']=rows
    else:raise ValueError('Acción inválida')

async def send_notice(dest,title,body,kind):
    import discord
    from nexus_ui import banner
    e=discord.Embed(title=title,description=body,color=0xB93346,timestamp=discord.utils.utcnow());e.set_footer(text='NexusGuard · Security Center');opts=banner(e,kind)
    from nexus_event_studio import apply
    apply(e,getattr(dest,'guild',None),'notice_credentials')
    try:await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**opts)
    except discord.HTTPException:return False
    finally:
        if 'file' in opts:opts['file'].close()
    return True

async def protect_message(message,c,log=None):
    import discord
    kind=credential_kind(message.content,c)
    if not c.get('protectuser') or not kind:return False
    try:await message.delete();removed=True
    except discord.NotFound:removed=True
    except discord.HTTPException:removed=False
    await send_notice(message.author,'✦ Credential detected','No se permite la filtración de tus credenciales. '+('El mensaje fue eliminado. ' if removed else 'No pude eliminarlo: bórralo inmediatamente. ')+ 'Revoca y reemplaza la clave en el servicio correspondiente. Nunca compartas tokens o claves API. No se ha copiado tu credencial.','credential_v142')
    if log:
        await log('ProtectUser · Credencial detectada',f'Usuario: {message.author.id} · Canal: {message.channel.id} · Tipo: {kind} · '+('Mensaje eliminado' if removed else 'No se pudo eliminar')+' · Contenido oculto')
    return True

def global_rows():
    rows=read_json(GLOBAL_FILE,{})
    if not isinstance(rows,dict):raise ValueError('Registro de bans inválido; no se ha sobrescrito.')
    # Preserve older records; their key is the authoritative Discord ID.
    if not all(isinstance(v,dict) and re.fullmatch(r'[0-9]{15,22}',k) for k,v in rows.items()):
        raise ValueError('Hay registros antiguos con formato desconocido. No se han eliminado ni sobrescrito.')
    return {k:{**v,'id':k} for k,v in rows.items()}


def global_action(uid,p,owner_ids,bot_id=None):
    if uid not in owner_ids:raise PermissionError('Solo el propietario del bot.')
    if not isinstance(p,dict):raise ValueError('Solicitud inválida')
    rows=global_rows();op=p.get('action')
    if op=='list':return {'rows':list(rows.values())}
    targets=p.get('ids') if op in ('ban_many','remove_many') else [p.get('id','')]
    if not isinstance(targets,list) or not 1<=len(targets)<=50 or any(not isinstance(t,str) or not re.fullmatch(r'[0-9]{15,22}',t) or not 0<int(t)<2**64 or t!=str(int(t)) for t in targets):raise ValueError('Introduce de 1 a 50 IDs válidos de Discord.')
    targets=list(dict.fromkeys(targets));changed=[];skipped=[]
    if op in ('ban','ban_many','edit'):
        if any(int(t) in owner_ids or int(t)==bot_id for t in targets):raise ValueError('ID protegido; no se registró ningún cambio.')
        reason=p.get('reason','')
        if not isinstance(reason,str) or not 3<=len(reason.strip())<=500 or credential_kind(reason):raise ValueError('Motivo inválido (3–500 caracteres, sin credenciales)')
        mode=p.get('mode','embed');public=p.get('public',True)
        if mode not in ('embed','text') or type(public) is not bool:raise ValueError('Modo de aviso inválido')
        for target in targets:
            if op=='edit':
                if target not in rows:raise ValueError('No se encontró el usuario.')
                rows[target].update(reason=reason.strip(),mode=mode,public=public,updated_at=int(time.time()));changed.append(target)
            elif target in rows:skipped.append(target)
            else:
                rows[target]={'id':target,'reason':reason.strip(),'actor':str(uid),'at':int(time.time()),'mode':mode,'public':public};changed.append(target)
    elif op in ('remove','remove_many'):
        for target in targets:
            if target in rows:rows.pop(target);changed.append(target)
            else:skipped.append(target)
    else:raise ValueError('Acción inválida')
    if changed:atomic_json(GLOBAL_FILE,rows)
    return {'rows':list(rows.values()),'changed':changed,'skipped':skipped}


def remember_global_user(user):
    # Never create a ban from a name; names are display metadata only.
    rows=global_rows();key=str(user.id)
    if key not in rows:return False
    name=str(getattr(user,'name','') or '')[:100]
    display=str(getattr(user,'global_name',None) or getattr(user,'display_name',None) or name)[:100]
    if not name:return False
    if rows[key].get('username')==name and rows[key].get('display_name')==display:return False
    rows[key].update(username=name,display_name=display)
    atomic_json(GLOBAL_FILE,rows);return True


def public_channel(g,exclude=None):
    import discord
    if not g.me:return None
    candidates=[g.system_channel]+[c for c in g.text_channels if re.search(r'(?<![\w])(?:general|chat|community|comunidad|publico|público)(?![\w])',c.name.casefold())]
    for c in candidates:
        if not isinstance(c,discord.TextChannel) or c==exclude:continue
        p=c.permissions_for(g.me);everyone=c.permissions_for(g.default_role)
        if everyone.view_channel and everyone.send_messages and p.view_channel and p.send_messages:return c
    # No arbitrary channel (rules, announcements, etc.).
    return None

async def global_notice(dest,member,row,success,public=False):
    import discord
    from pathlib import Path
    from nexus_ui import banner
    mode=row.get('mode','embed');title='Acceso global bloqueado' if success else 'Ban global pendiente · sin permisos'
    name=discord.utils.escape_markdown(member.display_name)
    reason='Bloqueo de seguridad global. El equipo de moderación dispone de los detalles.' if public else discord.utils.escape_markdown(row['reason'])
    result='Acceso revocado por NexusGuard.' if success else 'Discord rechazó el ban. Revisa los permisos y la jerarquía.'
    e=discord.Embed(title='✦ '+title,description=result,color=0xB93346,timestamp=discord.utils.utcnow())
    e.set_author(name='NEXUSGUARD / GLOBAL DEFENSE');e.set_thumbnail(url=member.display_avatar.url)
    e.add_field(name='Usuario',value=f'{name} (`{member.id}`)',inline=False);e.add_field(name='Motivo',value=reason,inline=False)
    e.set_footer(text='Nexus Studios © · Global Security / Contacta con soporte para revisión')
    opts=banner(e,'globalban_v142');url='https://crimsonguard.onrender.com/studio/banner/globalban_v142'
    if not opts:e.set_image(url=url)
    if hasattr(dest,'permissions_for'):
        perm=dest.permissions_for(member.guild.me)
        if not perm.attach_files and 'file' in opts:opts.pop('file').close();e.set_image(url=url)
        if not perm.embed_links:mode='text'
    kwargs={'allowed_mentions':discord.AllowedMentions.none()}
    if mode=='text':
        kwargs['content']=f'**✦ {title}**\nUsuario: {name} (`{member.id}`)\nMotivo: {reason}\n{result}\nNexusGuard · Global Defense'+('\n'+url if not opts else '')
    else:
        from nexus_event_studio import apply
        apply(e,member.guild,'notice_globalban')
        kwargs['embed']=e
    try:await dest.send(**kwargs,**opts);return True
    except discord.HTTPException:return False
    finally:
        if 'file' in opts:opts['file'].close()

async def global_join(bot,member):
    import discord,config
    if member.id in config.OWNER_IDS or member.id==bot.user.id:return False
    row=read_json(GLOBAL_FILE,{}).get(str(member.id))
    if not row:return False
    g=member.guild
    try:remember_global_user(member)
    except (ValueError,OSError):pass
    try:
        await g.ban(member,reason='NexusGuard: ban global · '+row['reason'][:400],delete_message_seconds=0);success=True
    except discord.HTTPException:success=False
    if success:await global_notice(member,member,row,True)
    owner=g.owner
    if owner is None:
        try:owner=await bot.fetch_user(g.owner_id)
        except discord.HTTPException:pass
    if owner:await global_notice(owner,member,row,success)
    c=bot.v12_get_cfg(g.id);staff=None
    from nexus_audit_logs import staff_channel
    for key in ('audit_log_staff','audit_log_general','log_channel'):
        try:channel=g.get_channel(int(c.get(key) or 0))
        except (ValueError,TypeError):continue
        if staff_channel(g,channel):staff=channel;break
    if staff:await global_notice(staff,member,row,success)
    if success and row.get('public',True):
        channel=None
        try:
            from nexus_announcements import ensure_notice_channel
            channel=await ensure_notice_channel(g)
        except Exception:
            channel=None
        if channel is None or channel == staff or not channel.permissions_for(g.default_role).view_channel:
            channel=public_channel(g,staff)
        if channel:
            await global_notice(channel,member,row,success,public=True)
    return success

async def disabled_notice(i):
    import discord
    from nexus_privacy import staff_allowed
    from nexus_ui import banner
    from nexus_v14 import personal
    lang=personal(i.user.id).get('lang') or str(i.locale).split('-')[0]
    translations={
      'es':('Comando desactivado','Este comando no está disponible en este servidor.','Puedes activarlo desde el dashboard.','Abrir dashboard'),
      'en':('Command disabled','This command is unavailable on this server.','You can enable it in the dashboard.','Open dashboard'),
      'pt':('Comando desativado','Este comando não está disponível neste servidor.','Você pode ativá-lo no painel.','Abrir painel'),
      'fr':('Commande désactivée','Cette commande est indisponible sur ce serveur.','Vous pouvez la réactiver dans le tableau de bord.','Ouvrir le tableau de bord'),
      'de':('Befehl deaktiviert','Dieser Befehl ist auf diesem Server nicht verfügbar.','Du kannst ihn im Dashboard aktivieren.','Dashboard öffnen')}
    title,body,admin,link=translations.get(lang,translations['en'])
    staff=staff_allowed(i.user,i.guild)
    e=discord.Embed(title='✦ '+title,description=body+('\n\n'+admin if staff else ''),color=0xD4AF37);e.set_footer(text='NexusGuard · Command Center');opts=banner(e,'command_off_v142')
    kwargs=dict(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
    if staff:
        view=discord.ui.View();view.add_item(discord.ui.Button(label=link,url=f'https://crimsonguard.onrender.com/server/{i.guild_id}#comandos'));kwargs['view']=view
    try:await (i.followup.send if i.response.is_done() else i.response.send_message)(**kwargs)
    finally:
        if 'file' in opts:opts['file'].close()

async def apply_existing(bot,uid):
    """Best effort for existing cached members. New joins are enforced independently."""
    import logging
    for g in tuple(bot.guilds):
        member=g.get_member(uid)
        if member is not None:
            try:await global_join(bot,member)
            except Exception as exc:logging.getLogger(__name__).warning('Global ban: guild %s, %s',g.id,type(exc).__name__)
