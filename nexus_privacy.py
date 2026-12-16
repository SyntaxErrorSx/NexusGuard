"""Access policy for read-only administrative information. Existing action checks stay intact."""
import config
from nexus_routes import GLOBAL_ONLY

# Read-only guild information; do not grant permissions to mutating commands.
GUILD_INFO = frozenset('estado diagnostico staffpanel comandos_menu comandos_embed list listban bans serverinfo channelinfo rolinfo roles logstatus check_logs antipalabras_list antilinks_list antibots_list antialts_historial listbots snapshots scanalt warns warn unwarn clearwarns exportarsanciones reportes resolver sugerencias aprobar_sug denegar_sug faq_add faq_remove'.split())
# These legacy commands may expose records indexed globally, not by guild.
SENSITIVE = frozenset('userinfo scan apelaciones verapelacion trust'.split())
PRIVATE_INFO = GUILD_INFO | SENSITIVE
PUBLIC_ROOTS = frozenset('dashboard vercomandosusers vercomandospremium ayuda centro nivel top afk votesemanal coins daily work rob 8ball memes freegames_now upvote downvote faq profile setdesc avatar servericon membercount time ticket report apelar sugerir invite alianzas ping calc weather remindme idioma join leave play skip stop pause resume queue volume loop loopqueue nowplaying shuffle remove clearqueue'.split())
PUBLIC_PATHS = frozenset({'comunidad jugar','comunidad duelo','comunidad personalizado','comunidad formulario','comunidad cumpleanos','comunidad afk','informacion membercount','ajustes premium beneficios','ajustes premium estado','premium estado','ajustes premium rol','ajustes premium perfil','ajustes premium titulo','ajustes premium comunidad','informacion votostatus','informacion banner','informacion serverbanner','ajustes premium saldo','ajustes premium cashshop','ajustes premium canjear','ajustes premium tienda','ajustes premium asignar','ia preguntar','ia limpiar','webs ver','informacion integraciones buscar'})

def staff_allowed(user,guild):
    return bool(guild and user and (user.id in config.OWNER_IDS or user.id==guild.owner_id or getattr(getattr(user,'guild_permissions',None),'administrator',False)))

def private_info(name):
    if name in {'ajustes premium estado','premium estado'}:return False
    return name.rsplit(' ',1)[-1] in PRIVATE_INFO or name=='ia estado' or name.rsplit(' ',1)[-1] in {'admins','listvip','pid','unido-en','nexus-unido-en','canal-trampa','antiraid','antinuke','antiraid-premium','antinuke-premium','antiraid-auto'}

def global_data(name):
    return name.rsplit(' ',1)[-1] in SENSITIVE

def guild_info(name):
    return name.rsplit(' ',1)[-1] in GUILD_INFO or name=='ia estado'

def public_command(path):
    return path in PUBLIC_ROOTS or path in PUBLIC_PATHS or path.startswith('integraciones ')
