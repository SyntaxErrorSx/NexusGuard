"""Opt-in real Discord AutoMod rules. Never overwrite another application's rules."""
import discord
from nexus_storage import read_json, atomic_json
FILE='ng_native_automod.json'
PRESETS={'mentions':'Menciones masivas (8)','spam':'Spam de Discord','keywords':'Palabras prohibidas personalizadas'}

def own(rule,bot):return getattr(rule,'creator_id',None)==bot.user.id

def rows(rules,bot):
    return [{'id':str(r.id),'name':r.name,'enabled':r.enabled,'type':r.trigger.type.name} for r in rules if own(r,bot)]

async def manage(bot,guild,actor,payload):
    from nexus_privacy import staff_allowed
    if not staff_allowed(actor,guild) or (payload is not None and actor.id!=guild.owner_id):raise PermissionError('Solo el propietario del servidor puede modificar AutoMod nativo.')
    if not guild.me.guild_permissions.manage_guild:raise ValueError('NexusGuard necesita Gestionar servidor.')
    try:rules=await guild.fetch_automod_rules()
    except discord.HTTPException as exc:raise ValueError(f'Discord rechazó la consulta AutoMod (HTTP {exc.status}).') from None
    if payload:
        op=payload.get('action')
        if op=='create' and set(payload)=={'action','preset','words'}:
            preset=payload['preset'];words=payload['words']
            if preset not in PRESETS:raise ValueError('Regla inválida.')
            if preset=='keywords':
                if not isinstance(words,list) or not 1<=len(words)<=100 or any(not isinstance(w,str) or not 1<=len(w.strip())<=60 for w in words):raise ValueError('Añade entre 1 y 100 palabras, máximo 60 caracteres por palabra.')
                trigger=discord.AutoModTrigger(keyword_filter=list(dict.fromkeys(w.strip() for w in words)))
            elif preset=='mentions':trigger=discord.AutoModTrigger(type=discord.AutoModRuleTriggerType.mention_spam,mention_limit=8)
            else:trigger=discord.AutoModTrigger(type=discord.AutoModRuleTriggerType.spam)
            name='NexusGuard · '+PRESETS[preset]
            if any(r.name==name or (preset!='keywords' and r.trigger.type==trigger.type) for r in rules):raise ValueError('Ya existe una regla equivalente. No se duplicará.')
            try:await guild.create_automod_rule(name=name,event_type=discord.AutoModRuleEventType.message_send,trigger=trigger,actions=[discord.AutoModRuleAction(custom_message='NexusGuard · Mensaje bloqueado por la política de la comunidad.')],enabled=True,reason='AutoMod nativo autorizado por el propietario')
            except discord.HTTPException as exc:raise ValueError(f'Discord rechazó la regla (HTTP {exc.status}, código {exc.code}). Revisa los límites del servidor.') from None
        elif op in ('toggle','delete'):
            rule=next((r for r in rules if str(r.id)==str(payload.get('id')) and own(r,bot)),None)
            if not rule:raise ValueError('Regla no gestionada por NexusGuard.')
            try:
                if op=='delete':await rule.delete(reason='Propietario del servidor')
                elif type(payload.get('enabled')) is bool:await rule.edit(enabled=payload['enabled'],reason='Propietario del servidor')
                else:raise ValueError('Estado inválido.')
            except discord.HTTPException as exc:raise ValueError(f'Discord rechazó el cambio (HTTP {exc.status}).') from None
        else:raise ValueError('Acción no válida.')
        try:rules=await guild.fetch_automod_rules()
        except discord.HTTPException as exc:raise ValueError(f'Cambio solicitado; no se pudo refrescar el estado (HTTP {exc.status}). Recarga antes de repetir.') from None
    result=rows(rules,bot);data=read_json(FILE,{});data[str(guild.id)]=sum(r['enabled'] for r in result);atomic_json(FILE,data)
    return {'rules':result,'active':data[str(guild.id)],'observed_total':sum(v for k,v in data.items() if str(k) in {str(g.id) for g in bot.guilds} and type(v) is int)}
