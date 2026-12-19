"""NexusGuard presentation, slash routing and utilities."""
import ast
import contextvars
import io
import logging
import operator
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import discord
from discord import app_commands
from discord.ext import commands
from nexus_routes import GROUPS, GLOBAL_ONLY
import config
from nexus_privacy import staff_allowed, private_info, public_command, GUILD_INFO, SENSITIVE, global_data
from nexus_embed_studio import apply_style, usable_emoji

log = logging.getLogger(__name__)
STYLE = contextvars.ContextVar('nexus_style', default={})
COMMAND_STYLE = contextvars.ContextVar('nexus_command_style', default=None)

def set_command_style(bot,guild,path):
    COMMAND_STYLE.set((bot,guild,path))

def command_style(embed,guild):
    active=COMMAND_STYLE.get()
    if not active or not guild or not isinstance(embed,NexusEmbed) or getattr(embed,'_nexus_denied',False): return {}
    bot,g,path=active
    if not g or g.id!=guild.id or not getattr(bot,'embed_config',None): return {}
    styles=bot.embed_config(guild.id).get('embed_styles',{})
    if not isinstance(styles,dict): return {}
    from nexus_embed_studio import effective_style
    style,source=effective_style(bot,guild,path,styles.get(path,{}))
    if not isinstance(style,dict): return {}
    apply_style(embed,bot,source,path,style)
    return style
ASSETS = Path(__file__).resolve().parent / 'assets'
COLORS = {0x3498db:0x6574F7,0x2ecc71:0x20C997,0xe74c3c:0xEF5675,0xf39c12:0xF4B860,0x95a5a6:0x8293AE,0x8b0000:0x7856D9,0x5865f2:0x7270F5}
EMOJIS = {
    'shield': ('nexus_shield','shield','guard','security','protection','secure','antiraid','antinuke','defense'),
    'success': ('nexus_success','success','check','verified','checkmark','approved','valid','done','correct'),
    'error': ('nexus_error','error','cross','danger','failed','denied','wrong','blocked'),
    'music': ('nexus_music','music','equalizer','audio','sound','wave','song'),
    'loading': ('nexus_loading','loading','spinner','working','process','hourglass'),
    'star': ('nexus_star','star','sparkles','shiny','sparkle','premium'),
    'staff': ('nexus_staff','staff','moderation','admin','mod','owner','police'),
    'ticket': ('nexus_ticket','ticket','support','helpdesk','report','appeal'),
    'alert': ('nexus_alert','alert','warning','attention','notice','caution'),
    'community': ('nexus_community','community','gift','event','welcome','users','people'),
    'system': ('nexus_system','system','settings','config','gear','terminal','maintenance'),
    'ai': ('nexus_ai','ai','artificial_intelligence','brain','robot','bot'),
}
# Unicode is only a last resort when neither server nor application emojis are available.
FALLBACK = {'shield':'◈','success':'✧','error':'◆','music':'♫','loading':'◌','star':'✦','staff':'♛','ticket':'▣','alert':'⟡','community':'✿','system':'⌘','ai':'⌬'}


def _emoji_items(bot, guild):
    result=[]; seen=set()
    for item in [*(getattr(guild,'emojis',()) or ()),*(getattr(bot,'brand_emojis',()) or ())]:
        try:
            if not usable_emoji(item) or str(item.id) in seen: continue
            seen.add(str(item.id)); result.append(item)
        except (AttributeError,TypeError):
            continue
    return result


def _name_matches(item, aliases):
    name=str(getattr(item,'name','')).casefold().replace('-', '_')
    if name in aliases: return True
    return any(len(alias)>=5 and (name.startswith(alias+'_') or name.endswith('_'+alias)) for alias in aliases)


def set_style_context(bot, guild):
    # Match semantic emoji names first, then use other available animated
    # server/application emojis before falling back to decorative symbols.
    picked={}; items=_emoji_items(bot,guild); used=set()
    animated=[e for e in items if getattr(e,'animated',False)]
    static=[e for e in items if not getattr(e,'animated',False)]
    fallback_pool=animated or static
    fallback_cursor=0
    for key,names in EMOJIS.items():
        configured=os.getenv('NEXUS_EMOJI_'+key.upper(),'').strip()
        if re.fullmatch(r'<a?:[A-Za-z0-9_]{2,32}:\d{17,22}>',configured):
            picked[key]=configured; continue
        if configured:
            valid=[e for e in items if str(e.id)==configured] if configured.isdigit() else [e for e in items if str(getattr(e,'name','')).casefold()==configured.casefold()]
        else:
            valid=[e for e in items if _name_matches(e,set(names))]
        valid.sort(key=lambda e:(not bool(getattr(e,'animated',False)),str(getattr(e,'name','')).casefold()))
        chosen=valid[0] if valid else None
        if chosen is None and fallback_pool:
            remaining=[e for e in fallback_pool if str(e.id) not in used]
            pool=remaining or fallback_pool
            chosen=pool[fallback_cursor % len(pool)]
            fallback_cursor+=1
        if chosen is not None:
            picked[key]=str(chosen); used.add(str(chosen.id))
    STYLE.set(picked)


def emoji(key):
    return STYLE.get().get(key,FALLBACK.get(key,'✦'))


_TITLE_EMOJI_KEYS={'maintenance':'system','support':'ticket','security':'shield','staff':'staff','community':'community','music':'music','welcome':'community','help':'star','ai':'ai','web':'star','coins':'star','premium':'star','enabled_v12':'success','disabled_v12':'alert','antilinks_v12':'shield','antiinvite_v12':'shield'}
_LEGACY_MARKER_KEYS={'✅':'success','❌':'error','🛡️':'shield','🎵':'music','⏳':'loading','⚠️':'alert','🎫':'ticket','🎉':'community','⚙️':'system','✦':'star','★':'star','☆':'star','⭐':'star'}
_LEGACY_MARKER_KEYS.update({value:key for key,value in FALLBACK.items()})
_LEGACY_TITLE_MARKERS=tuple(_LEGACY_MARKER_KEYS)


def format_embed_title(title, key=None):
    if not isinstance(title,str) or not title.strip(): return title
    value=title.strip()
    if re.match(r'^<a?:[A-Za-z0-9_]{2,32}:\d{17,22}>',value): return value[:256]
    marker_key=key
    for symbol in sorted(_LEGACY_TITLE_MARKERS,key=len,reverse=True):
        if value.startswith(symbol):
            value=value[len(symbol):].lstrip(' ·:—-')
            if marker_key is None and symbol!='✦':
                marker_key=_LEGACY_MARKER_KEYS[symbol]
            break
    if not value: value='NexusGuard'
    if marker_key is None:
        marker_key=_TITLE_EMOJI_KEYS.get(title_kind(value),'star')
    marker=emoji(marker_key)
    return (marker+' '+value)[:256] if marker else value[:256]

def apply_default_branding(embed):
    # Apply animated brand emoji conversion to any Discord embed instance.
    if not isinstance(embed,discord.Embed): return embed
    if isinstance(getattr(embed,'title',None),str) and embed.title:
        embed.title=format_embed_title(embed.title)
    if isinstance(getattr(embed,'description',None),str):
        embed.description=style_text(embed.description)
    for index,field in enumerate(getattr(embed,'fields',())):
        name=style_text(field.name); value=style_text(field.value)
        if name!=field.name or value!=field.value:
            embed.set_field_at(index,name=name,value=value,inline=field.inline)
    return embed


def style_text(text):
    if not isinstance(text,str): return text
    # Remove old terminal frames, retaining the contents and Markdown.
    if any(c in text for c in '┌└╔╚│┃║'):
        text='\n'.join(re.sub(r'^\s*[│┃║]\s?', '', line).rstrip('│┃║ ') for line in text.splitlines() if not re.fullmatch(r'\s*[┌┐└┘╔╗╚╝─━═]+\s*',line))
    # Do not turn genuine multiline code or tables into styled headings.
    text=re.sub(r'^```(?:yaml|fix|diff)\s*\n([^\n`]+)\n```$',r'### \1',text.strip())
    for symbol,key in [('✅','success'),('❌','error'),('🛡️','shield'),('🎵','music'),('⏳','loading'),('⚠️','alert'),('🎫','ticket'),('🎉','community'),('⚙️','system')]:
        marker=STYLE.get().get(key)
        if marker: text=text.replace(symbol,marker)
    return text

# Important command categories use local animated banners. Existing user images win.
COMMAND_BANNERS = {
    **dict.fromkeys(('ban','unban','kick','timeout','untimeout','mute','unmute','warn','unwarn','clearwarns','purge','lockall','unlockall','emergency','scan','scanalt','exportarsanciones'),'staff'),
    **dict.fromkeys(('antiraid','antibots','antialts','antiscam','blacklist','whitelist','captcha','fix_captcha','fix_captcha_role'),'security'),
    **dict.fromkeys(('ticket','ticket_close','setticket','report','reportes','resolver','apelar','apelaciones','aprobar','denegar'),'support'),
    **dict.fromkeys(('giveaway','poll','endpoll','anuncio','ultimoanuncio','setanuncios','sugerencias','alianzas','setalianza'),'community'),
    **dict.fromkeys(('mantenimiento','estado','backup','snapshots','restaurar_snapshot','setlog','addadmin','deladmin','sync','forcesync'),'maintenance'),
    **dict.fromkeys(('ayuda','vercomandosusers','comandos_menu','comandos_embed'),'help'),
    **dict.fromkeys(('webs',),'web'),
}
COMMAND_BANNERS.update({'ban':'ban','kick':'kick','timeout':'mute','mute':'mute','unban':'restore','unmute':'restore','untimeout':'restore','dashboard':'dashboard','antibots':'antibots','antibots_allow':'antibots','antibots_deny':'antibots','allowbot':'antibots','denybot':'antibots','coins':'coins','daily':'coins','work':'coins','setlog':'logs_configured','unsetlog':'logs_configured','logstatus':'logs_configured','check_logs':'logs_configured'})
COMMAND_BANNERS.update(dict.fromkeys(('faq','faq_add','faq_remove','sugerir','aprobar_sug','denegar_sug','resolver','reportes','report','alianzas','removealianza','upvote','downvote','profile','setdesc','nivel','top'),'community'))
COMMAND_BANNERS.update(dict.fromkeys(('antipalabras','antieveryone','antinick','antizalgo','antimayusculas','antirepeticion','antimassdm','antivpn','antialts_umbral','antialts_accion','antiscam_accion','setrolverificacion'),'security'))
COMMAND_BANNERS.update(dict.fromkeys(('automessage','stopautomessage','setwelcome','setwelcomeimg','setgoodbye','test_welcome'),'welcome'))
COMMAND_BANNERS.update(dict.fromkeys(('play','pause','resume','stop','skip','queue','volume','loop','loopqueue','shuffle','nowplaying','join','leave','remove','clearqueue'),'music'))
COMMAND_BANNERS.update({'antiscam':'scam_v142','antialts':'alts_v142','antizalgo':'zalgo_v142','antimassdm':'dm_v142'})
COMMAND_BANNERS.update(dict.fromkeys(('ticket_close','setticket','ticket'),'tickets_v12'))
CATEGORY_NAMES={'enabled_v12':'CONTROL / ACTIVATION','disabled_v12':'CONTROL / DEACTIVATION','antilinks_v12':'SECURITY / LINK SHIELD','antiinvite_v12':'SECURITY / INVITE SHIELD','staff':'STAFF / MODERATION','security':'SECURITY / DEFENSE','support':'SUPPORT / TICKETS','community':'COMMUNITY / EVENTS','maintenance':'SYSTEM / CONTROL','music':'MUSIC / PLAYER','help':'GUIDE / COMMANDS','welcome':'WELCOME / ONBOARDING','ai':'AI / STUDIO','web':'WEB / LINKS','coins':'ECONOMY / WALLET'}

def title_kind(title):
    t=(title or '').casefold()
    if 'anti-link' in t or 'antilink' in t or 'enlace bloqueado' in t:return 'antilinks_v12'
    if 'anti-invite' in t or 'antiinvite' in t or 'invitación bloqueada' in t:return 'antiinvite_v12'
    if re.search(r'\b(?:desactivad[oa]s?|inactiv[oa]s?|disabled|off)\b',t): return 'disabled_v12'
    if re.search(r'\b(?:activad[oa]s?|activ[oa]s?|enabled|on)\b',t): return 'enabled_v12'
    for kind, words in [('maintenance',('mantenimiento','diagnóstico','backup','snapshot')),('support',('ticket','apelación','reporte','soporte')),('security',('raid','nuke','scam','captcha','protección','blacklist','whitelist','verificación','acceso restringido','permiso')),('staff',('bane','expul','sanción','warn','advertencia','moderación','timeout','silenci','staff')),('community',('anuncio','sorteo','votación','sugerencia','alianza','faq','preguntas frecuentes','nivel','perfil','reputación')),('music',('nexus music','reproduciendo','canción','cola musical','reproductor','volumen')),('welcome',('bienvenido','bienvenida')),('help',('comandos','ayuda'))]:
        if any(word in t for word in words): return kind
    for kind, words in [('ai',('nexus ai','ia no disponible','estado de nexus ai','motor de ia','contexto limpiado')),('web',('webs oficiales','enlaces del proyecto','portal web','sitios oficiales'))]:
        if any(word in t for word in words): return kind
    if any(x in t for x in ('monedas','recompensa','economía','saldo','banco','trabajo')):return 'coins'
    if any(x in t for x in ('premium','membresía','suscripción')):return 'premium'
    return None

class NexusEmbed(discord.Embed):
    """Brand hierarchy, Discord-safe fields and original custom overrides."""
    def __init__(self, **kwargs):
        color=kwargs.get('color',kwargs.get('colour'))
        if isinstance(color,int):
            kwargs.pop('colour',None); kwargs['color']=COLORS.get(color,color)
        elif color is None: kwargs['color']=0xD4AF60
        kwargs.setdefault('timestamp',datetime.now(timezone.utc))
        if isinstance(kwargs.get('title'),str):
            clean_title=kwargs['title'].replace('**','').strip()
            kwargs['title']=format_embed_title(clean_title)
        if 'description' in kwargs and isinstance(kwargs['description'],str): kwargs['description']=style_text(kwargs['description'])[:4096]
        super().__init__(**kwargs)
        self._nexus_auto_emoji_prefix=isinstance(kwargs.get('title'),str) and bool(kwargs['title'])
        self.set_footer(text='NEXUSGUARD  /  Nexus Studios')
        self.set_author(name='NEXUSGUARD  /  '+CATEGORY_NAMES.get(title_kind(self.title),'SYSTEM'))
    def to_dict(self):
        result=super().to_dict()
        if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1' and not (result.get('image') or {}).get('url'):
            state=title_kind(self.title)
            active=COMMAND_STYLE.get()
            path=active[2] if active and len(active)>2 else ''
            # No state from other guilds is read: only the command name selects a local public asset.
            kind=state or COMMAND_BANNERS.get(path.rsplit(' ',1)[-1]) or 'maintenance'
            if getattr(self,'_nexus_denied',False):kind='security'
            if (ASSETS/(kind+'.gif')).is_file():result['image']={'url':'https://www.nexusforms.lat/studio/banner/'+kind}
        return result
    def add_field(self, *, name, value, inline=True):
        if len(self.fields)>=25: return self
        name=(style_text(str(name)).strip() or 'Detalles')[:256]
        value=(style_text(str(value)).strip() or '—')[:1024]
        remaining=6000-len(self)-len(name)
        if remaining<=0: return self
        return super().add_field(name=name,value=value[:remaining],inline=inline)


def access_denied(description='No tienes permiso para ejecutar este comando.'):
    e=NexusEmbed(title='✦ Acceso restringido',description='> **CENTRO DE SEGURIDAD · PERMISOS**\n\n'+str(description or 'No tienes permiso.')[:1800]+'\n\nSi necesitas acceso, consulta con un administrador autorizado.',color=0xB93346)
    e.set_author(name='NEXUSGUARD  /  ACCESS CONTROL')
    e.set_footer(text='NexusGuard · Protección activa · Nexus Studios')
    e._nexus_denied=True
    # Also works for older callbacks that send embeds directly, without the themed sender.
    if os.getenv('NEXUS_ANIMATED_BANNERS','1')=='1':
        e.set_image(url='https://www.nexusforms.lat/studio/banner/security')
    return e

def studio_embed(title, description='', *, kind='shield', color=0x7270F5):
    normalized=str(title).casefold()
    if kind=='error' and any(t in normalized for t in ('sin permiso','acceso restringido','acceso denegado','no autorizado','nexus security')):
        return access_denied(description)
    desc=str(description or '').strip()
    names={'success':'CONTROL / CONFIRMED','error':'CONTROL / ACTION REQUIRED','alert':'SECURITY / ALERT','shield':'CONTROL / OVERVIEW','loading':'SYSTEM / SERVICE STATUS','staff':'STAFF / OPERATIONS','music':'MUSIC / PLAYER','ticket':'SUPPORT / TICKETS','community':'COMMUNITY / EVENTS','system':'CONTROL / CONFIGURATION'}
    clean_title=str(title or 'NexusGuard').strip().lstrip('✅❌⚠️🛡️✦ ').strip() or 'NexusGuard'
    e=NexusEmbed(title='✦ '+clean_title[:254],description=desc[:4096],color=color)
    e.set_author(name='NEXUSGUARD / '+CATEGORY_NAMES.get(title_kind(clean_title),names.get(kind,'CONTROL CENTER')))
    e.set_footer(text='Nexus Studios © · '+({'success':'Acción confirmada','error':'Acción no completada','alert':'Aviso de seguridad'}.get(kind,'Control Center')))
    return e

def banner(embed, kind):
    path=ASSETS/(kind+'.gif')
    if path.is_file():
        embed.set_image(url='attachment://'+path.name)
        return {'file':discord.File(path,filename=path.name)}
    return {}

def auto_banner(embed,guild=None,*,kind=None,channel=None):
    if getattr(embed,'_nexus_denied',False):
        if os.getenv('NEXUS_ANIMATED_BANNERS','1')!='1':
            embed.set_image(url=None); return {}
        if guild and channel and hasattr(channel,'permissions_for') and guild.me and not channel.permissions_for(guild.me).attach_files: return {}
        return banner(embed,'security')
    style=command_style(embed,guild)
    if os.getenv('NEXUS_ANIMATED_BANNERS','1')!='1' or getattr(embed.image,'url',None): return {}
    from nexus_embed_studio import BANNERS
    custom=style.get('banner')
    if style.get('banner_upload') and (not guild or not channel or not hasattr(channel,'permissions_for') or not guild.me or channel.permissions_for(guild.me).attach_files):
        from nexus_embed_studio import uploaded_banner
        try:return uploaded_banner(embed,style['banner_upload'])
        except ValueError:pass
    if style.get('banner_url'):
        embed.set_image(url=style['banner_url']);return {}
    active=COMMAND_STYLE.get()
    if active and guild and getattr(active[1],'id',None)==guild.id:
        from nexus_premium import REQUIRED
        if active[2] in REQUIRED: kind='premium'
    state_kind=title_kind(embed.title)
    if state_kind in {'enabled_v12','disabled_v12','antilinks_v12','antiinvite_v12'} and kind not in {'antiraid','antinuke','premium_antiraid','premium_antinuke','restore'}:kind=state_kind
    kind=custom if custom in BANNERS else kind or state_kind
    if not kind: kind='maintenance'
    url=os.getenv('NEXUS_BANNER_'+kind.upper()+'_URL','').strip()
    if url.startswith('https://') and custom not in BANNERS:
        embed.set_image(url=url); return {}
    if guild and channel and hasattr(channel,'permissions_for') and guild.me and not channel.permissions_for(guild.me).attach_files:
        if kind=='coins': embed.set_image(url='https://www.nexusforms.lat/studio/banner/coins')
        return {}
    return banner(embed,kind)

async def send_access_denied(interaction,description='No tienes permiso para ejecutar este comando.'):
    e=access_denied(description)
    guild=getattr(interaction,'guild',None)
    if guild:
        from nexus_translation import lookup
        cfg=getattr(interaction.client,'v12_get_cfg',lambda _:{})(guild.id)
        lang=cfg.get('control_lang','es');mode=cfg.get('control_translation','normal')
        if lang!='es':
            e.title='✦ '+lookup(lang,'Acceso restringido',mode)
            # Preserve dynamic reasons; translate only known static strings.
            if description=='No tienes permiso para ejecutar este comando.':e.description=lookup(lang,description,mode)
    opts=auto_banner(e,guild,channel=getattr(interaction,'channel',None))
    response=interaction.response
    done=getattr(response,'is_done',lambda:False)()
    sender=interaction.followup.send if done else response.send_message
    try:
        return await sender(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**opts)
    finally:
        if 'file' in opts: opts['file'].close()

async def themed_interaction_send(interaction, *args, followup=False, **kwargs):
    """Opt-in styling for direct slash responses. Never change visibility or payload semantics."""
    e=kwargs.get('embed')
    if interaction.guild:
        set_style_context(interaction.client,interaction.guild)
        if e is not None:apply_default_branding(e)
        for item in kwargs.get('embeds') or ():apply_default_branding(item)
    if isinstance(e,NexusEmbed) and interaction.guild:
        set_command_style(interaction.client,interaction.guild,getattr(interaction.command,'qualified_name',''))
        style=command_style(e,interaction.guild)
        if 'file' not in kwargs and 'files' not in kwargs:
            kwargs.update(auto_banner(e,interaction.guild,kind=style.get('banner') or COMMAND_BANNERS.get(getattr(interaction.command,'name','')),channel=interaction.channel))
    if interaction.guild:
        from nexus_translation import translate_embed,lookup
        cfg=getattr(interaction.client,'v12_get_cfg',lambda _:{})(interaction.guild.id)
        if e is not None:await translate_embed(e,cfg)
        for item in kwargs.get('embeds') or ():await translate_embed(item,cfg)
        if e is not None:apply_default_branding(e)
        for item in kwargs.get('embeds') or ():apply_default_branding(item)
        lang=cfg.get('control_lang','es');mode=cfg.get('control_translation','normal')
        if lang!='es':
            if args and isinstance(args[0],str):args=(lookup(lang,args[0],mode),*args[1:])
            elif isinstance(kwargs.get('content'),str):kwargs['content']=lookup(lang,kwargs['content'],mode)
    sender=interaction.followup.send if followup else interaction.response.send_message
    return await sender(*args,**kwargs)

class NexusContext(commands.Context):
    async def send(self,*args,**kwargs):
        set_style_context(self.bot,self.guild)
        e=kwargs.get('embed')
        if self.guild:
            from nexus_translation import translate_embed,lookup
            cfg=getattr(self.bot,'v12_get_cfg',lambda _:{})(self.guild.id)
            if e is not None:await translate_embed(e,cfg)
            for item in kwargs.get('embeds') or ():await translate_embed(item,cfg)
            if e is not None:apply_default_branding(e)
            for item in kwargs.get('embeds') or ():apply_default_branding(item)
            if cfg.get('control_lang','es')!='es':
                if args and isinstance(args[0],str):args=(lookup(cfg['control_lang'],args[0],cfg.get('control_translation','normal')), *args[1:])
                elif isinstance(kwargs.get('content'),str):kwargs['content']=lookup(cfg['control_lang'],kwargs['content'],cfg.get('control_translation','normal'))
        if isinstance(e,NexusEmbed):
            path=getattr(self.command,'qualified_name','')
            if self.command and getattr(self.command,'app_command',None): path=self.command.app_command.qualified_name
            set_command_style(self.bot,self.guild,path)
            command_style(e,self.guild)
            # Preserve author names set explicitly by specialized embeds.
            author=e.author.name or ''
            if author.startswith('NEXUSGUARD  /  ') and self.bot.user:
                e.set_author(name=author,icon_url=self.bot.user.display_avatar.url)
            if 'file' not in kwargs and 'files' not in kwargs:
                kind=COMMAND_BANNERS.get(getattr(self.command,'name','')) or title_kind(e.title)
                kwargs.update(auto_banner(e,self.guild,kind=kind,channel=self.channel))
        if self.interaction and self.command and (getattr(e,'_nexus_denied',False) or private_info(getattr(getattr(self.command,'app_command',None),'qualified_name',self.command.name))):
            if self.interaction.is_expired(): raise InteractionUnavailable('Interacción expirada')
            kwargs['ephemeral']=True
            kwargs['allowed_mentions']=discord.AllowedMentions.none()
        return await super().send(*args,**kwargs)

class SnowflakeID(commands.Converter):
    async def convert(self,ctx,argument):
        if not re.fullmatch(r'\d{17,22}',str(argument)):
            raise commands.BadArgument('Introduce el ID numérico completo de Discord.')
        return int(argument)

# Acknowledge hybrid slash commands before context construction and converters.
# Modal openers must keep the initial response available for send_modal().
MODAL_COMMANDS = {'customise','crimson_msg_owners','anuncio','mensajeservers'}
PRIVATE_DEFER = {'votesemanal','nivelset','antiraid','mute','unmute','antibots','antibots_allow','antibots_deny','allowbot','denybot','ayuda','vercomandosusers','say','sync','forcesync','estado','diagnostico','staffpanel','comandos_menu','comandos_embed','list','listban','bans','serverinfo','channelinfo','rolinfo','roles','logstatus','check_logs','antipalabras_list','antilinks_list','antibots_list','antialts_historial','listbots','snapshots','userinfo','warns','exportarsanciones','scan','scanalt','reportes','apelaciones','verapelacion','admins','listvip','pid','trust','sugerencias'}

class InteractionUnavailable(commands.CheckFailure):
    """The initial response cannot be made; do not execute the command."""

def stale_interaction(error):
    pending=[error]; seen=set()
    while pending:
        current=pending.pop()
        if current is None or id(current) in seen: continue
        seen.add(id(current))
        if isinstance(current,InteractionUnavailable): return True
        if isinstance(current,discord.HTTPException) and current.code in (10062,40060): return True
        pending.extend([getattr(current,'original',None),getattr(current,'__cause__',None)])
    return False

async def acknowledge_hybrid(interaction,name,private=False):
    if name in MODAL_COMMANDS or interaction.response.is_done(): return True
    try:
        await interaction.response.defer(ephemeral=private or name in PRIVATE_DEFER,thinking=True)
        return True
    except discord.InteractionResponded:
        return True
    except discord.HTTPException as error:
        if not stale_interaction(error): raise
        log.warning('Interacción descartada: /%s (Discord %s). Reintenta el comando; comprueba latencia y que solo haya una instancia.',name,error.code)
        return False

class NexusTree(app_commands.CommandTree):
    def _get_app_command_options(self, data):
        # Discord can retain an old global/guild registration after a deploy.
        # Resolve only exact, known owner paths; interaction_check authorizes them.
        try:
            return super()._get_app_command_options(data)
        except (app_commands.CommandNotFound, app_commands.CommandSignatureMismatch):
            from nexus_owner_scope import legacy_owner_command
            result=legacy_owner_command(self.client,data)
            if result is not None:return result
            raise
    async def interaction_check(self, interaction):
        try:
            return await self.check_and_acknowledge(interaction)
        except discord.HTTPException as error:
            if stale_interaction(error):
                log.warning("Interacción ya no disponible (Discord %s)",error.code)
                return False
            raise
    async def check_and_acknowledge(self, interaction):
        bot=interaction.client
        if not getattr(bot,'nexus_initialized',False):
            await themed_interaction_send(interaction,'NexusGuard está preparando sus sistemas. Intenta de nuevo en unos segundos.',ephemeral=True)
            return False
        cmd=interaction.command
        name=getattr(cmd,'name','')
        path=getattr(cmd,'qualified_name',name)
        from nexus_owner_scope import owner_only
        if owner_only(path):
            if interaction.user.id not in config.OWNER_IDS:
                await send_access_denied(interaction,'Solo el propietario global del bot.')
                return False
            # Global operations must not depend on local server toggles or premium.
            # Also avoid server-customized embeds on administrative replies.
            STYLE.set({});set_command_style(bot,None,path)
            if isinstance(getattr(cmd,'wrapped',None),commands.HybridCommand):
                return await acknowledge_hybrid(interaction,name,private=True)
            return True
        # Global AI maintenance precedes server toggles and premium checks.
        if path=='ia preguntar' and interaction.guild and getattr(bot,'nexus_ai',None) and not bot.nexus_ai.enabled:
            from nexus_ai_discord import disabled_interaction
            await disabled_interaction(interaction)
            return False
        set_style_context(bot,interaction.guild)
        set_command_style(bot,interaction.guild,path)
        if name=='nivelset' and (not interaction.guild or interaction.user.id!=interaction.guild.owner_id):
            await send_access_denied(interaction,'Solo el propietario de este servidor puede establecer niveles.');return False
        if interaction.guild:
            from nexus_control_center import security_allowed
            if (path.startswith(('seguridad ','filtros ')) or name in {'antiraid','antinuke','antiraid-auto','antiraid-premium','antinuke-premium','canal-trampa','fix_captcha','captcha'}) and getattr(bot,'embed_config',lambda _:{})(interaction.guild.id).get('control_trust_only') and not security_allowed(interaction.user,interaction.guild,getattr(bot,'embed_config',lambda _:{})(interaction.guild.id)):
                await send_access_denied(interaction,'Este módulo está reservado a la lista de confianza.');return False
            from nexus_v14 import disabled
            if disabled(bot,interaction.guild,path):
                from nexus_v142_guard import disabled_notice
                await disabled_notice(interaction);return False
        if name in {'captcha','fix_captcha','fix_captcha_role','test_captcha','setrolverificacion'} and interaction.guild:
            from nexus_v12 import dashboard_only
            await dashboard_only(interaction,'Verificación');return False
        if name in {'antilinks','antilinks_add','antilinks_remove','antilinks_list','antiinvite','setticket','ticket','backup','snapshots','restaurar_snapshot','antiraid','antinuke','antiraid-auto','antiraid-premium','antinuke-premium'} and interaction.guild:
            from nexus_v12 import dashboard_only,premium_denied,rank
            if name!='ticket' and not staff_allowed(interaction.user,interaction.guild):
                await send_access_denied(interaction);return False
            if name in {'backup','snapshots','restaurar_snapshot'}:
                if rank(bot,interaction.guild)<3:await premium_denied(interaction)
                else:await dashboard_only(interaction,'Copias de seguridad')
                return False
            if name in {'antiraid','antinuke','antiraid-auto','antiraid-premium','antinuke-premium'}:
                if not rank(bot,interaction.guild):await dashboard_only(interaction,'AntiRaid / AntiNuke');return False
            else:
                await dashboard_only(interaction,'Tickets' if name in {'ticket','setticket'} else 'AntiLinks / AntiInvite');return False
        if private_info(path) and not staff_allowed(interaction.user,interaction.guild):
            await send_access_denied(interaction,'Esta información es exclusiva de administradores y propietarios.')
            return False
        if getattr(bot,'maintenance_check',lambda:False)() and interaction.user.id not in config.OWNER_IDS:
            await themed_interaction_send(interaction,embed=studio_embed('Mantenimiento','Vuelve en unos minutos.',kind='loading'),ephemeral=True)
            return False
        if interaction.guild is None and name not in {'apelar','ayuda','invite','time','calc','diagnostico','emojis'}:
            await interaction.response.send_message('Este comando necesita un servidor.',ephemeral=True)
            return False
        if name in {'antibots','antibots_allow','antibots_deny','allowbot','denybot'}:
            from nexus_moderation import dashboard_card
            if not staff_allowed(interaction.user,interaction.guild):
                await send_access_denied(interaction,'Solo administradores y propietarios.')
            else:
                e,v=dashboard_card(interaction.guild,restricted=True)
                await interaction.response.send_message(embed=e,view=v,ephemeral=True,**auto_banner(e,interaction.guild,kind='antibots',channel=interaction.channel))
            return False
        premium=getattr(bot,'premium',None)
        if premium:
            from nexus_premium import REQUIRED, deny
            if path in REQUIRED and not premium.check(interaction.user.id,path,getattr(interaction.guild,'id',None),claim=True):
                await deny(interaction,path); return False
        if name=='nivel' and interaction.type==discord.InteractionType.application_command:
            return await acknowledge_hybrid(interaction,name)
        if isinstance(getattr(cmd,'wrapped',None),commands.HybridCommand):
            # Protected hybrid commands may fail checks after acknowledgement.
            # Do not create a public deferred response for unauthorized callers.
            restricted=name!='afk' and bool(getattr(cmd.wrapped,'checks',())) and not (interaction.user.id in config.OWNER_IDS or interaction.user.id==getattr(interaction.guild,'owner_id',None))
            return await acknowledge_hybrid(interaction,name,private=restricted)
        return True
    async def on_error(self, interaction, error):
        if stale_interaction(error):
            log.warning('Interacción vencida o ya confirmada: /%s',getattr(interaction.command,'qualified_name','?'))
            return
        log.warning('Slash %s: %s',getattr(interaction.command,'qualified_name','?'),type(error).__name__,exc_info=error)
        message='No se pudo completar el comando. Comprueba los permisos y los parámetros.'
        if interaction.user.id in config.OWNER_IDS:
            cause=getattr(error,'original',error)
            code=getattr(cause,'code',None); http=getattr(cause,'status',None)
            # No exception strings, tokens, or command arguments in Discord.
            message += f"\nDiagnóstico: `{type(error).__name__}` / `{type(cause).__name__}`."
            if type(http) is int:message+=f" HTTP {http}."
            if type(code) is int:message+=f" Código {code}."
            if isinstance(error,(app_commands.CommandNotFound,app_commands.CommandSignatureMismatch)):
                message+=' Registro de Discord desactualizado. Usa Owner Studio → Sincronización.'
            message+=' Consulta el registro del servidor para más detalles.' 
        try:
            if isinstance(error,app_commands.CheckFailure):
                await send_access_denied(interaction,str(error) if str(error) and type(error) is app_commands.CheckFailure else 'No tienes permiso para ejecutar este comando.')
                return
            send=interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
            await themed_interaction_send(interaction,followup=interaction.response.is_done(),embed=studio_embed('No se pudo completar',message,kind='error',color=0xEF5675),ephemeral=True)
        except discord.HTTPException: pass

class NexusBot(commands.Bot):
    def __init__(self,*args,**kwargs):
        self.nexus_groups={}
        self.brand_emojis=[]
        super().__init__(*args,tree_cls=NexusTree,**kwargs)
    async def close(self):
        checkpoint=getattr(self,"storage_checkpoint",None)
        if checkpoint and not self.is_closed():
            try: await checkpoint()
            except Exception: log.warning("No se pudo sincronizar al cerrar")
        await super().close()
    async def get_context(self, origin, /, *, cls=NexusContext):
        return await super().get_context(origin,cls=cls)
    def add_command(self, command, /):
        group=GROUPS.get(command.name)
        app=getattr(command,'app_command',None)
        if group and app is not None:
            # Register the text callback/checks normally, then route its hybrid app to a group.
            command.app_command=None
            try: super().add_command(command)
            finally: command.app_command=app
            if group not in self.nexus_groups:
                g=app_commands.Group(name=group,description=f'NexusGuard · {group.capitalize()}')
                self.tree.add_command(g); self.nexus_groups[group]=g
            self.nexus_groups[group].add_command(app)
        else: super().add_command(command)
    def remove_command(self,name, /):
        cmd=self.get_command(name)
        if cmd and name==cmd.name and cmd.name in GROUPS:
            group=self.nexus_groups.get(GROUPS[cmd.name]); app=getattr(cmd,'app_command',None)
            if group and app: group.remove_command(app.name)
        return super().remove_command(name)
    async def load_brand_emojis(self):
        try:
            if hasattr(self,'fetch_application_emojis'):
                self.brand_emojis=await self.fetch_application_emojis()
        except discord.HTTPException:
            log.info('Emojis de aplicación no disponibles; usando emojis del servidor o Unicode.')

# Safe bounded calculator; no eval or exponentiation.
def safe_calc(expression):
    if len(expression)>120: raise ValueError('expresión extensa')
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.UAdd:operator.pos,ast.USub:operator.neg}
    def walk(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float): result=n.value
        elif isinstance(n,ast.BinOp) and type(n.op) in ops: result=ops[type(n.op)](walk(n.left),walk(n.right))
        elif isinstance(n,ast.UnaryOp) and type(n.op) in ops: result=ops[type(n.op)](walk(n.operand))
        else: raise ValueError('operación no admitida')
        if abs(result)>1e15: raise ValueError('resultado demasiado grande')
        return result
    return walk(ast.parse(expression,mode='eval').body)

class CatalogView(discord.ui.View):
    def __init__(self, bot, owner, *, staff=False):
        super().__init__(timeout=180); self.bot=bot; self.owner=owner; self.page=0; self.staff=staff; self.path="centro"
        self.commands=sorted(c.qualified_name for c in bot.tree.walk_commands() if isinstance(c,app_commands.Command) and (staff or public_command(c.qualified_name)))
    def make(self):
        chunk=self.commands[self.page*18:(self.page+1)*18]
        e=studio_embed('Centro de comandos',f'### Catálogo slash\n> Selecciona `/` para ver las opciones y permisos.\n\n'+'\n'.join(f'`/{n}`' for n in chunk))
        e.set_footer(text=f'NEXUSGUARD • Página {self.page+1}/{max(1,(len(self.commands)+17)//18)} • {len(self.commands)} comandos')
        return e
    async def interaction_check(self,i):
        if i.user.id==self.owner and (not self.staff or staff_allowed(i.user,i.guild)): return True
        await i.response.send_message('Abre tu propio centro con /centro.',ephemeral=True); return False
    async def render_page(self,i):
        e=self.make()
        set_command_style(self.bot,i.guild,self.path)
        command_style(e,i.guild)
        if i.message and i.message.embeds and i.message.embeds[0].image.url:
            # Existing uploaded attachment stays on the message; don't assume a specific banner.
            e.set_image(url=i.message.embeds[0].image.url)
        await i.response.edit_message(embed=e,view=self)
    @discord.ui.button(label='Anterior',style=discord.ButtonStyle.secondary,emoji='◀️')
    async def prev(self,i,b):
        self.page=max(0,self.page-1); await self.render_page(i)
    @discord.ui.button(label='Siguiente',style=discord.ButtonStyle.primary,emoji='▶️')
    async def next(self,i,b):
        self.page=max(0,min((len(self.commands)-1)//18,self.page+1)); await self.render_page(i)

class PublishView(discord.ui.View):
    def __init__(self,owner,channel,embed):
        super().__init__(timeout=180); self.owner=owner; self.channel=channel; self.embed=embed
    async def interaction_check(self,i):
        if i.user.id==self.owner and isinstance(i.user,discord.Member) and self.channel.permissions_for(i.user).manage_messages: return True
        await i.response.send_message('No tienes permiso para publicar.',ephemeral=True); return False
    @discord.ui.button(label='Publicar',style=discord.ButtonStyle.success,emoji='🚀')
    async def publish(self,i,b):
        await i.response.defer(ephemeral=True)
        try:
            await self.channel.send(embed=self.embed,allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            await i.followup.send('No puedo publicar en el canal. Revisa permisos y formato.',ephemeral=True); return
        self.stop(); await i.edit_original_response(content='✅ Embed publicado.',embed=None,view=None)
    @discord.ui.button(label='Cancelar',style=discord.ButtonStyle.danger)
    async def cancel(self,i,b):
        self.stop(); await i.response.edit_message(content='Cancelado.',embed=None,view=None)

class EmbedModal(discord.ui.Modal,title='Nexus Studio · Crear embed'):
    heading=discord.ui.TextInput(label='Título',max_length=256)
    body=discord.ui.TextInput(label='Descripción • Markdown',style=discord.TextStyle.paragraph,max_length=3500)
    tint=discord.ui.TextInput(label='Color hexadecimal',default='#7270F5',required=False,max_length=7)
    image_url=discord.ui.TextInput(label='Imagen o GIF (HTTPS)',required=False,max_length=1024)
    foot=discord.ui.TextInput(label='Pie de página',required=False,max_length=300)
    async def on_submit(self,i):
        if not isinstance(i.user,discord.Member) or not i.channel.permissions_for(i.user).manage_messages:
            return await i.response.send_message('No tienes permiso.',ephemeral=True)
        try: color=int((self.tint.value or '#7270F5').lstrip('#'),16); assert 0<=color<=0xFFFFFF
        except (ValueError,AssertionError): return await i.response.send_message('Color inválido.',ephemeral=True)
        e=NexusEmbed(title=self.heading.value,description=self.body.value,color=color,timestamp=datetime.now(timezone.utc)); e.set_footer(text='NEXUSGUARD • Studio')
        if self.image_url.value:
            if not self.image_url.value.startswith('https://'): return await i.response.send_message('La imagen necesita una URL HTTPS.',ephemeral=True)
            e.set_image(url=self.image_url.value)
        if self.foot.value: e.set_footer(text=self.foot.value)
        await i.response.send_message(content='**Vista previa privada** · confirma para publicar en este canal.',embed=e,view=PublishView(i.user.id,i.channel,e),ephemeral=True)

def install_extras(bot, maintenance_check, cfg, save_cfg):
    bot.maintenance_check=maintenance_check
    bot.embed_config=cfg
    @bot.before_invoke
    async def prepare(ctx):
        set_style_context(bot,ctx.guild)
        if ctx.interaction and not await acknowledge_hybrid(ctx.interaction,ctx.command.name):
            raise InteractionUnavailable('Interacción expirada')
    @bot.tree.command(name='centro',description='Explora todos los comandos slash de NexusGuard')
    async def center(i:discord.Interaction):
        view=CatalogView(bot,i.user.id,staff=staff_allowed(i.user,i.guild)); e=view.make(); await i.response.send_message(embed=e,view=view,ephemeral=True,**auto_banner(e,i.guild,kind='help',channel=i.channel))
    @bot.tree.command(name='embed',description='Diseña y publica un embed con vista previa privada')
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def builder(i:discord.Interaction):
        if not isinstance(i.user,discord.Member) or not i.channel.permissions_for(i.user).manage_messages:
            return await i.response.send_message('Necesitas gestionar mensajes.',ephemeral=True)
        await i.response.send_modal(EmbedModal())
    @bot.tree.command(name='diagnostico',description='Consulta el estado del bot y las dependencias de música')
    async def diagnostics(i:discord.Interaction):
        import shutil
        if i.user.id not in config.OWNER_IDS:
            e=studio_embed('Diagnóstico del servidor',f'**Gateway:** {round(bot.latency*1000)} ms\n**Servidor:** {discord.utils.escape_markdown(i.guild.name)}\n**Estado:** Conectado',kind='system',color=0xD4AF60)
            return await i.response.send_message(embed=e,ephemeral=True,**auto_banner(e,i.guild,kind='maintenance',channel=i.channel))
        e=studio_embed('Diagnóstico del sistema',f'**Gateway:** {round(bot.latency*1000)} ms\n**Servidores:** {len(bot.guilds)}\n**FFmpeg:** {"Disponible" if shutil.which("ffmpeg") else "No detectado"}\n**Deno:** {"Disponible" if shutil.which("deno") else "No detectado"}\n**Comandos raíz:** {len(bot.tree.get_commands())}')
        storage=getattr(bot,'storage',None)
        e.add_field(name='Persistencia',value=storage.status() if storage else 'Sin inicializar',inline=False)
        ai=getattr(bot,'nexus_ai',None)
        if ai:
            selected=ai.selected()
            e.add_field(name='Nexus AI',value=f'{selected} · '+('Configurada' if ai.enabled and ai.candidates(selected) else 'Desactivada o sin clave')+' · `/ia estado` · `/ia proveedor`',inline=False)
            e.add_field(name='Menciones',value='Intent activo en código' if bot.intents.message_content else 'Intent desactivado',inline=True)
        e.add_field(name='Última sincronización',value=getattr(bot,'nexus_sync_status','Sin comprobar')[:1000],inline=False)
        await i.response.send_message(embed=e,ephemeral=True,**auto_banner(e,i.guild,kind='maintenance',channel=i.channel))
    @bot.tree.command(name='staffpanel',description='Centro privado de operaciones de moderación')
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def staffpanel(i:discord.Interaction):
        if not isinstance(i.user,discord.Member) or not (i.user.guild_permissions.manage_guild or i.user.id in config.OWNER_IDS):
            return await i.response.send_message('Se requiere Gestionar servidor.',ephemeral=True)
        settings=cfg(i.guild.id)
        e=studio_embed('Centro de operaciones','### Panel privado de staff\n> Revisa las protecciones y accede a las herramientas de moderación.',kind='staff',color=0x6574F7)
        for name,key in [('Anti-Raid','raid_mode'),('Anti-Scam','anti_scam'),('Anti-Bots','anti_bots_externos'),('CAPTCHA','captcha'),('Anti-Invite','anti_invite'),('Lockdown','lockdown_mode')]:
            e.add_field(name=name,value='`ACTIVO`' if settings.get(key) else '`INACTIVO`',inline=True)
        e.add_field(name='Acciones rápidas',value='`/ban` · `/warn` · `/timeout`\n`/ajustes setlog` · `/centro` · `/diagnostico`',inline=False)
        await i.response.send_message(embed=e,ephemeral=True,**auto_banner(e,i.guild,kind='staff',channel=i.channel))
    @bot.tree.command(name='emojis',description='Vista previa de los emojis automáticos de NexusGuard')
    async def emojis(i:discord.Interaction):
        await i.response.send_message(embed=studio_embed('Identidad visual','\n'.join(f'{emoji(k)} `{k}`' for k in EMOJIS)+'\n\nLos emojis animados compatibles tienen prioridad.'),ephemeral=True)

    webs=app_commands.Group(name='webs',description='Portales oficiales y enlaces personalizados',guild_only=True)
    OFFICIAL_WEBS=[
        ('NexusForgex','https://www.nexusforgex.xyz/','https://nexusforgex.vercel.app/'),
        ('Nexus Forma','https://www.nexusforms.lat/','https://www.nexusforms.lat/'),
        ('NexusMusic','https://nexusmusicx.vercel.app/','https://nexusmusicx.vercel.app/'),
    ]
    @webs.command(name='ver',description='Muestra las webs oficiales y las agregadas en este servidor')
    async def webs_ver(i:discord.Interaction):
        data=cfg(i.guild.id)
        e=studio_embed('Webs oficiales','### Portales principales\n> Accesos rápidos del ecosistema NexusGuard.',kind='community',color=0xD4AF60)
        for name,url,fallback in OFFICIAL_WEBS:
            value=f'**Principal:** [Abrir]({url})'
            if fallback and fallback!=url:
                value+=f'\n**Respaldo:** [Abrir]({fallback})'
            e.add_field(name=name,value=value,inline=True)
        custom=data.get('custom_webs',[])
        if custom:
            joined='\n'.join(f'• **{discord.utils.escape_markdown(x.get("name","Web"))}** — {x.get("url")}' for x in custom[:15])
            e.add_field(name='Webs del servidor',value=joined,inline=False)
        else:
            e.add_field(name='Webs del servidor',value='Aún no se han agregado enlaces personalizados. Usa `/webs agregar`.',inline=False)
        e.set_footer(text='NexusGuard • Si una principal falla, usa su enlace de respaldo')
        await i.response.send_message(embed=e,**auto_banner(e,i.guild,kind='web',channel=i.channel))
    @webs.command(name='agregar',description='Permite al staff agregar una web del servidor')
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(nombre='Nombre visible del sitio',url='URL HTTPS del sitio')
    async def webs_add(i:discord.Interaction,nombre:app_commands.Range[str,1,50],url:app_commands.Range[str,8,300]):
        if not isinstance(i.user,discord.Member) or not i.user.guild_permissions.manage_guild:
            return await i.response.send_message('Necesitas Gestionar servidor.',ephemeral=True)
        if not url.startswith('https://'):
            return await i.response.send_message('La URL debe comenzar por https://',ephemeral=True)
        data=cfg(i.guild.id)
        custom=list(data.get('custom_webs',[]))
        custom=[x for x in custom if x.get('name','').casefold()!=str(nombre).casefold()]
        custom.append({'name':str(nombre).strip(),'url':url.strip()})
        data['custom_webs']=custom[:25]
        save_cfg()
        e=studio_embed('Web agregada',f'**{discord.utils.escape_markdown(str(nombre))}** ya aparece en `/webs ver`.\n{url}',kind='success',color=0x20C997)
        await i.response.send_message(embed=e,ephemeral=True,**auto_banner(e,i.guild,kind='web',channel=i.channel))
    @webs.command(name='eliminar',description='Quita una web personalizada por nombre')
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(nombre='Nombre de la web a quitar')
    async def webs_remove(i:discord.Interaction,nombre:app_commands.Range[str,1,50]):
        if not isinstance(i.user,discord.Member) or not i.user.guild_permissions.manage_guild:
            return await i.response.send_message('Necesitas Gestionar servidor.',ephemeral=True)
        data=cfg(i.guild.id)
        custom=list(data.get('custom_webs',[]))
        filtered=[x for x in custom if x.get('name','').casefold()!=str(nombre).casefold()]
        if len(filtered)==len(custom):
            return await i.response.send_message('No encontré una web con ese nombre.',ephemeral=True)
        data['custom_webs']=filtered
        save_cfg()
        e=studio_embed('Web eliminada',f'Se retiró **{discord.utils.escape_markdown(str(nombre))}** de la lista del servidor.',kind='success',color=0x20C997)
        await i.response.send_message(embed=e,ephemeral=True,**auto_banner(e,i.guild,kind='web',channel=i.channel))
    bot.tree.add_command(webs)
    @bot.listen('on_guild_join')
    async def welcome(guild):
        if os.getenv('NEXUS_OWNER_WELCOME','1')!='1': return
        set_style_context(bot,guild)
        try:
            owner=guild.owner or await bot.fetch_user(guild.owner_id)
            from nexus_trap import links, send_banner
            e=NexusEmbed(title='✦ Bienvenido al universo Nexus',description=f'Gracias por confiar en NexusGuard para proteger **{discord.utils.escape_markdown(guild.name)}**.\n\n> Tu comunidad. Tu identidad. Tu centro de control.\n\nConfigura la seguridad, automatizaciones y personalización desde un solo lugar.',color=0xD4AF37)
            e.set_author(name='NEXUSGUARD / WELCOME EXPERIENCE')
            if guild.icon: e.set_thumbnail(url=guild.icon.url)
            e.add_field(name='01 · Protege tu comunidad',value='`/estado` · Seguridad y protección\n`/bot canal-trampa` · Defensa contra spam',inline=False)
            e.add_field(name='02 · Personaliza tu experiencia',value='Dashboard · Embed Studio · Premium Studio',inline=False)
            e.add_field(name='03 · Explora NexusGuard',value='`/vercomandosusers` · Música, IA y comunidad\n`/dashboard` · Centro de control',inline=False)
            e.add_field(name='04 · Comunidades oficiales',value='[NexusGuard](https://discord.gg/PqTxgtysx6) · [NexusMusic](https://discord.gg/2TpNpXBvGS) · [NexusForge](https://discord.gg/SNdj93Mg5d)',inline=False)
            e.set_footer(text='Nexus Studios © · Seguridad con sello de distinción')
            await send_banner(owner,e,'onboarding',view=links(guild=guild,support=True))
        except (discord.Forbidden,discord.HTTPException): log.info('No se pudo enviar bienvenida privada a guild %s',guild.id)
