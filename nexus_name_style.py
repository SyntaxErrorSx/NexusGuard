"""Experimental, guild-scoped Discord bot name styles. No user tokens."""
import re

def payload(p):
    if p.get('reset') is True:
        return dict(display_name_font_id=None,display_name_effect_id=None,display_name_colors=None)
    f,e=p.get('font'),p.get('effect'); colors=p.get('colors')
    if type(f) is not int or not 1<=f<=12 or type(e) is not int or not 1<=e<=6:raise ValueError('Fuente o efecto inválido.')
    if not isinstance(colors,list) or not 1<=len(colors)<=2 or any(not isinstance(c,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',c) for c in colors):raise ValueError('Colores inválidos.')
    if e==2 and len(colors)!=2:raise ValueError('El degradado requiere dos colores.')
    return dict(display_name_font_id=f,display_name_effect_id=e,display_name_colors=[int(c[1:],16) for c in colors])

def matches(data,expected):
    if not isinstance(data,dict):return False
    if 'display_name_styles' in data or 'display_name_style' in data:
        style=data.get('display_name_styles',data.get('display_name_style'))
        if style is None:return all(x is None for x in expected.values())
        if isinstance(style,dict):
            if not all(k in style or short in style for k,short in zip(expected,('font_id','effect_id','colors'))):return False
            data={k:style.get(k,style.get(short)) for k,short in zip(expected,('font_id','effect_id','colors'))}
    elif not all(k in data for k in expected):return False
    return all(data.get(k)==v for k,v in expected.items())

async def apply_style(bot,guild,p):
    import discord
    from discord.http import Route
    body=payload(p)
    if not guild.me or not guild.me.guild_permissions.change_nickname:raise PermissionError('El bot necesita Cambiar apodo en este servidor.')
    try:
        data=await bot.http.request(Route('PATCH','/guilds/{guild_id}/members/@me',guild_id=guild.id),json=body,reason='NexusGuard guild name style')
    except discord.Forbidden:raise PermissionError('Discord rechazó el estilo (403). Comprueba permisos y disponibilidad.') from None
    except discord.HTTPException as ex:raise ValueError(f'Discord rechazó el estilo (HTTP {ex.status}). Función experimental.') from None
    if not matches(data,body):
        try:data=await bot.http.request(Route('GET','/guilds/{guild_id}/members/{user_id}',guild_id=guild.id,user_id=bot.user.id))
        except discord.HTTPException:pass
    if not matches(data,body):raise ValueError('Discord no confirmó el estilo. Puede no estar habilitado para este bot o servidor.')
    return body
