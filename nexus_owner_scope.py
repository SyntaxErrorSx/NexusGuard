"""Keep global-owner commands out of the public Discord command schema."""
import os
from copy import copy
from nexus_routes import GLOBAL_ONLY
from nexus_privacy import global_data

GLOBAL_PATHS = frozenset({'ia proveedor','antinukelogs','diagnostico','bot nexus-unido-en','ajustes premium darbits','ajustes premium darpack','ajustes premium revocarproducto','ajustes premium activar','ajustes premium revocar','ajustes premium anual','ajustes premium anual-revocar'})

def owner_only(path):
    return path.rsplit(' ',1)[-1] in GLOBAL_ONLY or global_data(path) or path in GLOBAL_PATHS

def owner_guild_id():
    raw=os.getenv('NEXUS_OWNER_GUILD_ID','').strip()
    import config
    if not raw.isdigit() or int(raw)<=0 or int(raw) in config.OWNER_IDS:return None
    return int(raw)

def resolve_owner_guild(bot):
    """An explicit guild wins; otherwise choose an owned guild, never a stranger's."""
    import config
    explicit=os.getenv('NEXUS_OWNER_GUILD_ID','').strip()
    if explicit:
        gid=owner_guild_id()
        target=bot.get_guild(gid) if gid else None
        if target is not None:return target
    candidates=[g for g in bot.guilds if getattr(g,'owner_id',None) in config.OWNER_IDS]
    return min(candidates,key=lambda g:g.id,default=None)

def private_guilds(bot):
    import config
    chosen = resolve_owner_guild(bot)
    targets = {g.id:g for g in bot.guilds if getattr(g,'owner_id',None) in config.OWNER_IDS}
    if chosen is not None:targets[chosen.id]=chosen
    return list(targets.values())


def legacy_owner_command(bot,data):
    """Resolve a stale Discord registration only for a known owner-only leaf.
    The tree must still enforce the authenticated user's ID before invocation.
    Never publish these commands in the public schema.
    """
    from discord import app_commands
    if data.get('type',1)!=1:return None
    roots=getattr(bot,'nexus_owner_schema',None) or ()
    node=next((x for x in roots if x.name==data.get('name')),None)
    options=data.get('options',[])
    while isinstance(node,app_commands.Group):
        sub=next((o for o in options if o.get('type') in (1,2)),None)
        if not sub:return None
        node=node.get_command(sub.get('name'))
        options=sub.get('options',[])
    if isinstance(node,app_commands.Command) and owner_only(node.qualified_name):return node,options
    return None


def filtered(command, parent=None):
    """Copy only public branches, preserving callbacks and original qualified names."""
    from discord import app_commands
    if not isinstance(command,app_commands.Group):
        if owner_only(command.qualified_name) or command.name=='nivelset':return None
        obj=copy(command);obj.parent=parent;return obj
    obj=copy(command);obj.parent=parent;obj._children={}
    for child in command.commands:
        item=filtered(child,obj)
        if item is not None:obj.add_command(item)
    return obj if obj.commands else None

def prepare(bot):
    """Run after all cogs are installed; never publish owner commands globally."""
    import discord
    from discord import app_commands
    if getattr(bot,'nexus_owner_schema',None) is not None:return
    tree=bot.tree
    originals=list(tree.get_commands());bot.nexus_owner_schema=originals
    for root in originals:
        if isinstance(root,app_commands.Group):
            tree.remove_command(root.name)
            public=filtered(root)
            if public:tree.add_command(public)
        elif isinstance(root,app_commands.Command) and owner_only(root.qualified_name):tree.remove_command(root.name)
    # Discord has no per-subcommand default permissions. Register nivelset as a root,
    # so regular members no longer see it; the runtime still checks guild.owner_id.
    for root in originals:
        if isinstance(root,app_commands.Group):
            cmd=next((c for c in root.walk_commands() if c.name=='nivelset'),None)
            if cmd:
                item=copy(cmd);item.parent=None;item.default_permissions=discord.Permissions.none();tree.add_command(item);break

def prepare_guild(bot,guild):
    """Keep full original paths in the private owner guild, public schema elsewhere."""
    from discord import app_commands
    tree=bot.tree
    # Remove legacy copies before copying the current public commands.
    for root in list(tree.get_commands(guild=guild)):
        if isinstance(root,(app_commands.Group,app_commands.Command)):tree.remove_command(root.name,guild=guild)
    if guild.id==owner_guild_id() or guild.id in {g.id for g in private_guilds(bot)}:
        # Original schema is already below Discord's 100-root limit.
        # Do not add the standalone nivelset as an extra root here.
        import discord
        for root in bot.nexus_owner_schema:
            if not isinstance(root,(app_commands.Group,app_commands.Command)):continue
            leaves=[c for c in root.walk_commands() if isinstance(c,app_commands.Command)] if isinstance(root,app_commands.Group) else [root]
            if leaves and all(owner_only(c.qualified_name) for c in leaves):
                root=copy(root);root.default_permissions=discord.Permissions.none()
            tree.add_command(root,guild=guild,override=True)
    else:tree.copy_global_to(guild=guild)
