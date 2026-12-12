"""Adaptive join policy: signals are not proof of identity or evasion."""
from datetime import datetime, timezone


def risk_tier(age_seconds, avatar, reviewed=False, confirmed=False):
    if confirmed: return 'critical'
    if age_seconds < 3600 and reviewed: return 'high'
    if age_seconds < 7*86400 and not avatar: return 'medium'
    if age_seconds < 30*86400: return 'low'
    return 'normal'


def assess(member, cfg, warnings):
    age=max(0,(datetime.now(timezone.utc)-member.created_at).total_seconds())
    # Staff explicitly confirms specific account IDs; never infer a shared identity.
    confirmed=str(member.id) in cfg.get('anti_alts_confirmed_ids',[])
    reviewed=str(member.id) in cfg.get('anti_alts_review_ids',[])
    tier=risk_tier(age,member.avatar is not None,reviewed,confirmed)
    return tier,age


async def quarantine(member,cfg):
    """Use an already restricted role. Never modify unrelated channel overwrites."""
    from nexus_v142_security import verification_role
    g=member.guild; role=g.get_role(int(cfg.get('captcha_pending_role') or 0)); dest=g.get_channel(int(cfg.get('captcha_channel') or 0))
    if not verification_role(g,role) or dest not in g.text_channels: return False
    had=role in member.roles
    if not had: await member.add_roles(role,reason='NexusGuard AntiAlts · cuarentena')
    # Compute effective permissions with the pending role using a fresh member, not the old cache.
    try:
        current=await g.fetch_member(member.id)
        if role not in current.roles: raise ValueError('Rol no confirmado')
        if not dest.permissions_for(current).view_channel or any(c.id!=dest.id and c.permissions_for(current).view_channel for c in g.channels if str(c.type)!='category'):
            raise ValueError('El rol pendiente no aísla al usuario')
        return True
    except Exception:
        if not had: await member.remove_roles(role,reason='Cuarentena sin aislamiento; revertir')
        raise
