"""Read-only, audience-safe context from the current Discord guild cache."""
import json
from nexus_ai import SECRET

def safe(value):return SECRET.sub('[omitido]',str(value))[:100]

def guild_context(guild,channel,actor):
    public=[]
    for c in getattr(guild,'text_channels',()):
        try:
            if all(c.permissions_for(w).view_channel for w in (guild.default_role,actor,guild.me)):
                public.append(safe(c.name))
        except (AttributeError,TypeError):continue
        if len(public)>=30:break
    data={'servidor':safe(guild.name),'miembros':getattr(guild,'member_count',None),'canal_actual':safe(getattr(channel,'name','')),'canales_publicos_muestra':public,'cantidad_canales':len(getattr(guild,'channels',())), 'cantidad_roles':len(getattr(guild,'roles',())), 'nivel_boost':getattr(guild,'premium_tier',None)}
    return json.dumps(data,ensure_ascii=False)[:4000]
