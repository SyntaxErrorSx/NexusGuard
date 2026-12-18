
from functools import lru_cache
from enum import member
from supabase_client import init_supabase, get_supabase
from nexus_storage import Store, atomic_json, read_json
from nexus_ui import studio_embed, auto_banner, stale_interaction
from functools import lru_cache
from datetime import datetime, timedelta
import io
import discord
from discord import app_commands
from discord import guild
from discord.ext import commands, tasks
import asyncio
import logging
import re
import json
import os
import random
import string
import math
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from typing import Optional
from datetime import datetime, timezone, timedelta

import config
from utils import (
    es_owner, solo_owners, embed_ok, embed_err, embed_info, embed_warn,
    embed_log, obtener_o_crear_muted_role, log_event, format_tiempo, edad_cuenta
)

# ============================================================
#                        SETUP BOT
# ============================================================

intents = discord.Intents.all()
from nexus_moderation import perform, sanction_embed, dashboard_card, bot_blocked, allowed_bot, KINDS
from nexus_ui import NexusBot, NexusEmbed, SnowflakeID, install_extras, set_style_context, CatalogView, banner as nexus_banner
from nexus_music import Music
from nexus_routes import GLOBAL_ONLY
from nexus_presence import ROTATION_MINUTES, rotate_presence
from nexus_privacy import staff_allowed, private_info, guild_info, public_command, GUILD_INFO, SENSITIVE, global_data
from nexus_ui import emoji, set_command_style, themed_interaction_send, access_denied, send_access_denied
bot = NexusBot(command_prefix=config.PREFIX, intents=intents, help_command=None, allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False))

# ── Trackers en memoria ───────────────────────────────────
spam_tracker    = defaultdict(list)
spam_content    = defaultdict(list)
join_tracker    = defaultdict(list)   # {guild_id: [timestamps]}
nuke_tracker    = defaultdict(list)
mention_tracker = defaultdict(list)
warn_db         = defaultdict(list)
mute_db         = {}
whitelist_db    = set()
use_supabase = False  # Legacy relational path retired; cloud persistence is managed by Store.

# ── Nuevos trackers ───────────────────────────────────────
nick_tracker      = {}   # {uid: [timestamps]}
captcha_pendiente = {}   # {uid: {"codigo": str, "intentos": int}}
backup_data       = {}   # {guild_id: {"canales": [...], "roles": [...], "timestamp": str}}
_config_cache = {}
_config_cache_time = {}
def get_cached_guild_cfg(guild_id: int) -> dict:
    """Obtiene configuración con cache de 5 minutos"""
    now = datetime.now()
    if guild_id in _config_cache:
        if now - _config_cache_time.get(guild_id, now - timedelta(minutes=10)) < timedelta(minutes=5):
            return _config_cache[guild_id]
    
    cfg = get_guild_cfg(guild_id)
    _config_cache[guild_id] = cfg
    _config_cache_time[guild_id] = now
    return cfg

# ── Canal de logs por servidor ────────────────────────────
log_channel_by_guild = {}  # {guild_id: channel_id}

def es_exento(uid: int, member=None) -> bool:
    from nexus_control_center import exempt
    return es_owner(uid) or uid in whitelist_db or bool(member and exempt(member,get_guild_cfg(member.guild.id)))

# ============================================================
#  ══════════════ NUEVAS BASES DE DATOS ══════════════════════
# ============================================================

# ── Blacklist Global ─────────────────────────────────────
global_blacklist = set()          # {user_id}
GLOBAL_BLACKLIST_FILE = "global_blacklist.json"
MANTENIMIENTO_FILE = "mantenimiento_state.json"
GLOBAL_BLACKLIST_ACCION = "ban"   # "ban" | "kick" | "warn"

# ── Bots externos permitidos (whitelist de bots) ──────────
bots_permitidos = {}           # {bot_id}  — bots que SÍ pueden tocar roles
BOTS_PERMITIDOS_FILE = "bots_permitidos.json"

# ── Historial de alts detectados ─────────────────────────
alts_detectados = {}              # {guild_id: [{member_id, puntos, razones, ts}]}

# ── Patrones de scam ─────────────────────────────────────
SCAM_PATRONES = [
    # Links de phishing/steam/nitro falso
    r"(steam|stearm|steamcommunity|steem)[^\s]*\.(ru|xyz|pw|tk|ml|ga|cf|gq|top|click|link|cc|icu|online|site|monster)",
    r"discord[^\s]*nitro[^\s]*free",
    r"free[^\s]*nitro[^\s]*discord",
    r"(airdrop|giveaway).{0,20}(crypto|btc|eth|nft|token)",
    r"(click|visit|go to|check|join).{0,30}(free|win|gift|reward|prize)",
    r"https?://[^\s]*\.(ru|xyz|pw|tk|ml|ga|cf|gq|top|icu|site|monster)/",
    r"(nitro|gift).{0,10}discord\.gift",       # falsos discord.gift
    r"@everyone.{0,50}(free|win|prize|gift)",
    r"(earn|make).{0,15}(\$|usd|€|bitcoin).{0,15}(day|week|hour)",
    r"invest.{0,20}(profit|return|guaranteed)",
    r"(dm|message).{0,10}(me|us).{0,10}(profit|earn|crypto)",
    r"bit\.ly|tinyurl\.com|is\.gd|t\.co/[^\s]{1,5}$",  # acortadores sospechosos
    r"(hack|cheats?|exploit).{0,20}(free|download|get)",
    r"(robux|vbucks|gems).{0,20}free",
    r"(paypal|cashapp|venmo).{0,20}(flip|money)",
    r"(onlyfans|nude|18\+).{0,30}(free|link|click)",
]
SCAM_REGEX = re.compile("|".join(SCAM_PATRONES), re.IGNORECASE)

# Umbral de confianza: >= este puntaje → acción
SCAM_UMBRAL = 2

# ── Acciones de bots externos ────────────────────────────
BOT_ROL_ACCIONES_PELIGROSAS = {
    discord.AuditLogAction.member_role_update,
    discord.AuditLogAction.role_create,
    discord.AuditLogAction.role_delete,
    discord.AuditLogAction.role_update,
    discord.AuditLogAction.channel_delete,
    discord.AuditLogAction.channel_create,
    discord.AuditLogAction.webhook_create,
}

# ============================================================
#   CONFIG POR SERVIDOR — todas las flags son por guild_id
# ============================================================
# Lista por defecto (se copia a cada servidor)
PALABRAS_PROHIBIDAS_DEFAULT = [
    # Insultos base
    "puto", "puta", "mierda", "coño", "carajo", "verga", "pendejo",
    "imbecil", "estupido", "idiota", "cabron", "culero", "culo",
    "porno", "gilipollas", "subnormal", "bastardo", "zorra",

    # Colombia
    "hijueputa", "jueputa", "gonorrea", "malparido", "carechimba",
    "pirobo", "marica", "careverga", "caremonda", "hp", "mlp",

    # Venezuela / Caribe
    "mamahuevo", "mamaguevo", "come mierda", "singao", "coñazo",

    # Chile
    "culiao", "conchetumare", "weon", "huevon", "ctm", "weona",

    # Argentina / Uruguay
    "boludo", "pelotudo", "forro", "concha", "la concha",
    "la concha de tu madre",

    # México
    "chingada", "chingao", "chingar", "chingas", "pinche",
    "no mames", "wey", "culero", "ojete",

    # Perú / Bolivia / General
    "cojudo", "baboso", "tarado", "gil", "mierdoso",
    "cagon", "payaso", "inutil",

    # Sexual / vulgar
    "mamada", "chuparla", "chupamela", "pajero",
    "masturbar", "porno", "xxx",

    # Insultos comunes
    "hijo de puta", "hija de puta", "perra",
    "maldito", "desgraciado", "basura", "escoria",
    "perro hp", "zunga", "malditasea"

    # Variantes para evadir filtros
    "put4", "pvt0", "m13rda", "c4bron", "vrga",
    "hdp", "ptm", "g0n0rrea", "m4rica", "h1jueputa", "p0rn0",
    "sex", "sex0"
]

def _guild_cfg_default():
    return {
        # Modos globales
        "raid_mode":       False,
        "nuke_enabled": True,
        "lockdown_mode":   False,
        "emergency_mode":  False,
        # Anti-features
        "anti_everyone":   True,
        "anti_massdm":     True,
        "anti_nick_spam":  True,
        "captcha":         False,
        "captcha_method": "code",
        "games_count":False,"games_count_channel":None,"games_competitive":False,"games_poker":False,"votes_mode":"embed","games_akinator_engine":"online",
        # Anti-spam avanzado
        "anti_zalgo":      True,
        "anti_repeticion": True,
        "anti_mayusculas": True,
        # Filtro palabras
        "filtrar_palabras": True,
        "accion_palabra":  "delete",
        # Anti-invite / link
        "anti_invite":     True,
        "anti_links": False,
        "link_mode": "all", "invite_mode": "all",
        "link_domains": [], "invite_codes": [],
        # ── NUEVOS ────────────────────────────────────────
        "anti_bots_externos":  True,
        "anti_bots_verified": True,
        "anti_bots_unverified": True,
        "anti_bots_action": "kick",
        "anti_bots_allowlist": None,
        "anti_vpn_proxy":    False,   # impide que bots externos modifiquen roles
        "blacklist_global":    True,   # aplica blacklist global al unirse
        "anti_alts":           True,   # expulsa alts sospechosos automáticamente
        "anti_alts_umbral":    60,     # puntaje mínimo para expulsar (0-100)
        "anti_alts_confirmed_ids": [],
        "anti_alts_review_ids": [],
        "anti_alts_accion":    "kick", # "kick" | "ban" | "warn"
        "anti_scam":           True,   # elimina mensajes con patrones de estafa
        "anti_scam_accion":    "mute", # "delete" | "warn" | "mute" | "kick" | "ban"
        # Palabras prohibidas por servidor (lista independiente)
        "palabras_prohibidas": list(PALABRAS_PROHIBIDAS_DEFAULT),
        "welcome_channel":     None,
        "bot_join_channel": None,
        "welcome_message": "🎉 ¡Bienvenido(a) {mencion} a **{server}**!\nRespeta las reglas de la comunidad, trata bien a los demás y disfruta tu estancia.",
        "welcome_title": "✦ ¡Bienvenido a la comunidad!",
        "welcome_button_emoji": "",
        "welcome_auto": True,
        "welcome_image_url":   None,
        "welcome_button_channel": None,
        "welcome_button_label": "",
        "goodbye_button_channel": None,
        "goodbye_button_label": "",
        "goodbye_channel":     None,
        "goodbye_message":     "👋 {user} salió del servidor. ¡Te extrañaremos!",
        "rol_verificacion": "👤 Miembro",
        "ai_response_mode":  "embed",
        "ai_enabled": True, "ai_provider": "default",
        "ai_shared_enabled": False, "ai_shared_scope": "all", "ai_shared_roles": [], "ai_shared_daily": "10",
        "custom_webs":       [],
        "embed_styles": {},
        "invite_command_mode": "embed",
        "invite_command_media": "default",
        "invite_command_custom_url": "",
    }

# Almacén de configs por servidor
guild_configs = {}  # {guild_id: dict}
GUILD_CONFIGS_FILE = "guild_configs.json"

def get_guild_cfg(guild_id: int) -> dict:
    """Obtiene (o crea) la config de un servidor."""
    if guild_id not in guild_configs:
        guild_configs[guild_id] = _guild_cfg_default()
    # Asegurar que claves nuevas existan en configs antiguas
    defaults = _guild_cfg_default()
    for k, v in defaults.items():
        if k not in guild_configs[guild_id]:
            guild_configs[guild_id][k] = v
    return guild_configs[guild_id]

def guardar_guild_configs():
    """One canonical local configuration; existing cloud sync mirrors it."""
    atomic_json(GUILD_CONFIGS_FILE,{str(k):v for k,v in guild_configs.items()})
    _config_cache.clear(); _config_cache_time.clear()

def guild_warns(guild,uid):
    return get_guild_cfg(guild.id).setdefault('v121_warns',{}).setdefault(str(uid),[])

def record_guild_warn(guild,uid,record):
    records=guild_warns(guild,uid);records.append(record);guardar_guild_configs()
    _riesgo_cache.pop((guild.id,uid),None)
    return len(records)

def clear_guild_warns(guild,uid):
    guild_warns(guild,uid).clear();guardar_guild_configs();_riesgo_cache.pop((guild.id,uid),None)


def cargar_guild_configs():
    global guild_configs
    if os.path.exists(GUILD_CONFIGS_FILE):
        try:
            with open(GUILD_CONFIGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                guild_configs = {int(k): v for k, v in data.items()}
                print(f"  ✅ Cargadas configs de {len(guild_configs)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando guild_configs: {e}")
    else:
        print("  📝 Sin guild_configs.json — se creará al guardar")

# ── Constantes que NO dependen del servidor ───────────────
MAX_MAYUSCULAS_PORCENTAJE = 70
MAX_REPETICION_CARACTER   = 5
ZALGO_REGEX = re.compile(
    r'[\u0300-\u036f\u0489\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u08d4-\u08e2]{3,}',
    re.UNICODE
)
CAPTCHA_ROL_NOMBRE    = "👤 Miembro"
NICK_CAMBIOS_MAX      = 3
NICK_SEGUNDOS         = 60
AUTO_MUTE_PALABRAS_MIN = 10

# Sistema de Niveles (XP)
xp_db = {}
CHANCE_XP        = 50 
XP_BASE          = 15
XP_MULTIPLICADOR = 1
XP_COOLDOWN      = 60

XP_TABLA_NIVELES = [
    0,      # nivel 0 (inicio)
    100,    # nivel 1
    250,    # nivel 2
    500,    # nivel 3
    850,    # nivel 4
    1300,   # nivel 5
    1900,   # nivel 6
    2650,   # nivel 7
    3550,   # nivel 8
    4600,   # nivel 9
    6000,   # nivel 10
    7500,   # nivel 11
    9500,   # nivel 12
    11500,  # nivel 13
    14000,  # nivel 14
    17000,  # nivel 15
    20500,  # nivel 16
    24500,  # nivel 17
    29000,  # nivel 18
    34000,  # nivel 19
    40000,  # nivel 20
]
def xp_para_nivel(nivel: int) -> int:
    """Retorna el XP total necesario para alcanzar 'nivel'."""
    if nivel <= 0:
        return 0
    if nivel < len(XP_TABLA_NIVELES):
        return XP_TABLA_NIVELES[nivel]
    # Para niveles >20: fórmula cuadrática
    return 40000 + (nivel - 20) * 5000
 
def nivel_desde_xp(xp_total: int) -> int:
    """Calcula el nivel dado un total de XP."""
    nivel = 0
    for n in range(1, len(XP_TABLA_NIVELES)):
        if xp_total >= XP_TABLA_NIVELES[n]:
            nivel = n
        else:
            break
    if xp_total >= XP_TABLA_NIVELES[-1]:
        # Niveles por encima de la tabla
        extra = xp_total - XP_TABLA_NIVELES[-1]
        nivel = len(XP_TABLA_NIVELES) - 1 + (extra // 5000)
    return nivel

# Economía Virtual
economy_db   = {}
DAILY_COINS  = 100
WORK_MIN     = 50
WORK_MAX     = 150
ROB_COOLDOWN = 3600

# Giveaways
active_giveaways = {}

# Polls/Votaciones
active_polls = {}

# Auto-Mensajes
auto_messages = {}

# FAQs
faq_entries = []

# Tickets
active_tickets = {}
TICKET_CATEGORY = None

# Reportes
reports_db     = []
report_counter = 0

# Apelaciones (Appeals)
appeals_db     = []
appeal_counter = 0

# Regex
INVITE_REGEX = re.compile(
    r"(discord\.gg|discord\.com\/invite|discordapp\.com\/invite)\/[a-zA-Z0-9\-]+",
    re.IGNORECASE
)
URL_REGEX = re.compile(r"https?://[^\s]+", re.IGNORECASE)

# ──────────────────────────────────────────────────────────
#  NUEVAS FUNCIONES CON SUPABASE
# ──────────────────────────────────────────────────────────

async def guardar_guild_configs_supabase():
    """Guarda configs en Supabase"""
    if not use_supabase:
        return guardar_guild_configs()  # fallback a archivo
    
    supabase = get_supabase()
    if not supabase:
        return
    
    for guild_id, config in guild_configs.items():
        try:
            supabase.table('guild_configs').upsert({
                'guild_id': guild_id,
                'config': config,
                'updated_at': datetime.now(timezone.utc).isoformat()
            }).execute()
        except Exception as e:
            print(f"Error guardando config de {guild_id}: {e}")

async def cargar_guild_configs_supabase():
    """Carga configs desde Supabase"""
    global guild_configs, use_supabase
    
    if not use_supabase:
        return cargar_guild_configs()
    
    supabase = get_supabase()
    if not supabase:
        use_supabase = False
        return cargar_guild_configs()
    
    try:
        response = supabase.table('guild_configs').select('*').execute()
        for row in response.data:
            guild_configs[int(row['guild_id'])] = row['config']
        print(f"  ✅ Cargadas configs de {len(guild_configs)} servidor(es) desde Supabase")
        return True
    except Exception as e:
        print(f"  ⚠️ Error cargando configs desde Supabase: {e}")
        use_supabase = False
        cargar_guild_configs()
        return False

# ============================================================
#  FUNCIÓN DE MIGRACIÓN DE ARCHIVOS A SUPABASE
# ============================================================

async def migrar_a_supabase():
    """Migra TODOS los datos de archivos JSON a Supabase (COMPLETO)"""
    if not use_supabase:
        print("  ⚠️ Supabase no disponible - no se puede migrar")
        return
    
    supabase = get_supabase()
    print("\n🔄 Migrando datos a Supabase...")
    
    # 1. Guild Configs
    if os.path.exists(GUILD_CONFIGS_FILE):
        with open(GUILD_CONFIGS_FILE, 'r') as f:
            data = json.load(f)
            for guild_id, config in data.items():
                supabase.table('guild_configs').upsert({
                    'guild_id': int(guild_id),
                    'config': config
                }).execute()
        print("  ✅ Guild Configs migradas")
    
    # 2. Log Channels
    if os.path.exists(LOG_CHANNELS_FILE):
        with open(LOG_CHANNELS_FILE, 'r') as f:
            data = json.load(f)
            for guild_id, channel_id in data.items():
                supabase.table('log_channels').upsert({
                    'guild_id': int(guild_id),
                    'channel_id': int(channel_id)
                }).execute()
        print("  ✅ Log Channels migrados")
    
    # 3. XP Data
    if os.path.exists("xp_data.json"):
        with open("xp_data.json", 'r') as f:
            data = json.load(f)
            for user_id, info in data.items():
                supabase.table('xp_data').upsert({
                    'user_id': int(user_id),
                    'guild_id': 0,
                    'xp': info.get('xp', 0),
                    'level': info.get('level', 0),
                    'last_message': info.get('last_message')
                }).execute()
        print("  ✅ XP Data migrada")
    
    # 4. Blacklist Global
    if os.path.exists("global_blacklist.json"):
        with open("global_blacklist.json", 'r') as f:
            data = json.load(f)
            for user_id in data.get('ids', []):
                supabase.table('global_blacklist').upsert({
                    'user_id': int(user_id)
                }).execute()
        print("  ✅ Blacklist Global migrada")
    
        # 5. Bots Permitidos (migrar a la nueva estructura por servidor)
    if os.path.exists("bots_permitidos.json"):
        with open("bots_permitidos.json", 'r') as f:
            data = json.load(f)
            # Formato antiguo: {"ids": [bot_ids]}
            # Lo convertimos a formato por servidor (guild_id 0 = legacy)
            if "ids" in data:
                bots_lista = data.get("ids", [])
                if bots_lista:
                    supabase.table('bots_permitidos_por_servidor').upsert({
                        'guild_id': 0,  # ID especial para migración
                        'bots_ids': bots_lista
                    }).execute()
        print("  ✅ Bots Permitidos migrados (formato por servidor)")
    
    # ========== NUEVAS MIGRACIONES ==========
    
    # 6. Alianzas
    if os.path.exists("alianzas_data.json"):
        with open("alianzas_data.json", 'r') as f:
            data = json.load(f)
            for guild_id, alianzas in data.items():
                for alianza in alianzas:
                    supabase.table('alianzas_db').upsert({
                        'guild_id': int(guild_id),
                        'alias_id': alianza.get('servidor_id'),
                        'alias_nombre': alianza.get('nombre'),
                        'descripcion': alianza.get('descripcion'),
                        'fecha': alianza.get('fecha'),
                        'added_by': alianza.get('agregado_por')
                    }, on_conflict='guild_id,alias_id').execute()
        print("  ✅ Alianzas migradas")
    
    # 7. Perfiles
    if os.path.exists("perfiles_data.json"):
        with open("perfiles_data.json", 'r') as f:
            data = json.load(f)
            for user_id, info in data.items():
                supabase.table('perfiles_db').upsert({
                    'user_id': int(user_id),
                    'descripcion': info.get('descripcion'),
                    'custom_title': info.get('custom_title')
                }).execute()
        print("  ✅ Perfiles migrados")
    
    # 8. Reputación
    if os.path.exists("reputacion_data.json"):
        with open("reputacion_data.json", 'r') as f:
            data = json.load(f)
            for user_id, info in data.items():
                supabase.table('reputacion_db').upsert({
                    'user_id': int(user_id),
                    'positivos': info.get('positivos', 0),
                    'negativos': info.get('negativos', 0)
                }).execute()
                for votante_id, voto in info.get('votos_recibidos', {}).items():
                    supabase.table('reputacion_votos').upsert({
                        'user_id': int(user_id),
                        'votante_id': int(votante_id),
                        'valor': voto.get('valor') if isinstance(voto, dict) else voto,
                        'votado_at': voto.get('timestamp') if isinstance(voto, dict) else None
                    }).execute()
        print("  ✅ Reputación migrada")
    
    # 9. Economy Data
    if os.path.exists("economy_data.json"):
        with open("economy_data.json", 'r') as f:
            data = json.load(f)
            for user_id, info in data.items():
                supabase.table('economy_data').upsert({
                    'user_id': int(user_id),
                    'coins': info.get('coins', 500),
                    'bank': info.get('bank', 0),
                    'last_daily': info.get('last_daily'),
                    'last_rob': info.get('last_rob')
                }).execute()
        print("  ✅ Economy Data migrada")
    
    # 10. Trust Data
    if os.path.exists("trust_data.json"):
        with open("trust_data.json", 'r') as f:
            data = json.load(f)
            for user_id, info in data.items():
                supabase.table('trust_db').upsert({
                    'user_id': int(user_id),
                    'level': info.get('level', 0),
                    'points': info.get('points', 0)
                }).execute()
        print("  ✅ Trust Data migrada")
    
    # 11. FAQs
    if os.path.exists("faq_data.json"):
        with open("faq_data.json", 'r') as f:
            data = json.load(f)
            for faq in data:
                supabase.table('faq_entries').upsert({
                    'tag': faq.get('tag'),
                    'title': faq.get('title'),
                    'description': faq.get('description'),
                    'guild_id': 0,
                    'author_id': faq.get('author_id')
                }).execute()
        print("  ✅ FAQs migradas")
    
    # 12. Sugerencias
    if os.path.exists("sugerencias_data.json"):
        with open("sugerencias_data.json", 'r') as f:
            data = json.load(f)
            for sug in data.get('sugerencias', []):
                supabase.table('sugerencias').upsert({
                    'id': sug.get('id'),
                    'author_id': sug.get('author_id'),
                    'author_name': sug.get('author_name'),
                    'guild_id': 0,
                    'texto': sug.get('texto'),
                    'upvotes': sug.get('upvotes', 0),
                    'downvotes': sug.get('downvotes', 0),
                    'status': sug.get('status', 'pending'),
                    'message_id': sug.get('message_id'),
                    'created_at': sug.get('timestamp')
                }).execute()
        print("  ✅ Sugerencias migradas")
    
    # 13. Apelaciones
    if os.path.exists("appeals_data.json"):
        with open("appeals_data.json", 'r') as f:
            data = json.load(f)
            for appeal in data:
                supabase.table('appeals').upsert({
                    'id': appeal.get('id'),
                    'user_id': appeal.get('user_id'),
                    'user_name': appeal.get('user_name'),
                    'guild_id': appeal.get('guild_id'),
                    'appeal_text': appeal.get('appeal_text'),
                    'commitment': appeal.get('commitment'),
                    'status': appeal.get('status', 'pending'),
                    'created_at': appeal.get('timestamp')
                }).execute()
        print("  ✅ Apelaciones migradas")
    
    # 14. Reportes
    if os.path.exists("reports_data.json"):
        with open("reports_data.json", 'r') as f:
            data = json.load(f)
            for report in data:
                supabase.table('reports').upsert({
                    'id': report.get('id'),
                    'reporter_id': report.get('user_id'),
                    'target_id': report.get('target_id'),
                    'guild_id': 0,
                    'reason': report.get('reason'),
                    'evidence': report.get('evidence'),
                    'status': report.get('status', 'pending'),
                    'created_at': report.get('timestamp')
                }).execute()
        print("  ✅ Reportes migrados")
    
    # 15. Auto-mensajes
    if os.path.exists("auto_messages.json"):
        with open("auto_messages.json", 'r') as f:
            data = json.load(f)
            for channel_id, info in data.items():
                supabase.table('auto_messages').upsert({
                    'channel_id': int(channel_id),
                    'message': info.get('message'),
                    'interval_seconds': info.get('interval'),
                    'next_post': info.get('next_post'),
                    'last_message_id': info.get('last_message_id')
                }).execute()
        print("  ✅ Auto-mensajes migrados")
    
    # 16. Warns
    if os.path.exists("warns_data.json"):  # Si guardas warns en archivo aparte
        with open("warns_data.json", 'r') as f:
            data = json.load(f)
            for user_id, warns in data.items():
                for warn in warns:
                    supabase.table('warn_db').insert({
                        'user_id': int(user_id),
                        'guild_id': 0,
                        'reason': warn.get('razon'),
                        'warned_at': warn.get('fecha')
                    }).execute()
        print("  ✅ Warns migrados")
    else:
        # Si los warns están en warn_db (memoria), igual hay que guardarlos
        for user_id, warns in warn_db.items():
            for warn in warns:
                supabase.table('warn_db').insert({
                    'user_id': user_id,
                    'guild_id': 0,
                    'reason': warn.get('razon'),
                    'warned_at': warn.get('fecha')
                }).execute()
        print("  ✅ Warns migrados desde memoria")
    
    print("\n✅ MIGRACIÓN COMPLETADA! Todos los datos han sido migrados a Supabase.\n")


# ============================================================
#         PERSISTENCIA — CANALES DE LOG POR SERVIDOR
# ============================================================

LOG_FOLDER = "logs"
LOG_CHANNELS_FILE = os.path.join(LOG_FOLDER, "log_channels.json")

# Crear carpeta logs si no existe
if not os.path.exists(LOG_FOLDER):
    os.makedirs(LOG_FOLDER)
    print(f"  📁 Carpeta '{LOG_FOLDER}' creada")

def cargar_logs_config():
    """Carga configuración de logs desde archivo local o Supabase"""
    global log_channel_by_guild
    
    # Si usamos Supabase, NO cargar desde archivo local (para no sobreescribir)
    if use_supabase:
        print("  📡 Los logs se cargarán desde Supabase en on_ready")
        return
    
    # Fallback a archivo local
    if os.path.exists(LOG_CHANNELS_FILE):
        try:
            with open(LOG_CHANNELS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                log_channel_by_guild = {int(k): int(v) for k, v in data.items()}
                print(f"  ✅ Cargados {len(log_channel_by_guild)} canal(es) de log (local)")
        except Exception as e:
            print(f"  ⚠️ Error cargando log_channels.json: {e}")
    else:
        print("  📝 No hay archivo log_channels.json")

async def cargar_logs_supabase():
    """Carga los canales de log desde Supabase"""
    global log_channel_by_guild
    
    if not use_supabase:
        return
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        response = supabase.table('log_channels').select('*').execute()
        log_channel_by_guild = {}
        for row in response.data:
            log_channel_by_guild[row['guild_id']] = row['channel_id']
        print(f"  ✅ Cargados {len(log_channel_by_guild)} canal(es) de log desde Supabase")
    except Exception as e:
        print(f"  ⚠️ Error cargando logs desde Supabase: {e}")

def guardar_logs_config():
    try:
        # Asegurar que la carpeta existe
        if not os.path.exists(LOG_FOLDER):
            os.makedirs(LOG_FOLDER)
        
        with open(LOG_CHANNELS_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in log_channel_by_guild.items()}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando log_channels.json: {e}")

# ============================================================
#         PERSISTENCIA — NUEVOS SISTEMAS
# ============================================================

DATA_FILES = {
    "xp":           "xp_data.json",
    "economy":      "economy_data.json",
    "faq":          "faq_data.json",
    "auto_messages":"auto_messages.json",
    "reports":      "reports_data.json",
    "appeals":      "appeals_data.json"
}

# ============================================================
#         PERSISTENCIA — SISTEMA COMPLETO CON SUPABASE
# ============================================================

# Diccionario para controlar qué datos ya están en Supabase (evita duplicados)
_supabase_initialized = {
    "xp": False, "economy": False, "faq": False, "auto_messages": False,
    "reports": False, "appeals": False, "alianzas": False, "perfiles": False,
    "reputacion": False, "trust": False, "sugerencias": False, "warns": False
}

def cargar_datos():
    """Carga datos desde Supabase o archivos locales según disponibilidad"""
    global use_supabase
    
    if use_supabase:
        # Cargar desde Supabase de forma asíncrona
        asyncio.create_task(cargar_todo_supabase_async())
    else:
        # Fallback a archivos locales
        _cargar_datos_local()

def _cargar_datos_local():
    """Carga datos desde archivos JSON locales (fallback)"""
    global xp_db, economy_db, faq_entries, auto_messages, reports_db, appeals_db, appeal_counter, report_counter
    
    for name, filename in DATA_FILES.items():
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if name == "xp":
                        xp_db = {}
                        for k, v in data.items():
                            uid = int(k)
                            xp_db[uid] = {
                                "xp": v.get("xp", 0),
                                "level": v.get("level", 0),
                                "last_message": datetime.fromisoformat(v["last_message"]) if v.get("last_message") else None
                            }
                    elif name == "economy":
                        economy_db = {}
                        for k, v in data.items():
                            uid = int(k)
                            economy_db[uid] = {
                                "coins": v.get("coins", 500),
                                "bank": v.get("bank", 0),
                                "last_daily": v.get("last_daily"),
                                "last_rob": v.get("last_rob")
                            }
                    elif name == "faq":
                        faq_entries = data
                    elif name == "auto_messages":
                        auto_messages = {}
                        for k, v in data.items():
                            auto_messages[int(k)] = {
                                "message": v["message"],
                                "interval": v["interval"],
                                "next_post": datetime.fromisoformat(v["next_post"]) if v.get("next_post") else datetime.now(timezone.utc),
                                "last_message_id": v.get("last_message_id")
                            }
                    elif name == "reports":
                        reports_db = data
                        if reports_db:
                            report_counter = max(r["id"] for r in reports_db) + 1
                    elif name == "appeals":
                        appeals_db = data
                        if appeals_db:
                            appeal_counter = max(a["id"] for a in appeals_db) + 1
                    print(f"  ✅ Cargados datos de {name} (local)")
            except Exception as e:
                print(f"  ⚠️ Error cargando {filename}: {e}")

async def cargar_todo_supabase_async():
    """Versión asíncrona de carga desde Supabase"""
    global use_supabase
    
    if not use_supabase:
        return _cargar_datos_local()
    
    supabase = get_supabase()
    if not supabase:
        use_supabase = False
        return _cargar_datos_local()
    
    try:
        await cargar_todo_supabase()
        print("  ✅ Todos los datos cargados desde Supabase")
        return True
    except Exception as e:
        print(f"  ⚠️ Error cargando desde Supabase: {e}")
        use_supabase = False
        _cargar_datos_local()
        return False

def guardar_datos(name):
    """Guarda datos en Supabase (principal) o archivos locales (fallback)"""
    global use_supabase
    
    if use_supabase:
        # Guardar en Supabase según el tipo
        asyncio.create_task(_guardar_dato_en_supabase(name))
    else:
        # Fallback a archivos locales
        _guardar_datos_local(name)

async def _guardar_dato_en_supabase(name):
    """Guarda un tipo específico de dato en Supabase"""
    supabase = get_supabase()
    if not supabase:
        return _guardar_datos_local(name)
    
    try:
        if name == "xp":
            for uid, data in xp_db.items():
                last_msg = data.get('last_message')
                # CORREGIDO: verificar si es datetime
                if isinstance(last_msg, datetime):
                    last_msg_str = last_msg.isoformat()
                else:
                    last_msg_str = last_msg
                
                supabase.table('xp_data').upsert({
                    'user_id': uid,
                    'guild_id': 0,
                    'xp': data.get('xp', 0),
                    'level': data.get('level', 0),
                    'last_message': last_msg_str
                }).execute()
            print(f"  ✅ XP Data guardada en Supabase ({len(xp_db)} usuarios)")
        
        elif name == "economy":
            for uid, data in economy_db.items():
                supabase.table('economy_data').upsert({
                    'user_id': uid,
                    'coins': data.get('coins', 500),
                    'bank': data.get('bank', 0),
                    'last_daily': data.get('last_daily'),
                    'last_rob': data.get('last_rob')
                }).execute()
            print(f"  ✅ Economy Data guardada en Supabase ({len(economy_db)} usuarios)")
        
        elif name == "faq":
            for faq in faq_entries:
                supabase.table('faq_entries').upsert({
                    'tag': faq.get('tag'),
                    'title': faq.get('title'),
                    'description': faq.get('description'),
                    'guild_id': 0,
                    'author_id': faq.get('author_id')
                }).execute()
            print(f"  ✅ FAQs guardadas en Supabase ({len(faq_entries)} entradas)")
        
        elif name == "auto_messages":
            for channel_id, data in auto_messages.items():
                supabase.table('auto_messages').upsert({
                    'channel_id': channel_id,
                    'message': data.get('message'),
                    'interval_seconds': data.get('interval'),
                    'next_post': data.get('next_post').isoformat() if data.get('next_post') else None,
                    'last_message_id': data.get('last_message_id')
                }).execute()
            print(f"  ✅ Auto-mensajes guardados en Supabase ({len(auto_messages)} canales)")
        
        elif name == "reports":
            for report in reports_db:
                supabase.table('reports').upsert({
                    'id': report.get('id'),
                    'reporter_id': report.get('user_id'),
                    'target_id': report.get('target_id'),
                    'guild_id': 0,
                    'reason': report.get('reason'),
                    'evidence': report.get('evidence'),
                    'status': report.get('status', 'pending'),
                    'created_at': report.get('timestamp')
                }).execute()
            print(f"  ✅ Reportes guardados en Supabase ({len(reports_db)} reportes)")
        
        elif name == "appeals":
            for appeal in appeals_db:
                supabase.table('appeals').upsert({
                    'id': appeal.get('id'),
                    'user_id': appeal.get('user_id'),
                    'user_name': appeal.get('user_name'),
                    'guild_id': appeal.get('guild_id'),
                    'appeal_text': appeal.get('appeal_text'),
                    'commitment': appeal.get('commitment'),
                    'status': appeal.get('status', 'pending'),
                    'created_at': appeal.get('timestamp')
                }).execute()
            print(f"  ✅ Apelaciones guardadas en Supabase ({len(appeals_db)} apelaciones)")
        
        else:
            print(f"  ⚠️ Tipo de dato desconocido: {name}")
            
    except Exception as e:
        print(f"  ⚠️ Error guardando '{name}' en Supabase: {e}")
        _guardar_datos_local(name)

def _guardar_datos_local(name):
    """Guarda datos en archivos locales (fallback)"""
    filename = DATA_FILES.get(name)
    if not filename:
        return
    try:
        with open(filename, "w", encoding="utf-8") as f:
            data = None
            if name == "xp":
                data = {}
                for uid, v in xp_db.items():
                    data[str(uid)] = {
                        "xp": v.get("xp", 0),
                        "level": v.get("level", 0),
                        "last_message": v["last_message"].isoformat() if v.get("last_message") else None
                    }
            elif name == "economy":
                data = {str(k): v for k, v in economy_db.items()}
            elif name == "faq":
                data = faq_entries
            elif name == "auto_messages":
                data = {}
                for k, v in auto_messages.items():
                    data[str(k)] = {
                        "message": v["message"],
                        "interval": v["interval"],
                        "next_post": v["next_post"].isoformat() if v.get("next_post") else None,
                        "last_message_id": v.get("last_message_id")
                    }
            elif name == "reports":
                data = reports_db
            elif name == "appeals":
                data = appeals_db
            if data is not None:
                json.dump(data, f, ensure_ascii=False, indent=2)
                print(f"  💾 Datos '{name}' guardados en JSON local (fallback)")
    except Exception as e:
        print(f"  ⚠️ Error guardando {filename}: {e}")


# ============================================================
#         FUNCIONES DE PERSISTENCIA ADICIONALES
# ============================================================

def guardar_alianzas():
    """Guarda alianzas en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_alianzas_supabase())
    else:
        _guardar_alianzas_local()

async def _guardar_alianzas_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_alianzas_local()
    
    try:
        for guild_id, alianzas in alianzas_db.items():
            for alianza in alianzas:
                supabase.table('alianzas_db').upsert({
                    'guild_id': guild_id,
                    'alias_id': alianza.get('servidor_id'),
                    'alias_nombre': alianza.get('nombre'),
                    'descripcion': alianza.get('descripcion'),
                    'fecha': alianza.get('fecha'),
                    'added_by': alianza.get('agregado_por')
                }, on_conflict='guild_id,alias_id').execute()
        print(f"  ✅ Alianzas guardadas en Supabase ({sum(len(v) for v in alianzas_db.values())} alianzas)")
    except Exception as e:
        print(f"  ⚠️ Error guardando alianzas en Supabase: {e}")
        _guardar_alianzas_local()

def _guardar_alianzas_local():
    try:
        with open(ALIANZAS_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in alianzas_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando alianzas local: {e}")


def guardar_perfiles():
    """Guarda perfiles en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_perfiles_supabase())
    else:
        _guardar_perfiles_local()

async def _guardar_perfiles_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_perfiles_local()
    
    try:
        for uid, data in perfiles_db.items():
            supabase.table('perfiles_db').upsert({
                'user_id': uid,
                'descripcion': data.get('descripcion'),
                'custom_title': data.get('custom_title')
            }).execute()
        print(f"  ✅ Perfiles guardados en Supabase ({len(perfiles_db)} perfiles)")
    except Exception as e:
        print(f"  ⚠️ Error guardando perfiles en Supabase: {e}")
        _guardar_perfiles_local()

def _guardar_perfiles_local():
    try:
        with open(PERFILES_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in perfiles_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando perfiles local: {e}")


def guardar_reputacion():
    """Guarda reputación en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_reputacion_supabase())
    else:
        _guardar_reputacion_local()

async def _guardar_reputacion_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_reputacion_local()
    
    try:
        for uid, data in reputacion_db.items():
            supabase.table('reputacion_db').upsert({
                'user_id': uid,
                'positivos': data.get('positivos', 0),
                'negativos': data.get('negativos', 0)
            }).execute()
            
            for votante_id, voto in data.get('votos_recibidos', {}).items():
                supabase.table('reputacion_votos').upsert({
                    'user_id': uid,
                    'votante_id': int(votante_id),
                    'valor': voto.get('valor', 0),
                    'votado_at': voto.get('timestamp').isoformat() if voto.get('timestamp') else None
                }, on_conflict='user_id,votante_id').execute()
        print(f"  ✅ Reputación guardada en Supabase ({len(reputacion_db)} usuarios)")
    except Exception as e:
        print(f"  ⚠️ Error guardando reputación en Supabase: {e}")
        _guardar_reputacion_local()

def _guardar_reputacion_local():
    try:
        data = {}
        for uid, info in reputacion_db.items():
            votos = {}
            for votante_id, voto_info in info.get("votos_recibidos", {}).items():
                votos[str(votante_id)] = {
                    "valor": voto_info["valor"],
                    "timestamp": voto_info["timestamp"].isoformat() if voto_info.get("timestamp") else None
                }
            data[str(uid)] = {
                "positivos": info["positivos"],
                "negativos": info["negativos"],
                "votos_recibidos": votos
            }
        with open(REPUTACION_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"  ⚠️ Error guardando reputación local: {e}")


def guardar_trust():
    """Guarda trust levels en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_trust_supabase())
    else:
        _guardar_trust_local()

async def _guardar_trust_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_trust_local()
    
    try:
        for uid, data in trust_db.items():
            supabase.table('trust_db').upsert({
                'user_id': uid,
                'level': data.get('level', 0),
                'points': data.get('points', 0)
            }).execute()
        print(f"  ✅ Trust Levels guardados en Supabase ({len(trust_db)} usuarios)")
    except Exception as e:
        print(f"  ⚠️ Error guardando trust en Supabase: {e}")
        _guardar_trust_local()

def _guardar_trust_local():
    try:
        with open(TRUST_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in trust_db.items()}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando trust local: {e}")


def guardar_sugerencias():
    """Guarda sugerencias en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_sugerencias_supabase())
    else:
        _guardar_sugerencias_local()

async def _guardar_sugerencias_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_sugerencias_local()
    
    try:
        for sug in sugerencias_db:
            supabase.table('sugerencias').upsert({
                'id': sug.get('id'),
                'author_id': sug.get('author_id'),
                'author_name': sug.get('author_name'),
                'guild_id': 0,
                'texto': sug.get('texto'),
                'upvotes': sug.get('upvotes', 0),
                'downvotes': sug.get('downvotes', 0),
                'status': sug.get('status', 'pending'),
                'message_id': sug.get('message_id'),
                'created_at': sug.get('timestamp')
            }).execute()
        print(f"  ✅ Sugerencias guardadas en Supabase ({len(sugerencias_db)} sugerencias)")
    except Exception as e:
        print(f"  ⚠️ Error guardando sugerencias en Supabase: {e}")
        _guardar_sugerencias_local()

def _guardar_sugerencias_local():
    try:
        with open(SUGERENCIAS_FILE, "w", encoding="utf-8") as f:
            json.dump({"sugerencias": sugerencias_db, "counter": sugerencias_counter}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando sugerencias local: {e}")


def guardar_logs_config():
    """Guarda logs en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_logs_supabase())
    else:
        _guardar_logs_local()

async def _guardar_logs_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_logs_local()
    
    try:
        # Primero limpiar tabla y luego insertar (o usar upsert)
        for guild_id, channel_id in log_channel_by_guild.items():
            supabase.table('log_channels').upsert({
                'guild_id': guild_id,
                'channel_id': channel_id
            }).execute()
        print(f"  ✅ Logs config guardados en Supabase ({len(log_channel_by_guild)} servidores)")
    except Exception as e:
        print(f"  ⚠️ Error guardando logs en Supabase: {e}")
        _guardar_logs_local()

def _guardar_logs_local():
    try:
        if not os.path.exists(LOG_FOLDER):
            os.makedirs(LOG_FOLDER)
        with open(LOG_CHANNELS_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in log_channel_by_guild.items()}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando logs local: {e}")

async def guardar_logs_config_supabase():
    """Guarda los canales de log en Supabase"""
    if not use_supabase:
        return
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        for guild_id, channel_id in log_channel_by_guild.items():
            supabase.table('log_channels').upsert({
                'guild_id': guild_id,
                'channel_id': channel_id,
                'updated_at': datetime.now(timezone.utc).isoformat()
            }).execute()
        print(f"  ✅ Logs guardados en Supabase ({len(log_channel_by_guild)} servidores)")
    except Exception as e:
        print(f"  ⚠️ Error guardando logs en Supabase: {e}")


def guardar_blacklist_global():
    """Guarda blacklist global en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_blacklist_supabase())
    else:
        _guardar_blacklist_local()

async def _guardar_blacklist_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_blacklist_local()
    
    try:
        for uid in global_blacklist:
            supabase.table('global_blacklist').upsert({
                'user_id': uid
            }).execute()
        print(f"  ✅ Blacklist Global guardada en Supabase ({len(global_blacklist)} usuarios)")
    except Exception as e:
        print(f"  ⚠️ Error guardando blacklist en Supabase: {e}")
        _guardar_blacklist_local()

def _guardar_blacklist_local():
    try:
        with open(GLOBAL_BLACKLIST_FILE, "w", encoding="utf-8") as f:
            json.dump({"ids": list(global_blacklist)}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando blacklist local: {e}")


def guardar_bots_permitidos():
    """Guarda bots permitidos en Supabase o JSON"""
    if use_supabase:
        asyncio.create_task(_guardar_bots_supabase())
    else:
        _guardar_bots_local()

async def _guardar_bots_supabase():
    supabase = get_supabase()
    if not supabase:
        return _guardar_bots_local()
    
    try:
        for bid in bots_permitidos:
            supabase.table('bots_permitidos').upsert({
                'bot_id': bid
            }).execute()
        print(f"  ✅ Bots Permitidos guardados en Supabase ({len(bots_permitidos)} bots)")
    except Exception as e:
        print(f"  ⚠️ Error guardando bots en Supabase: {e}")
        _guardar_bots_local()

def _guardar_bots_local():
    try:
        with open(BOTS_PERMITIDOS_FILE, "w", encoding="utf-8") as f:
            json.dump({"ids": list(bots_permitidos)}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando bots local: {e}")


def guardar_todo_completo():
    """Guarda TODOS los datos en Supabase (función de respaldo)"""
    if not use_supabase:
        return
    
    asyncio.create_task(guardar_todo_supabase())
    print("🔄 Iniciando guardado completo de todos los datos...")

# ============================================================
#         HELPER — log_event con canal por servidor
# ============================================================

def general_log_channel(guild):
    from nexus_audit_logs import effective, staff_channel
    cid=effective(get_guild_cfg(guild.id),'general',log_channel_by_guild.get(guild.id) or config.LOG_CHANNEL_ID)
    channel=guild.get_channel(int(cid)) if cid and hasattr(guild,"get_channel") else None
    return channel if staff_channel(guild,channel) else None


async def log_guild(bot, guild, titulo: str, descripcion: str,
                    color: int = 0x5865F2, miembro=None):
    if guild is None:
        return
    set_style_context(bot, guild)
    try:
        path = f"logs/audit_{guild.id}.json"
        rows = read_json(path, [])
        rows.append({"title": titulo, "description": descripcion, "member_id": getattr(miembro,"id",None), "at": datetime.now(timezone.utc).isoformat()})
        atomic_json(path, rows[-500:])
    except Exception as e:
        print(f"⚠️ No se pudo guardar auditoría local: {type(e).__name__}")
    if get_guild_cfg(guild.id).get('control_audit_enabled') is False:return
    canal = general_log_channel(guild)
    if titulo.startswith('AntiAlts'):
        from nexus_audit_logs import staff_channel
        staff=guild.get_channel(int(get_guild_cfg(guild.id).get('audit_log_staff') or 0))
        if staff_channel(guild,staff):canal=staff
    if titulo.startswith('IA DETECTED'):
        from nexus_audit_logs import staff_channel
        custom=guild.get_channel(int(get_guild_cfg(guild.id).get('ai_review_channel') or 0))
        if staff_channel(guild,custom):canal=custom
    if canal is None:
        return
    e = studio_embed(titulo, descripcion, kind="staff", color=color)
    e.set_author(name="NEXUSGUARD / STAFF AUDIT", icon_url=bot.user.display_avatar.url)
    if miembro:
        e.set_thumbnail(url=miembro.display_avatar.url)
        e.add_field(name="Identificador",value=f"`{miembro.id}`",inline=True)
    e.set_footer(text=f"NexusGuard · Auditoría de {guild.name}")
    from nexus_translation import translate_embed
    await translate_embed(e,get_guild_cfg(guild.id))
    from nexus_event_studio import decorate,log_path
    decorate(e,bot,guild,log_path(titulo))
    try:
        await canal.send(embed=e, allowed_mentions=discord.AllowedMentions.none(), **auto_banner(e, guild, kind=(KINDS.get(titulo.rsplit(" · ",1)[-1],"staff") if titulo.startswith("Moderación") else "ia_detected_v146" if titulo.startswith("IA DETECTED") else "antibots" if titulo.startswith("AntiBots") else "logs_general"),channel=canal))
    except discord.HTTPException:
        print(f"⚠️ No se pudo entregar el registro a {guild.id}")


async def automod_notice(message, titulo: str, descripcion: str, *, color: int = 0xF4B860):
    if not message or not message.guild or not message.channel:
        return
    set_style_context(bot, message.guild)
    e = studio_embed(titulo, descripcion, kind="security", color=color)
    e.set_author(name="NEXUSGUARD / AUTO MOD", icon_url=bot.user.display_avatar.url)
    e.set_footer(text=f"NexusGuard · Protección activa en {message.guild.name}")
    from nexus_embed_studio import event_style
    event_style(e,bot,message.guild,"evento automod")
    from nexus_translation import translate_embed
    await translate_embed(e,get_guild_cfg(message.guild.id))
    try:
        await message.channel.send(embed=e, delete_after=8, allowed_mentions=discord.AllowedMentions.none(), **auto_banner(e, message.guild, kind="security", channel=message.channel))
    except discord.HTTPException:
        pass

# ============================================================
#   ✅ HELPER — Detectar si un canal es privado (NO tocar)
# ============================================================

def canal_es_privado(channel) -> bool:
    everyone = channel.guild.default_role
    overwrite = channel.overwrites_for(everyone)
    if overwrite.read_messages is False:
        return True
    if channel.category is not None:
        cat_overwrite = channel.category.overwrites_for(everyone)
        if cat_overwrite.read_messages is False:
            if overwrite.read_messages is not True:
                return True
    return False

# ============================================================
#         SISTEMA DE ADMINS DEL BOT (SEGURO)
# ============================================================

admin_bot_db = set()

def es_admin_bot(uid: int) -> bool:
    # Owner Studio may delegate Premium/subscription management to explicit Discord IDs.
    try:
        from nexus_owner_extras import load as load_owner_extras
        delegated = str(uid) in load_owner_extras().get('premium_ids', [])
    except Exception:
        delegated = False
    return es_owner(uid) or uid in admin_bot_db or delegated

COMANDOS_ADMIN = {"mute", "silenciar", "unmute", "desmute", "purge", "clear", "limpiar", "say", "decir", "role", "rol"}

def solo_owners_o_admins():
    async def predicate(ctx):
        if ctx.command and ctx.command.name in {"faq_add","faq_remove","reportes","resolver","sugerencias","aprobar_sug","denegar_sug"} and staff_allowed(ctx.author,ctx.guild):return True
        if es_owner(ctx.author.id, ctx.guild):
            return True
        if ctx.author.id in admin_bot_db:
            if ctx.command and ctx.command.name.lower() in COMANDOS_ADMIN:
                return True
            else:
                raise commands.CheckFailure('Este comando es exclusivo de propietarios.')
        raise commands.CheckFailure('Solo los propietarios pueden usar este comando.')
    return commands.check(predicate)

async def slash_es_owner(interaction: discord.Interaction) -> bool:
    if guild_info(getattr(interaction.command,"qualified_name","")) and staff_allowed(interaction.user,interaction.guild): return True
    if es_owner(interaction.user.id, interaction.guild):
        return True
    raise app_commands.CheckFailure('Solo los propietarios pueden usar este comando.')

async def slash_es_owner_o_admin(interaction: discord.Interaction) -> bool:
    if guild_info(getattr(interaction.command,"qualified_name","")) and staff_allowed(interaction.user,interaction.guild): return True
    if es_owner(interaction.user.id, interaction.guild):
        return True
    if interaction.user.id in admin_bot_db:
        return True
    raise app_commands.CheckFailure('Solo propietarios y administradores autorizados del bot.')

# ============================================================
#     VIEW PARA CAPTCHA CON BOTÓN REENVIAR CÓDIGO
# ============================================================

from nexus_verification_panel import captcha_message_options, delete_captcha_prompt

class CaptchaView(discord.ui.View):
    def __init__(self, member: discord.Member, guild: discord.Guild, canal_verificacion=None):
        super().__init__(timeout=300)
        self.member = member
        self.guild  = guild
        self.canal_verificacion = canal_verificacion

    @discord.ui.button(label="🔄 Reenviar código", style=discord.ButtonStyle.secondary, custom_id="captcha_resend")
    async def reenviar_codigo(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.member.id:
            return await interaction.response.send_message(
                embed=embed_err("Sin permiso", "Este botón es solo para el usuario que está verificándose."),
                ephemeral=True
            )
        if (self.guild.id,self.member.id) not in captcha_pendiente:
            button.disabled = True
            await interaction.response.edit_message(view=self)
            return await interaction.followup.send(
                embed=embed_info("Ya verificado", "Ya completaste la verificación o fue cancelada."),
                ephemeral=True
            )
        nuevo_codigo = ''.join(random.choices(string.ascii_uppercase + string.digits, k=int(get_guild_cfg(self.guild.id).get('captcha_length') or 6)))
        cfg=get_guild_cfg(self.guild.id)
        prior=captcha_pendiente[(self.guild.id,self.member.id)]
        captcha_pendiente[(self.guild.id,self.member.id)] = {"codigo": nuevo_codigo, "intentos": prior.get('intentos',0), "channel_id": getattr(self.canal_verificacion,"id",None), 'prompt':prior.get('prompt') or interaction.message}
        dm_ok = False
        try:
            await self.member.send(**captcha_message_options(cfg,NexusEmbed(
                title=f"🔐 Nuevo código — {self.guild.name}",
                description=(
                    f"Se generó un **nuevo código** de verificación:\n"
                    f"```\n{nuevo_codigo}\n```\n"
                    f"Escríbelo en el canal de verificación."
                ),
                color=0x5865F2
            )))
            dm_ok = True
        except Exception:
            pass
        if dm_ok:
            await interaction.response.send_message(
                **captcha_message_options(cfg,embed_ok("✉️ Código reenviado", f"{self.member.mention} revisa tus mensajes privados.")),
                ephemeral=True
            )
            try:
                ack=await interaction.original_response();asyncio.create_task(delete_captcha_prompt(ack,10))
            except discord.HTTPException:pass
            if interaction.message:asyncio.create_task(delete_captcha_prompt(interaction.message,10))
        else:
            await interaction.response.send_message(
                **captcha_message_options(cfg,NexusEmbed(
                    title="🔐 Tu nuevo código",
                    description=(
                        f"No se pudo enviar por DM. Código (solo visible para ti):\n"
                        f"```\n{nuevo_codigo}\n```\nEscríbelo aquí para verificarte."
                    ),
                    color=0xf39c12
                )),
                ephemeral=True
            )
            if interaction.message:asyncio.create_task(delete_captcha_prompt(interaction.message,10))
        await log_guild(bot, self.guild, "🔄 Captcha reenviado",
                        f"**{self.member}** solicitó un nuevo código.", color=0x3498db, miembro=self.member)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True

# ============================================================
#         SISTEMA DE NIVELES (XP)
# ============================================================

async def procesar_xp(member: discord.Member, guild: discord.Guild, source=None):
    if member.bot:
        return
    now = datetime.now(timezone.utc)
    uid = member.id
    if uid not in xp_db:
        xp_db[uid] = {"xp": 0, "level": 0, "last_message": None}
 
    last_msg = xp_db[uid].get("last_message")
    if last_msg:
        # Soporte para string ISO o datetime
        if isinstance(last_msg, str):
            last_msg = datetime.fromisoformat(last_msg)
        if (now - last_msg).total_seconds() < XP_COOLDOWN:
            return
 
    if random.randint(1, 100) > CHANCE_XP:
        return
 
    # Dar XP aleatorio entre XP_BASE y XP_BASE*2
    ganancia = random.randint(XP_BASE, XP_BASE * 2) * XP_MULTIPLICADOR
    xp_db[uid]["xp"] += ganancia
    xp_db[uid]["last_message"] = now
 
    xp_actual    = xp_db[uid]["xp"]
    nivel_actual = xp_db[uid]["level"]
    nuevo_nivel  = nivel_desde_xp(xp_actual)
 
    if nuevo_nivel > nivel_actual:
        xp_db[uid]["level"] = nuevo_nivel
 
        # Recompensa en monedas
        if uid not in economy_db:
            economy_db[uid] = {"coins": 500, "bank": 0, "last_daily": None}
        recompensa = nuevo_nivel * 150
        economy_db[uid]["coins"] = economy_db[uid].get("coins", 0) + recompensa
        guardar_datos("economy")
 
        # Persist before publishing; legacy XP is not copied into guild XP.
        guardar_datos("xp")
        canal_log=source if isinstance(source,discord.TextChannel) else guild.system_channel or general_log_channel(guild)
        if canal_log:
            from nexus_v14 import send_rank_card
            from nexus_v14 import rank_position
            pos=rank_position(guild,xp_db,member.id,xp_actual)
            try:await send_rank_card(bot,canal_log,member,xp_actual,nuevo_nivel,pos,old=nivel_actual,lower=xp_para_nivel(nuevo_nivel),upper=xp_para_nivel(nuevo_nivel+1),reward=recompensa)
            except discord.HTTPException as exc:print(f"⚠️ Aviso de nivel: Discord HTTP {exc.status} guild={guild.id}")
        return

    guardar_datos("xp")

# ============================================================
#         SISTEMA DE ECONOMÍA
# ============================================================

# ✅ AGREGAR ESTO AQUÍ (nueva función con cache)
@lru_cache(maxsize=1000)
def obtener_economia_cache(uid: int):
    """Versión cacheada de obtener_economia (más rápida)"""
    return economy_db.get(uid, {"coins": 500, "bank": 0, "last_daily": None})

# ✅ Esta es la función ORIGINAL que ya existe (NO la borres)
async def obtener_economia(uid: int):
    if uid not in economy_db:
        economy_db[uid] = {"coins": 500, "bank": 0, "last_daily": None}
        guardar_datos("economy")
    return economy_db[uid]

# ============================================================
#         AUTO-MENSAJES LOOP
# ============================================================

@tasks.loop(seconds=120)
async def auto_messages_loop():
    now = datetime.now(timezone.utc)
    for channel_id, data in auto_messages.items():
        if data["next_post"] <= now:
            channel = bot.get_channel(channel_id)
            if channel:
                try:
                    msg = await channel.send(data["message"])
                    data["last_message_id"] = msg.id
                    data["next_post"] = now + timedelta(seconds=data["interval"])
                    guardar_datos("auto_messages")
                except Exception as e:
                    print(f"Error en auto-mensaje: {e}")

# ============================================================
#         GIVEAWAYS LOOP
# ============================================================

@tasks.loop(seconds=30)
async def giveaways_loop():
    now = datetime.now(timezone.utc)
    to_remove = []
    for channel_id, giveaway in active_giveaways.items():
        if giveaway["end_time"] <= now:
            channel = bot.get_channel(channel_id)
            if channel:
                entries        = giveaway["entries"]
                winners_count  = min(giveaway["winners"], len(entries))
                if winners_count > 0 and entries:
                    winners = random.sample(entries, winners_count)
                    winners_mentions = ", ".join([f"<@{w}>" for w in winners])
                    result_msg = (f"🎉 **SORTEO FINALIZADO** 🎉\n**Premio:** {giveaway['prize']}\n"
                                  f"**Ganadores:** {winners_mentions}\n\n¡Felicidades!")
                else:
                    result_msg = f"🎉 **SORTEO FINALIZADO** 🎉\n**Premio:** {giveaway['prize']}\nNo hubo participantes :("
                try:
                    await channel.send(result_msg)
                    if winners_count > 0:
                        for w in winners:
                            user = await bot.fetch_user(w)
                            if user:
                                await user.send(f"🎉 ¡Felicidades! Ganaste el sorteo **{giveaway['prize']}** en {channel.guild.name}.")
                except Exception:
                    pass
            to_remove.append(channel_id)
    for channel_id in to_remove:
        del active_giveaways[channel_id]

# ============================================================
#              LÓGICA DE DETECCIÓN DE ALTS (OPTIMIZADA)
# ============================================================

# ── Caché para miembros del servidor ──────────────────────
_miembros_cache = {}
_MIEMBROS_CACHE_TTL = 300  # 5 minutos

def obtener_miembros_humanos_cached(guild):
    """Obtiene miembros humanos del servidor con caché de 5 minutos"""
    ahora = datetime.now(timezone.utc).timestamp()
    guild_id = guild.id
    
    if guild_id in _miembros_cache:
        cached_time, miembros = _miembros_cache[guild_id]
        if ahora - cached_time < _MIEMBROS_CACHE_TTL:
            return miembros
    
    # Cache expirado, actualizar
    miembros = [m for m in guild.members if not m.bot]
    _miembros_cache[guild_id] = (ahora, miembros)
    return miembros

# ── Caché para resultados de riesgo (evita recalcular al mismo usuario) ──
_riesgo_cache = {}
_RIESGO_CACHE_TTL = 60  # 1 minuto

def calcular_riesgo_alt(member: discord.Member, guild: discord.Guild) -> dict:
    """Versión optimizada con caché de 1 minuto"""
    ahora = datetime.now(timezone.utc)
    uid = member.id
    ahora_ts = ahora.timestamp()
    
    # Verificar caché
    if (guild.id,uid) in _riesgo_cache:
        cached_time, resultado = _riesgo_cache[(guild.id,uid)]
        if ahora_ts - cached_time < _RIESGO_CACHE_TTL:
            return resultado
    
    edad_dias = (ahora - member.created_at).days
    puntos = 0
    razones = []

    # ── Edad de la cuenta (optimizado: if-elif ordenado) ──
    if edad_dias < 3:
        puntos += 50
        razones.append(f"Cuenta creada hace solo **{edad_dias} día(s)**  ⚠️ MUY NUEVA")
    elif edad_dias < 7:
        puntos += 40
        razones.append(f"Cuenta creada hace solo **{edad_dias} día(s)**")
    elif edad_dias < 30:
        puntos += 20
        razones.append(f"Cuenta creada hace **{edad_dias} días** (menos de 1 mes)")
    elif edad_dias < 90:
        puntos += 10
        razones.append(f"Cuenta de **{edad_dias} días** (menos de 3 meses)")

    # ── Sin avatar ───────────────────────────────────────
    if member.avatar is None:
        puntos += 15
        razones.append("Sin avatar personalizado")

    # ── Sin roles (acceso más rápido) ─────────────────────
    if len(member._roles) <= 1:  # _roles es más rápido que roles
        puntos += 10
        razones.append("Sin roles asignados")

    # ── Tiempo desde que se unió ─────────────────────────
    if member.joined_at:
        dias_srv = (ahora - member.joined_at).days
        if dias_srv < 1:
            puntos += 15
            razones.append("Se unió hace menos de 24 horas")
        elif dias_srv < 7:
            puntos += 8
            razones.append(f"Se unió hace solo **{dias_srv} día(s)**")

    # ── Optimización: compilar regex una sola vez ────────
    nombre = member.name
    if re.search(r'\d{4,}$', nombre):
        puntos += 10
        razones.append("Nombre con muchos números al final")

    if re.match(r'^[A-Za-z]{3,6}\d{4,}$', nombre):
        puntos += 8
        razones.append("Nombre con patrón genérico (letras + números corto)")


    # ── Warns previos (acceso directo) ───────────────────
    warns = guild_warns(guild,uid)
    if warns:
        warns_count = len(warns)
        puntos += min(warns_count * 5, 20)
        razones.append(f"Tiene **{warns_count} advertencia(s)**")

    # ── Coincidencia de nombre con miembros existentes (OPTIMIZADO) ──
    posibles_alts = []
    nombre_limpio = re.sub(r'[\d_\-\.]+', '', nombre.lower()).strip()
    
    if len(nombre_limpio) >= 3:
        miembros = obtener_miembros_humanos_cached(guild)
        # Limitar a primeros 50 miembros y excluir al actual
        for m in miembros[:50]:
            if m.id == uid:
                continue
            otro = re.sub(r'[\d_\-\.]+', '', m.name.lower()).strip()
            if len(otro) >= 3:
                # Combinar condiciones para una sola verificación
                diff_len = abs(len(nombre_limpio) - len(otro))
                if diff_len <= 4 and (nombre_limpio in otro or otro in nombre_limpio):
                    posibles_alts.append(m)
                    if len(posibles_alts) >= 5:  # Límite de 5 alts
                        break

    if posibles_alts:
        puntos += 15
        nombres = ", ".join([f"`{m.name}`" for m in posibles_alts[:3]])
        razones.append(f"Nombre similar a: {nombres}")

    # ── VPN/proxy (optimizado: combinar condiciones) ─────
    if edad_dias < 7 and member.avatar is None and re.search(r'\d{4,}', nombre):
        puntos += 10
        razones.append("Perfil vacío + nombre genérico + cuenta nueva (señal débil)")

    puntos = min(puntos, 100)

    # Determinar nivel (optimizado con tabla)
    if puntos >= 60:
        nivel = "🔴 Alto"
    elif puntos >= 30:
        nivel = "🟡 Medio"
    else:
        nivel = "🟢 Bajo"

    resultado = {
        "puntos": puntos,
        "nivel": nivel,
        "razones": razones,
        "posibles_alts": posibles_alts
    }
    
    # Guardar en caché
    _riesgo_cache[(guild.id,uid)] = (ahora_ts, resultado)
    
    return resultado

# ── Limpiar caché periódicamente (opcional) ──────────────
@tasks.loop(hours=1)
async def limpiar_cache_alts():
    """Limpia la caché de alts cada hora para liberar memoria"""
    _riesgo_cache.clear()
    _miembros_cache.clear()
    print("🧹 Caché de detección de alts limpiada")

# ============================================================
# ══════════════ NUEVAS FUNCIONES CORE ═══════════════════════
# ============================================================

# ── 1. BLACKLIST GLOBAL ──────────────────────────────────

def cargar_blacklist_global():
    global global_blacklist
    if os.path.exists(GLOBAL_BLACKLIST_FILE):
        try:
            with open(GLOBAL_BLACKLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                global_blacklist = set(data.get("ids", []))
                print(f"  ✅ Blacklist global: {len(global_blacklist)} usuarios")
        except Exception as e:
            print(f"  ⚠️ Error cargando blacklist global: {e}")
    else:
        print("  📝 Sin blacklist_global.json")

def guardar_blacklist_global():
    try:
        with open(GLOBAL_BLACKLIST_FILE, "w", encoding="utf-8") as f:
            json.dump({"ids": list(global_blacklist)}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando blacklist global: {e}")

async def aplicar_blacklist(member: discord.Member) -> bool:
    """
    Comprueba si un miembro está en la blacklist global y actúa.
    Retorna True si se tomó acción.
    """
    if member.id not in global_blacklist:
        return False
    if es_owner(member.id):
        return False

    guild = member.guild
    cfg   = get_guild_cfg(guild.id)
    if not cfg["blacklist_global"]:
        return False

    accion = GLOBAL_BLACKLIST_ACCION
    
    # Obtener información de quién y cuándo fue agregado a la blacklist
    blacklist_info = obtener_info_blacklist(member.id)
    
    # Crear embed mejorado
    embed = NexusEmbed(
        title="⛔ ACCESO DENEGADO",
        description=f"**{member.mention}**, estás en la **Blacklist Global** y no puedes unirte a **{guild.name}**.",
        color=0xe74c3c,
        timestamp=datetime.now(timezone.utc)
    )
    
    # Añadir información del usuario
    embed.add_field(
        name="👤 Tu información",
        value=f"**Usuario:** {member}\n**ID:** `{member.id}`",
        inline=False
    )
    
    # Añadir información de la blacklist (si está disponible)
    if blacklist_info:
        embed.add_field(
            name="📋 Información de la blacklist",
            value=f"**Agregado por:** {blacklist_info.get('staff', 'Desconocido')}\n"
                  f"**Fecha:** {blacklist_info.get('fecha', 'Desconocida')}\n"
                  f"**Razón:** {blacklist_info.get('razon', 'No especificada')}",
            inline=False
        )
    else:
        embed.add_field(
            name="📋 Información de la blacklist",
            value="No hay información adicional disponible.",
            inline=False
        )
    
    # Añadir instrucciones de apelación
    embed.add_field(
        name="📝 ¿Crees que es un error?",
        value="Puedes solicitar una **apelación** siguiendo estos pasos:\n\n"
              "1️⃣ Envía un mensaje a un **Administrador** o **Staff**\n"
              "2️⃣ Explica tu situación de manera clara y respetuosa\n"
              "3️⃣ Espera su respuesta (puede tardar algunas horas/días)\n\n"
              "⚠️ **No intentes unirte de nuevo hasta recibir una respuesta**",
        inline=False
    )
    
    # Añadir footer con instrucciones
    embed.set_footer(
        text="💡 Apelación | Espera respuesta del Staff • No re-intentes unirte",
        icon_url=guild.icon.url if guild.icon else None
    )
    
    # Color rojo oscuro para el borde
    embed.color = 0x992222
    
    try:
        await member.send(embed=embed)
    except Exception:
        # Si no se puede enviar DM, al menos intentamos con un mensaje simple
        try:
            await member.send("⛔ Estás en la blacklist global. Contacta al staff para apelar.")
        except Exception:
            pass

    # Ejecutar acción (ban, kick o warn)
    if accion == "ban":
        try:
            await guild.ban(member, reason="Blacklist global", delete_message_days=0)
        except Exception:
            pass
        accion_txt = "Baneado"
    elif accion == "kick":
        try:
            await member.kick(reason="Blacklist global")
        except Exception:
            pass
        accion_txt = "Expulsado"
    else:
        record_guild_warn(guild,member.id,{
            "razon": "Blacklist global",
            "fecha": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M")
        })
        accion_txt = "Advertido"

    await log_guild(bot, guild, "⛔ Blacklist Global activada",
                    f"**{member}** (`{member.id}`) detectado en la blacklist global.\n"
                    f"Acción: **{accion_txt}**",
                    color=0xe74c3c, miembro=member)
    return True

def obtener_info_blacklist(user_id: int) -> dict:
    """
    Obtiene información de cuándo y quién agregó a un usuario a la blacklist global.
    Retorna un diccionario con la información o None si no existe.
    """
    try:
        if os.path.exists(GLOBAL_BLACKLIST_FILE):
            with open(GLOBAL_BLACKLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Buscar en la estructura de datos por ID
                blacklist_data = data.get("blacklist_data", {})
                if str(user_id) in blacklist_data:
                    return blacklist_data[str(user_id)]
                # Formato antiguo (solo IDs)
                return None
    except Exception:
        pass
    return None

# Función para agregar a la blacklist con información (mejora opcional)
async def agregar_blacklist_global(user_id: int, staff_id: int, staff_name: str, razon: str = "No especificada"):
    """
    Agrega un usuario a la blacklist global con información de quién y por qué.
    """
    global global_blacklist
    
    # Cargar datos existentes
    blacklist_data = {}
    if os.path.exists(GLOBAL_BLACKLIST_FILE):
        try:
            with open(GLOBAL_BLACKLIST_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                blacklist_data = data.get("blacklist_data", {})
        except Exception:
            pass
    
    # Añadir información del usuario
    blacklist_data[str(user_id)] = {
        "staff": staff_name,
        "staff_id": staff_id,
        "razon": razon,
        "fecha": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M:%S"),
        "timestamp": datetime.now(timezone.utc).timestamp()
    }
    
    # Guardar
    try:
        with open(GLOBAL_BLACKLIST_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "ids": list(global_blacklist | {user_id}),
                "blacklist_data": blacklist_data
            }, f, indent=2, ensure_ascii=False)
        global_blacklist.add(user_id)
        return True
    except Exception as e:
        print(f"Error al agregar a blacklist: {e}")
        return False 

# ── 2. ANTI-BOTS EXTERNOS ────────────────────────────────

def cargar_bots_permitidos():
    """Carga las whitelists desde archivo local (fallback)"""
    global bots_permitidos
    if os.path.exists(BOTS_PERMITIDOS_FILE):
        try:
            with open(BOTS_PERMITIDOS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                bots_permitidos = {}
                for guild_id, bots_lista in data.items():
                    bots_permitidos[int(guild_id)] = set(bots_lista)
                print(f"  ✅ Whitelists de bots cargadas local: {len(bots_permitidos)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando bots permitidos: {e}")
    else:
        bots_permitidos = {}
        print("  📝 Sin bots_permitidos.json - creando nuevo")

def guardar_bots_permitidos():
    """Guarda las whitelists en archivo local (fallback)"""
    try:
        data = {}
        for guild_id, bots_set in bots_permitidos.items():
            data[str(guild_id)] = list(bots_set)
        with open(BOTS_PERMITIDOS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando bots permitidos local: {e}")

async def guardar_bots_permitidos_supabase(guild_id: int):
    """Guarda la whitelist de bots de un servidor específico en Supabase"""
    if not use_supabase:
        return guardar_bots_permitidos()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        bots_lista = list(bots_permitidos.get(guild_id, set()))
        supabase.table('bots_permitidos_por_servidor').upsert({
            'guild_id': guild_id,
            'bots_ids': bots_lista,
            'updated_at': datetime.now(timezone.utc).isoformat()
        }).execute()
        print(f"  ✅ Whitelist de bots guardada para servidor {guild_id} ({len(bots_lista)} bots)")
    except Exception as e:
        print(f"  ⚠️ Error guardando whitelist de bots: {e}")

async def cargar_todos_bots_permitidos_supabase():
    """Carga todas las whitelists de bots desde Supabase"""
    global bots_permitidos
    
    if not use_supabase:
        return cargar_bots_permitidos()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        response = supabase.table('bots_permitidos_por_servidor').select('*').execute()
        bots_permitidos = {}
        for row in response.data:
            bots_permitidos[row['guild_id']] = set(row.get('bots_ids', []))
        print(f"  ✅ Cargadas whitelists de bots para {len(bots_permitidos)} servidor(es) desde Supabase")
    except Exception as e:
        print(f"  ⚠️ Error cargando whitelists de bots desde Supabase: {e}")
        # Fallback a archivo local
        if use_supabase:
            await cargar_todos_bots_permitidos_supabase()
        else:
            cargar_bots_permitidos()


async def verificar_accion_bot_externo(guild: discord.Guild, entry: discord.AuditLogEntry):
    """
    Analiza una entrada de audit log. Si el responsable es un bot
    externo no permitido, revierte la acción y lo expulsa.
    """
    cfg = get_guild_cfg(guild.id)
    if not cfg["anti_bots_externos"]:
        return

    responsable = entry.user
    if responsable is None:
        return
    if not responsable.bot:
        return
    if responsable.id == bot.user.id:
        return
    # El bot está en la whitelist de bots
    from nexus_control_center import exempt
    if exempt(guild.get_member(responsable.id) or responsable,cfg) or allowed_bot(cfg,bots_permitidos,guild.id,responsable.id) or not bot_blocked(cfg,responsable):
        return
    # Es un owner (por si acaso)
    if es_owner(responsable.id):
        return

    if (datetime.now(timezone.utc)-entry.created_at).total_seconds()>20: return
    if cfg.get('anti_bots_action')=='alert':
        await log_guild(bot,guild,'AntiBots · Actividad detectada',f'Bot: {responsable.id} · Acción: {entry.action}',color=0xF4B860)
        return
    accion = entry.action
    descripcion_accion = str(accion).replace("AuditLogAction.", "")

    # Avoid destructive rollback from stale or unrelated audit events.
    if (datetime.now(timezone.utc)-entry.created_at).total_seconds()>20: return
    bot_member=guild.get_member(responsable.id)
    kicked=False
    if bot_member and guild.me and guild.me.guild_permissions.kick_members and guild.me.top_role>bot_member.top_role:
        try:
            await bot_member.kick(reason=f'AntiBots: {descripcion_accion}'); kicked=True
        except discord.HTTPException: pass
    await log_guild(bot,guild,'AntiBots · Actividad administrativa',f'**Bot:** {responsable.id}\n**Acción:** {descripcion_accion}\n**Resultado:** '+('Expulsado' if kicked else 'Detectado; no expulsado'),color=0xB93346,miembro=bot_member)


# ── 3. ANTI-ALTS MEJORADO — acción automática ────────────

async def procesar_anti_alt(member: discord.Member):
    """
    Evalúa el riesgo de alt y toma acción automática si supera el umbral.
    """
    guild = member.guild
    cfg   = get_guild_cfg(guild.id)
    if not cfg["anti_alts"] or member.bot or member.id==guild.owner_id or member.guild_permissions.administrator or es_exento(member.id,member):
        return

    from nexus_antialts import assess,quarantine
    tier,age=assess(member,cfg,0)
    if tier=='normal': return False
    labels={'low':'Bajo','medium':'Medio','high':'Alto','critical':'Crítico'}
    reason=f"Riesgo {labels[tier]} · antigüedad {int(age//60)} minutos · " + ('ID confirmado por staff' if tier=='critical' else 'patrón revisado por staff' if tier=='high' else 'señales preventivas; no prueba de evasión')
    action='Registro preventivo'; blocked=False
    try:
        if tier=='medium' and cfg.get('captcha'):
            if await quarantine(member,cfg):action='Cuarentena · completar verificación'
            else:action='Solo registro · configura rol y canal de verificación seguros'
        elif tier in ('high','critical'):
            me=guild.me
            if me and me.top_role>member.top_role and (me.guild_permissions.ban_members if tier=='critical' else me.guild_permissions.kick_members):
                from nexus_event_studio import decorate
                e=discord.Embed(title='NexusGuard · Seguridad',description=f'{guild.name}: {reason}. Contacta al staff para solicitar revisión.',color=0xB93346);decorate(e,bot,guild,'notice_alts')
                try:await member.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:pass
                if tier=='critical':await guild.ban(member,reason=reason,delete_message_seconds=86400);action='Baneado · mensajes últimas 24 h'
                else:await member.kick(reason=reason);action='Expulsado'
                blocked=True
            else:action='Solo registro · permisos o jerarquía insuficientes'
    except Exception as exc:
        action='Acción no confirmada · '+type(exc).__name__
    rows=alts_detectados.setdefault(guild.id,[])
    rows.append(dict(member_id=member.id,member_name=str(member),puntos={'low':20,'medium':45,'high':75,'critical':100}[tier],nivel=labels[tier],razones=[reason,action],ts=datetime.now(timezone.utc).isoformat()));del rows[:-500]
    await log_guild(bot,guild,'AntiAlts · '+labels[tier],f'Usuario: {member.id}\n{reason}\nResultado: {action}',color=0xB93346 if blocked else 0xF4B860,miembro=member)
    return blocked

# ── 4. ANTI-SCAM ─────────────────────────────────────────

def analizar_scam(contenido: str) -> dict:
    """
    Analiza un mensaje y retorna si es scam + qué patrones coincidieron.
    """
    from nexus_v142_security import text_risk
    return text_risk(contenido)

async def manejar_scam(message: discord.Message, resultado_scam: dict):
    """Toma la acción correspondiente sobre un mensaje de scam."""
    from nexus_v142_guard import effective_scam_action, scam_timeout_hours
    cfg = get_guild_cfg(message.guild.id)
    accion = effective_scam_action(cfg,resultado_scam)
    horas = scam_timeout_hours(cfg)
    autor = message.author
    guild = message.guild
    if autor.bot or autor.id==guild.owner_id or autor.guild_permissions.administrator:return
    from nexus_ui import banner
    from datetime import timedelta
    try:
        await message.delete();result='Mensaje eliminado'
    except discord.NotFound:result='Mensaje ya eliminado'
    except discord.HTTPException:result='No se pudo eliminar el mensaje'
    try:
        if accion=='warn':
            record_guild_warn(guild,autor.id,{'razon':'Anti-Scam / phishing','fecha':datetime.now(timezone.utc).isoformat()});result+=' · Advertencia registrada'
        elif accion=='mute':
            if not guild.me or autor.top_role>=guild.me.top_role:
                result+=' · Timeout no aplicado: jerarquía de roles del bot'
            elif not guild.me.guild_permissions.moderate_members:
                result+=' · Timeout no aplicado: falta el permiso Moderar miembros'
            else:
                until=datetime.now(timezone.utc)+timedelta(hours=horas)
                previous=getattr(autor,'timed_out_until',None)
                if previous is not None and previous>=until:
                    result+=f' · Timeout previo de al menos {horas} h conservado'
                else:
                    await autor.timeout(until,reason=f'NexusGuard: AntiScam ({horas} h)');result+=f' · Timeout {horas} h'
        elif accion in ('kick','ban'):
            if not guild.me or autor.top_role>=guild.me.top_role:result+=' · Sanción no aplicada: jerarquía de roles del bot'
            elif accion=='kick':await autor.kick(reason='NexusGuard: posible estafa o phishing');result+=' · Expulsado'
            else:await guild.ban(autor,reason='NexusGuard: posible estafa o phishing',delete_message_seconds=0);result+=' · Baneado'
    except discord.HTTPException as exc:
        result+=f' · Sanción rechazada por Discord (HTTP {exc.status})'
    print(f'[AntiScam] guild={guild.id} user={autor.id} accion={accion} resultado={result}')
    titulo='✦ Dominio bloqueado' if resultado_scam.get('suffix_only') else '✦ Scam detectado'
    detalle='El dominio coincide con una regla configurada por el servidor; no implica fraude confirmado.' if resultado_scam.get('suffix_only') else 'El sistema detectó señales de posible estafa o phishing.'
    e=discord.Embed(title=titulo,description=f'{detalle} Servidor: **{guild.name}**.\n\n**Resultado:** {result}\nSi consideras que fue un error, solicita revisión al staff.',color=0xB93346);e.set_footer(text='NexusGuard · Threat Detection')
    from nexus_event_studio import decorate
    decorate(e,bot,guild,'notice_scam')
    for dest in (autor,message.channel):
        opts={}
        try:
            opts=banner(e,'scam_v142')
            await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**({'delete_after':10} if dest is message.channel else {}),**opts)
        except (discord.HTTPException,OSError):
            e.set_image(url=None)
            try:await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none(),**({'delete_after':10} if dest is message.channel else {}))
            except discord.HTTPException:pass
        finally:
            if 'file' in opts:opts['file'].close()
    await log_guild(bot,guild,'Anti-Scam / phishing',f'Usuario: {autor.id} · Canal: {message.channel.id} · {result}',color=0xB93346,miembro=autor)

# ============================================================
#              FUNCIONES DE ACCIÓN
# ============================================================

# ── Cooldown para logs de mute (evitar spam) ────────────────
from collections import deque

mute_log_cooldown = defaultdict(lambda: {"last_log": 0, "count": 0})
mantenimiento_activo = False
MUTE_LOG_COOLDOWN_SECONDS = 30  # Máximo 1 log cada 30 segundos por usuario
MUTE_LOG_MAX_PER_HOUR = 5       # Máximo 5 logs de mute por hora por usuario

# ============================================================
#         PERSISTENCIA DEL ESTADO DE MANTENIMIENTO
# ============================================================

MANTENIMIENTO_FILE = "mantenimiento_state.json"

def cargar_estado_mantenimiento():
    """Carga el estado de mantenimiento desde archivo"""
    global mantenimiento_activo
    if os.path.exists(MANTENIMIENTO_FILE):
        try:
            with open(MANTENIMIENTO_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                mantenimiento_activo = data.get("activo", False)
                print(f"  ✅ Estado de mantenimiento cargado: {'ACTIVO' if mantenimiento_activo else 'INACTIVO'}")
        except Exception as e:
            print(f"  ⚠️ Error cargando estado de mantenimiento: {e}")
    else:
        mantenimiento_activo = False
        print("  📝 Sin mantenimiento_state.json — estado: INACTIVO")

def guardar_estado_mantenimiento():
    """Guarda el estado de mantenimiento en archivo"""
    try:
        with open(MANTENIMIENTO_FILE, "w", encoding="utf-8") as f:
            json.dump({"activo": mantenimiento_activo}, f, indent=2)
        print(f"  💾 Estado de mantenimiento guardado: {'ACTIVO' if mantenimiento_activo else 'INACTIVO'}")
    except Exception as e:
        print(f"  ⚠️ Error guardando estado de mantenimiento: {e}")

async def aplicar_mute(member: discord.Member, minutos: int, razon: str):
    """
    Aplica mute a un miembro con protección anti-spam de logs.
    """
    # ⚠️ CRÍTICO: NUNCA mutear bots
    if member.bot:
        print(f"[MUTE] Intentando mutear bot {member.name} - IGNORADO")
        return
    
    if es_owner(member.id):
        return
    
    muted_role = await obtener_o_crear_muted_role(member.guild)
    
    # Verificar si ya está muteado
    if muted_role in member.roles:
        return
    
    # ──────────────────────────────────────────────────────────
    # CONTROL DE SPAM DE LOGS: evitar logs repetitivos
    # ──────────────────────────────────────────────────────────
    ahora = datetime.now(timezone.utc).timestamp()
    user_log_data = mute_log_cooldown[(member.guild.id,member.id)]
    
    # Resetear contador si pasó más de 1 hora
    if user_log_data["last_log"] > 0 and (ahora - user_log_data["last_log"]) > 3600:
        user_log_data["count"] = 0
    
    # Verificar si excedió el límite de logs por hora
    if user_log_data["count"] >= MUTE_LOG_MAX_PER_HOUR:
        print(f"[MUTE] {member.name} excedió límite de logs ({MUTE_LOG_MAX_PER_HOUR}/hora) - Log omitido")
        # Aún así aplicar el mute, pero sin log
        try:
            await member.add_roles(muted_role, reason=razon)
            asyncio.create_task(_mute_timeout(member, muted_role, minutos))
        except Exception as e:
            print(f"[MUTE] Error aplicando mute (sin log): {e}")
        return
    
    # Verificar cooldown entre logs
    if user_log_data["last_log"] > 0 and (ahora - user_log_data["last_log"]) < MUTE_LOG_COOLDOWN_SECONDS:
        print(f"[MUTE] Cooldown de logs activo para {member.name} - Log omitido")
        try:
            await member.add_roles(muted_role, reason=razon)
            asyncio.create_task(_mute_timeout(member, muted_role, minutos))
        except Exception as e:
            print(f"[MUTE] Error aplicando mute (cooldown): {e}")
        return
    
    # ──────────────────────────────────────────────────────────
    # APLICAR MUTE NORMAL CON LOG
    # ──────────────────────────────────────────────────────────
    try:
        await member.add_roles(muted_role, reason=razon)
        print(f"[MUTE] ✅ {member.name} muteado por {minutos}min - Razón: {razon}")
        
        # Actualizar tracker de logs
        user_log_data["last_log"] = ahora
        user_log_data["count"] += 1
        
        # Loggear (ahora sí, con cooldown respetado)
        await log_guild(bot, member.guild, "🔇 Mute aplicado",
                        f"**{member}** silenciado por **{minutos} min**\nRazón: {razon}",
                        color=0xe67e22, miembro=member)
        
        # Usar asyncio.create_task con manejo de errores silencioso
        asyncio.create_task(_mute_timeout(member, muted_role, minutos))
        
    except Exception as e:
        print(f"[MUTE] ❌ Error muteando a {member.name}: {e}")

async def _mute_timeout(member: discord.Member, muted_role: discord.Role, minutos: int):
    """
    Función interna para remover el mute después del tiempo.
    """
    await asyncio.sleep(minutos * 60)
    try:
        if muted_role in member.roles:
            await member.remove_roles(muted_role, reason="Mute expirado")
            print(f"[MUTE] ⏰ {member.name} desmuteado automáticamente después de {minutos}min")
    except Exception as e:
        print(f"[MUTE] Error removiendo mute de {member.name}: {e}")

async def accion_cuenta_nueva(member: discord.Member, edad: int):
    """
    Acción automática para cuentas nuevas.
    """
    razon = f"Cuenta con solo {edad} día(s) (mínimo: {config.CUENTA_DIAS_MIN})"
    
    if config.CUENTA_ACCION == "ban":
        try:
            from nexus_event_studio import decorate
            e=embed_err("Baneado", f"Tu cuenta es demasiado nueva.\n{razon}");decorate(e,bot,member.guild,'notice_alts')
            await member.send(embed=e)
        except Exception:
            pass
        try:
            await member.ban(reason=razon, delete_message_days=0)
            await log_guild(bot, member.guild, "🔨 Ban automático — cuenta nueva",
                            f"**{member}** baneado.\n{razon}", color=0xe74c3c, miembro=member)
        except Exception as e:
            print(f"[ACCION] Error baneando cuenta nueva {member.name}: {e}")
            
    elif config.CUENTA_ACCION == "kick":
        try:
            from nexus_event_studio import decorate
            e=embed_err("Expulsado",f"Tu cuenta es demasiado nueva.\n{razon}\nVolvé en {config.CUENTA_DIAS_MIN - edad} día(s).");decorate(e,bot,member.guild,'notice_alts')
            await member.send(embed=e)
        except Exception:
            pass
        try:
            await member.kick(reason=razon)
            await log_guild(bot, member.guild, "👢 Kick automático — cuenta nueva",
                            f"**{member}** expulsado.\n{razon}", color=0xe67e22, miembro=member)
        except Exception as e:
            print(f"[ACCION] Error expulsando cuenta nueva {member.name}: {e}")
            
    else:
        # Solo loguear, no tomar acción
        await log_guild(bot, member.guild, "⚠️ Cuenta nueva detectada",
                        f"**{member}** se unió con **{edad} día(s)**.\n{razon}", 
                        color=0xf39c12, miembro=member)

# ============================================================
#                    ANTI-NUKE
# ============================================================

# AntiNuke is handled by nexus_defense using authoritative audit events.

# ============================================================
#         CONFIGURACIÓN DE TICKETS (PERSISTENCIA)
# ============================================================

TICKET_CONFIG_FILE = "ticket_config.json"

def cargar_ticket_config():
    """Carga la configuración de tickets desde archivo"""
    global ticket_config
    if os.path.exists(TICKET_CONFIG_FILE):
        try:
            with open(TICKET_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                ticket_config = {int(k): v for k, v in data.items()}
                print(f"  ✅ Cargada configuración de tickets para {len(ticket_config)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando ticket_config.json: {e}")
    else:
        print("  📝 Sin ticket_config.json - se creará al guardar")

# ============================================================
#                        EVENTOS
# ============================================================

async def sync_nexus_commands(guild=None):
    """Global sync plus optional immediate development-server sync."""
    from nexus_owner_scope import prepare,prepare_guild,resolve_owner_guild,private_guilds
    prepare(bot)
    results = []
    errors = []
    owner_guild=resolve_owner_guild(bot)
    if owner_guild is None:print("  ⚠️ NEXUS_OWNER_GUILD_ID no válido o no hay servidor propio; comandos privados no publicados.")
    else:print(f"  🔐 Comandos privados: servidor {owner_guild.id}")
    targets={g.id:g for g in [guild,*private_guilds(bot)] if g is not None}
    private_ids={g.id for g in private_guilds(bot)}
    scopes = [None] + list(targets.values())
    for target in scopes:
        label = f"servidor {target.id}" if target else "global"
        try:
            if target is not None:
                prepare_guild(bot,target)
            synced = await bot.tree.sync(guild=target)
            ia = next((cmd for cmd in synced if cmd.name == "ia"), None)
            names = [option.name for option in getattr(ia, "options", [])] if ia else []
            expected = {"preguntar", "estado", "limpiar", "configurar"}
            if target is not None and target.id in private_ids:expected.add("proveedor")
            if not expected.issubset(names):
                errors.append(f"{label}: Discord no confirmó todos los subcomandos de /ia")
            integrations = next((cmd for cmd in synced if cmd.name == "integraciones"), None)
            platforms = [option.name for option in getattr(integrations, "options", [])] if integrations else []
            if not {"spotify","instagram","tiktok","roblox","github","minecraft","youtube","discord"}.issubset(platforms):
                errors.append(f"{label}: Discord no confirmó todos los subcomandos de /integraciones")
            results.append(f"{label}: {len(synced)} comandos raíz | /ia: {', '.join(names) or 'NO registrado'} | /integraciones: {', '.join(platforms) or 'NO registrado'}")
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__} (HTTP {getattr(exc, 'status', '?')}, código {getattr(exc, 'code', '?')})")
    if not getattr(bot,'nexus_owner_cleanup_done',False):
        from nexus_owner_scope import owner_only
        def restricted_remote(cmd,prefix=''):
            path=(prefix+' '+cmd.name).strip()
            return owner_only(path) or (cmd.name=='nivelset' and bool(prefix)) or any(restricted_remote(x,path) for x in getattr(cmd,'options',[]) if getattr(x,'type',None) in (discord.AppCommandOptionType.subcommand,discord.AppCommandOptionType.subcommand_group))
        cleanup_ok=True
        for g in bot.guilds:
            if g.id in targets:continue
            try:
                existing=await bot.tree.fetch_commands(guild=g)
                if any(restricted_remote(c) for c in existing):
                    prepare_guild(bot,g);await bot.tree.sync(guild=g)
                await asyncio.sleep(.6)
            except Exception as exc:
                cleanup_ok=False;errors.append(f"Limpieza de comandos servidor {g.id}: {type(exc).__name__}")
        bot.nexus_owner_cleanup_done=cleanup_ok
    for line in results: print(f"  ✅ Sync {line}")
    for line in errors: print(f"  ⚠️ Sync {line}")
    bot.nexus_sync_status = "\n".join(results + errors)
    return results, errors


@bot.event
async def on_ready():
    global use_supabase
    from nexus_announcements import ensure_promotion_worker, wake_worker
    ensure_promotion_worker(bot)
    if getattr(bot, "nexus_initialized", False):
        if not status_loop.is_running():
            status_loop.start()
        if not premium_expiry_reminders.is_running():
            premium_expiry_reminders.start()
        return
    
    print("=" * 60)
    print(f"  🛡️  NEXUS GUARD ACTIVADO")
    print(f"  Bot    : {bot.user} ({bot.user.id})")
    print(f"  Servers: {len(bot.guilds)}")
    print(f"  Owners : {config.OWNER_IDS}")
    print(f"  Comandos: slash / | Prefijo antiguo: {config.LEGACY_PREFIX}")
    ai = bot.nexus_ai
    print(f"  IA (predeterminada antes de restaurar): {ai.primary}")
    print(f"  IA slash: /ia ({len(bot.tree.get_command('ia').commands)} subcomandos locales) | Message Content Intent: {bot.intents.message_content}")
    print("=" * 60)
    
    # ── Crear carpetas necesarias ─────────────────────────────
    for folder in ["logs", "transcripts"]:
        if not os.path.exists(folder):
            os.makedirs(folder)
            print(f"  📁 Carpeta '{folder}' creada")
    try:
        from nexus_font_setup import main as install_nexus_fonts
        await asyncio.to_thread(install_nexus_fonts)
    except Exception as exc:
        print(f"  ⚠️ Fuentes Unicode opcionales no disponibles: {type(exc).__name__}")

    
    # Restore the complete cloud state before any loaders or command handlers run.
    try:
        bot.storage = Store.from_env()
        restored = await asyncio.to_thread(bot.storage.restore)
        ai.load_global_provider()
        print(f"  🤖 Motor IA global restaurado: {ai.selected()} | {'configurado' if ai.enabled and ai.candidates() else 'desactivado o sin clave'}")
        print(f"  ✅ Supabase operativo: {restored} documentos recuperados" if bot.storage.enabled else "  ⚠️ Persistencia solo local")
    except Exception as e:
        print(f"  ❌ Inicio detenido: {e}")
        await bot.close()
        return
    use_supabase = False  # legacy tables are not used by this release
    cargar_admins()
    cargar_logs_config()
    cargar_whitelist()
    cargar_permisos_backup()
    cargar_blacklist_global()
    cargar_bots_permitidos()
    cargar_estado_mantenimiento()
    cargar_alianzas()
    cargar_perfiles()
    cargar_ticket_config()
    cargar_guild_configs()
    # Migrate legacy per-guild whitelist once; subsequent removals in the dashboard win.
    for gid in set(guild_configs)|set(bots_permitidos):
        if not isinstance(gid,int): continue
        cfg=get_guild_cfg(gid)
        if cfg.get('anti_bots_allowlist') is None:
            cfg['anti_bots_allowlist']=sorted(str(x) for x in bots_permitidos.get(gid,set()))
    guardar_guild_configs()
    cargar_datos()
    cargar_custom_embeds()
    cargar_vip_servers()
    cargar_anuncios_config()
    cargar_reputacion()
    cargar_sugerencias()
    cargar_trust()
    cargar_idiomas()
    cargar_runtime_nexus()
    bot.storage_checkpoint = persist_nexus
    # Commerce is restored and guild announcement settings are loaded.
    # Do not make promotion delivery wait for slash sync or unrelated loops.
    bot.nexus_promotion_ready = True
    wake_worker(bot)
    if not await persist_nexus():
        print("  ⚠️ El respaldo local está disponible; se reintentará la sincronización.")

    # ── Mostrar logs cargados ─────────────────────────────────
    print(f"  📋 Logs cargados: {len(log_channel_by_guild)} servidor(es)")
    for gid, cid in list(log_channel_by_guild.items())[:5]:
        guild = bot.get_guild(gid)
        print(f"    → {guild.name if guild else gid}: <#{cid}>")
    if len(log_channel_by_guild) > 5:
        print(f"    → ... y {len(log_channel_by_guild) - 5} más")
    
    # ── Agregar módulos ───────────────────────────────────────
    try:
        if bot.get_cog("Music") is None:
            await bot.add_cog(Music(bot))
        print("  ✅ Módulo de música cargado")
    except Exception as e:
        print(f"  ⚠️ Error cargando música: {e}")
    
    # ── Sincronizar slash commands ───────────────────────────
    try:
        await bot.load_brand_emojis()
    except Exception as exc:
        print(f"  ⚠️ Emojis no disponibles: {type(exc).__name__}")
    try:
        sync_id = os.getenv("NEXUS_SYNC_GUILD_ID", "").strip()
        target = bot.get_guild(int(sync_id)) if sync_id.isdigit() else None
        if sync_id and target is None:
            print("  ⚠️ NEXUS_SYNC_GUILD_ID no corresponde a un servidor conectado; sincronizando globalmente.")
        await sync_nexus_commands(target)
    except Exception as e:
        print(f"  ⚠️ Error al sincronizar slash commands: {e}")
    
    # La presencia se publica inmediatamente en la primera iteración de status_loop.

    # ── Iniciar loops (CORREGIDO) ─────────────────────────────
    # ✅ Los loops ya son tareas, solo hay que iniciarlos directamente
    if not status_loop.is_running(): status_loop.start()
    if not auto_messages_loop.is_running(): auto_messages_loop.start()
    if not giveaways_loop.is_running(): giveaways_loop.start()
    if not auto_backup_loop.is_running(): auto_backup_loop.start()
    if not auto_save_loop.is_running(): auto_save_loop.start()
    if not limpiar_caches.is_running(): limpiar_caches.start()
    
    from nexus_verification_panel import VerificationService, Panel
    if not hasattr(bot,"verification_service"):
        bot.verification_service=VerificationService(bot,get_guild_cfg,guardar_guild_configs,legacy_pending=captcha_pendiente)
        bot.add_view(Panel(bot.verification_service))
    bot.nexus_initialized = True
    if not premium_expiry_reminders.is_running():
        premium_expiry_reminders.start()
    from nexus_community_plus import games_worker
    if not getattr(bot,'nexus_games_task',None) or bot.nexus_games_task.done():bot.nexus_games_task=asyncio.create_task(games_worker(bot))
    from nexus_announcements import provision_notice_channels
    asyncio.create_task(provision_notice_channels(bot))
    wake_worker(bot)
    if not premium_role_cleanup.is_running(): premium_role_cleanup.start()
    print("  ✅ Todos los loops iniciados")
    print("=" * 60)


@tasks.loop(minutes=ROTATION_MINUTES)
async def status_loop():
    if bot.is_closed():
        status_loop.stop()
        return
    if not bot.is_ready():
        return
    try:
        await rotate_presence(bot, status_loop.current_loop, os.getenv("NEXUS_STREAM_URL", ""))
        from nexus_owner_voice import refresh as refresh_owner_voice_channels
        await refresh_owner_voice_channels(bot)
    except Exception as exc:
        # A rejected presence must not interrupt security or other workers.
        print(f"  ⚠️ Presencia NexusGuard: {type(exc).__name__}; se reintentará en el siguiente ciclo.")


@status_loop.before_loop
async def before_status_loop():
    await bot.wait_until_ready()

# ============================================================
#   NUEVA SECCIÓN: ACCESOS DIRECTOS A COMANDOS (debajo del estado)
# ============================================================

from discord.ui import Select, View

class ComandoSelect(Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="/ban", description="Banea a un usuario del servidor", emoji="🔨"),
            discord.SelectOption(label="/kick", description="Expulsa a un usuario del servidor", emoji="👢"),
            discord.SelectOption(label="/warn", description="Advierte a un usuario", emoji="⚠️"),
            discord.SelectOption(label="/timeout", description="Aplica timeout a un usuario", emoji="⏰"),
            discord.SelectOption(label="/mute", description="Silencia a un usuario", emoji="🔇"),
            discord.SelectOption(label="/unmute", description="Quita el mute a un usuario", emoji="🔊"),
            discord.SelectOption(label="/purge", description="Limpia mensajes del canal", emoji="🧹"),
            discord.SelectOption(label="/scan", description="Escanea usuarios en busca de alts", emoji="🔍"),
            discord.SelectOption(label="/estado", description="Muestra el estado del bot", emoji="📊"),
        ]
        super().__init__(placeholder="🔽 Selecciona un comando...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        comando = self.values[0]
        # Enviar el comando como si el usuario lo escribiera (autocompletado)
        await interaction.response.send_message(f"📝 Escribe: `{comando}`\n\nSugerencia de uso:\n{_obtener_ayuda_comando(comando)}", ephemeral=True)

def _obtener_ayuda_comando(comando: str) -> str:
    ayudas = {
        "/ban": "`/ban miembro: @usuario razón: texto`",
        "/kick": "`/kick miembro: @usuario razón: texto`",
        "/warn": "`/warn miembro: @usuario razón: texto`",
        "/timeout": "`/timeout miembro: @usuario minutos: 10 razón: texto`",
        "/mute": "`/mute @usuario 10 razón`",
        "/unmute": "`/unmute @usuario`",
        "/purge": "`/purge 50` (elimina 50 mensajes)",
        "/scan": "`/scan @usuario` o `/scan` (escanea todo el servidor)",
        "/estado": "`/estado` o `/estado`",
    }
    return ayudas.get(comando, "Usa el comando con los argumentos necesarios.")

class ComandoView(View):
    def __init__(self):
        super().__init__(timeout=None)  # timeout=None = permanente
        self.add_item(ComandoSelect())

@bot.hybrid_command(name="comandos_menu")
@solo_owners()
async def cmd_comandos_menu(ctx):
    """Muestra un menú desplegable con todos los comandos de moderación"""
    embed = NexusEmbed(
        title="🛡️ **ACCESOS DIRECTOS - NEXUS GUARD**",
        description=(
            "Selecciona un comando del menú desplegable para ver cómo usarlo.\n\n"
            "**Comandos disponibles:**\n"
            "🔨 `/ban` - Banea usuarios\n"
            "👢 `/kick` - Expulsa usuarios\n"
            "⚠️ `/warn` - Advierte usuarios\n"
            "⏰ `/timeout` - Timeout temporal\n"
            "🔇 `/mute` - Silencia usuarios\n"
            "🔊 `/unmute` - Quita silencio\n"
            "🧹 `/purge` - Limpia mensajes\n"
            "🔍 `/scan` - Escanea alts\n"
            "📊 `/estado` - Estado del bot"
        ),
        color=0x5865F2
    )
    embed.set_footer(text="NEXUS GUARD • Selecciona un comando del menú")
    await ctx.send(embed=embed, view=ComandoView())

@bot.hybrid_command(name="comandos_embed")
@solo_owners()
async def cmd_comandos_embed(ctx):
    """Muestra un embed con botones de comandos (alternativa visual)"""
    from discord.ui import Button
    
    class BotonesComandos(View):
        def __init__(self):
            super().__init__(timeout=None)
            
            # Fila 1
            self.add_item(Button(label="/ban", style=discord.ButtonStyle.danger, custom_id="btn_ban"))
            self.add_item(Button(label="/kick", style=discord.ButtonStyle.danger, custom_id="btn_kick"))
            self.add_item(Button(label="/warn", style=discord.ButtonStyle.warning, custom_id="btn_warn"))
            
            # Fila 2
            self.add_item(Button(label="/timeout", style=discord.ButtonStyle.secondary, custom_id="btn_timeout"))
            self.add_item(Button(label="/mute", style=discord.ButtonStyle.secondary, custom_id="btn_mute"))
            self.add_item(Button(label="/unmute", style=discord.ButtonStyle.success, custom_id="btn_unmute"))
            
            # Fila 3
            self.add_item(Button(label="/purge", style=discord.ButtonStyle.primary, custom_id="btn_clear"))
            self.add_item(Button(label="/scan", style=discord.ButtonStyle.primary, custom_id="btn_scan"))
            self.add_item(Button(label="/estado", style=discord.ButtonStyle.success, custom_id="btn_estado"))
        
        async def interaction_check(self, interaction: discord.Interaction) -> bool:
            comando = interaction.data.get("custom_id", "").replace("btn_", "/")
            await interaction.response.send_message(
                f"📝 **Comando seleccionado:** `{comando}`\n\n"
                f"✏️ Escribe `{comando}` para usarlo directamente.\n"
                f"💡 También puedes usar `!{comando.replace('/', '')}` como alternativa.",
                ephemeral=True
            )
            return True
    
    embed = NexusEmbed(
        title="🛡️ **PANEL DE COMANDOS**",
        description=(
            "**Haz clic en cualquier botón para obtener ayuda del comando**\n\n"
            "┌─────────────────────────────────────┐\n"
            "│  🔨 /ban      👢 /kick     ⚠️ /warn  │\n"
            "│  ⏰ /timeout  🔇 /mute     🔊 /unmute │\n"
            "│  🧹 /purge    🔍 /scan     📊 /estado │\n"
            "└─────────────────────────────────────┘"
        ),
        color=0x5865F2
    )
    embed.add_field(
        name="📌 Acceso rápido",
        value="Los comandos slash (`/comando`) son los recomendados.\nLos comandos se ejecutan desde el selector `/`.",
        inline=False
    )
    embed.set_footer(text="NEXUS GUARD • Moderación avanzada")
    await ctx.send(embed=embed, view=BotonesComandos())

# ============================================================
#         CHECK GLOBAL DE MANTENIMIENTO (OPTIMIZADO)
# ============================================================

@bot.check
async def check_mantenimiento(ctx):
    from nexus_owner_scope import owner_only
    if ctx.command:
        path=getattr(getattr(ctx.command,'app_command',None),'qualified_name',ctx.command.name)
        if owner_only(path):
            if ctx.author.id not in config.OWNER_IDS:raise commands.CheckFailure('Solo el propietario global del bot.')
            return True
    set_style_context(bot, ctx.guild)
    if ctx.command and ctx.guild and not ctx.interaction:
        from nexus_v14 import disabled
        if disabled(bot,ctx.guild,getattr(getattr(ctx.command,'app_command',None),'qualified_name',ctx.command.name)):
            from nexus_v14 import notice
            await notice(ctx,'Comando desactivado','Este comando no está disponible en el servidor.' + (' Actívalo desde el dashboard.' if staff_allowed(ctx.author,ctx.guild) else ''),'command_off_v142');return False
    if ctx.command and not ctx.interaction and ctx.command.name in {"captcha","fix_captcha","fix_captcha_role","test_captcha","setrolverificacion","backup","snapshots","restaurar_snapshot","setalianza","removealianza","antiraid","antiraid-auto","antinuke","antilinks","antilinks_add","antilinks_remove","antilinks_list","antiinvite","ticket","setticket"}:
        await ctx.send("Usa el comando slash o el dashboard: https://www.nexusforms.lat/dashboard")
        return False
    if ctx.command and not ctx.interaction:
        from nexus_premium import REQUIRED, embed, plan_for
        path=getattr(getattr(ctx.command,'app_command',None),'qualified_name',ctx.command.name)
        if path in REQUIRED and not bot.premium.check(ctx.author.id,path,getattr(ctx.guild,'id',None),claim=True):
            e=embed('Acceso Premium',f'Requiere {plan_for(path)}. https://www.nexusforms.lat/premium')
            opts=auto_banner(e,ctx.guild,kind='premium',channel=ctx.channel)
            try: await ctx.send(embed=e,**opts)
            finally:
                if 'file' in opts: opts['file'].close()
            return False
    if ctx.command and private_info(ctx.command.name):
        if not staff_allowed(ctx.author,ctx.guild):
            raise commands.CheckFailure('Información exclusiva de administradores y propietarios.')
        if not ctx.interaction:
            await ctx.send('Utiliza el comando slash para recibir la información en privado.',delete_after=10)
            return False
    if ctx.command and (ctx.command.name in GLOBAL_ONLY or global_data(ctx.command.name)) and ctx.author.id not in config.OWNER_IDS:
        raise commands.CheckFailure("Solo el propietario global del bot puede usar esta función.")
    if not mantenimiento_activo:
        return True

    if es_owner(ctx.author.id):
        return True

    embed = NexusEmbed(
        title="🔧 Bot en Mantenimiento",
        description=(
            "```yaml\n"
            "⚙️  NEXUS GUARD está en mantenimiento\n"
            "    Todos los comandos están desactivados.\n"
            "    Vuelve en unos minutos.\n"
            "```"
        ),
        color=0xf39c12,
        timestamp=datetime.now(timezone.utc)
    )

    embed.set_footer(
        text="Solo los owners pueden usar comandos durante el mantenimiento."
    )

    await ctx.send(embed=embed)
    return False


# ============================================================
#                         ON MESSAGE (OPTIMIZADO)
# ============================================================

@bot.event
async def on_message(message: discord.Message):
    if not getattr(bot,"nexus_initialized",False): return

    # ========================================================
    #  IGNORAR WEBHOOKS Y BOTS (MÁS RÁPIDO)
    # ========================================================
    if message.author.bot:
        return

    # ========================================================
    #  DMS
    # ========================================================
    if not message.guild:
        if any(get_cached_guild_cfg(g.id).get("anti_massdm") and g.get_member(message.author.id) for g in bot.guilds):await on_private_message(message)
        if config.LEGACY_PREFIX:
            await bot.process_commands(message)
        return

    # ========================================================
    #  VARIABLES CACHEADAS (AGREGADO .get() para seguridad)
    # ========================================================
    guild = message.guild
    author = message.author
    uid = author.id
    gid = guild.id
    contenido = message.content or ""
    ahora = datetime.now(timezone.utc)
    cfg = get_cached_guild_cfg(gid)
    from nexus_community_plus import trace_activity
    if cfg.get('achievements_enabled'):trace_activity(message,'Recibido; no llegó al contador todavía (moderación, verificación o procesamiento).')
    from nexus_v142_guard import protect_message, detect_scam
    if await protect_message(message,cfg,lambda title,body: log_guild(bot,message.guild,title,body,color=0xB93346,miembro=message.author)):return
    from nexus_v12 import enforce as enforce_links
    from nexus_trap import handle_message as trap_message
    if await trap_message(bot, message, cfg, config.OWNER_IDS, log_guild):
        return
    if cfg.get('anti_scam') and not es_exento(uid,author) and not author.guild_permissions.administrator and uid!=guild.owner_id:
        resultado_scam=await detect_scam(message,cfg)
        if resultado_scam['es_scam']:
            await manejar_scam(message,resultado_scam);return
    if await enforce_links(bot,message,cfg,automod_notice,log_guild): return
    from nexus_ai_review import queue_review
    try:
        queue_review(bot,message,cfg,log_guild)
    except Exception as exc:
        print(f'[AI review] guild={gid} error={type(exc).__name__}')

    # ========================================================
    #  ACTUALIZAR TICKETS (OPTIMIZADO - early exit)
    # ========================================================
    if active_tickets_advanced:
        ticket = next(
            (t for t in active_tickets_advanced.values()
             if t.get("channel_id") == message.channel.id and t.get("status") == "open"),
            None
        )
        if ticket:
            ticket["last_activity"] = ahora

    # ========================================================
    #  EMERGENCY MODE (EARLY RETURN)
    # ========================================================
    if cfg["emergency_mode"] and not es_owner(uid):
        try:
            await message.delete()
        except:
            pass
        return

    # ========================================================
    #  LOCKDOWN MODE (EARLY RETURN)
    # ========================================================
    if cfg["lockdown_mode"] and not es_exento(uid,author):
        try:
            await message.delete()
        except:
            pass
        return

    # ========================================================
    #  RATE LIMIT GLOBAL
    # ========================================================
    if not await verificar_rate_limit(message):
        return

    # ========================================================
    #  CAPTCHA (MANTENIDO IGUAL)
    # ========================================================
    if cfg["captcha"] and (gid,uid) in captcha_pendiente and captcha_pendiente[(gid,uid)].get("channel_id")==message.channel.id:
        verified_role=guild.get_role(int(cfg.get("captcha_verified_role") or 0))
        pending_role=guild.get_role(int(cfg.get("captcha_pending_role") or 0))
        if verified_role and verified_role in author.roles and pending_role not in author.roles:
            captcha_pendiente.pop((gid,uid),None);return
        datos = captcha_pendiente[(gid,uid)]
        codigo_usuario = contenido.strip().upper()
        codigo_correcto = datos["codigo"].upper()
        if not re.fullmatch(r"[A-Z0-9]{"+str(len(codigo_correcto))+r"}",codigo_usuario):return
        if cfg.get("raid_mode") or cfg.get("emergency_mode"):return

        if codigo_usuario == codigo_correcto:
            nombre_rol_cfg = cfg.get("rol_verificacion", CAPTCHA_ROL_NOMBRE)
            from nexus_v142_security import verification_role as safe_role
            configured=guild.get_role(int(cfg.get("captcha_verified_role") or 0))
            rol = configured if cfg.get("captcha_verified_role") else discord.utils.get(guild.roles, name=nombre_rol_cfg)
            if cfg.get("captcha_verified_role") and not safe_role(guild,rol):return
            if rol and not safe_role(guild,rol):return
            if not rol:
                try:
                    rol = await guild.create_role(name=nombre_rol_cfg, reason="Rol verificación captcha")
                except:
                    return
            try:
                await author.add_roles(rol, reason="Captcha verificado")
                pending=guild.get_role(int(cfg.get("captcha_pending_role") or 0))
                if safe_role(guild,pending) and pending!=rol:await author.remove_roles(pending,reason="Captcha completado")
            except discord.HTTPException:
                await message.channel.send("No se pudo asignar el rol; contacta con el staff.",delete_after=10);return
            captcha_pendiente.pop((gid,uid),None)
            if datos.get('prompt'):asyncio.create_task(delete_captcha_prompt(datos['prompt'],0))
            from nexus_verification_panel import record_verified
            record_verified(cfg,uid,"legacy_code",guardar_guild_configs)
            try:
                await message.delete()
            except:
                pass
            from nexus_event_studio import decorate
            e=embed_ok("✅ ¡Verificado!", f"{author.mention} ¡Bienvenido/a!");decorate(e,bot,guild,"notice_captcha")
            await message.channel.send(**captcha_message_options(cfg,e), delete_after=10)
            asyncio.create_task(log_guild(bot, guild, "✅ Captcha verificado", f"**{author}** completó el captcha.", color=0x2ecc71, miembro=author))
        else:
            datos["intentos"] += 1
            try:
                await message.delete()
            except:
                pass
            if datos["intentos"] >= 3:
                del captcha_pendiente[(gid,uid)]
                if datos.get('prompt'):asyncio.create_task(delete_captcha_prompt(datos['prompt'],0))
                try:
                    await author.kick(reason="Captcha fallido 3 veces")
                except:
                    pass
                from nexus_event_studio import decorate
                e=embed_warn("👢 Expulsado", f"{author.mention} falló el captcha.");decorate(e,bot,guild,"notice_captcha")
                await message.channel.send(**captcha_message_options(cfg,e), delete_after=10)
            else:
                restantes = 3 - datos["intentos"]
                from nexus_event_studio import decorate
                e=embed_err("❌ Código incorrecto", f"{author.mention} te quedan **{restantes}** intentos.");decorate(e,bot,guild,"notice_captcha")
                await message.channel.send(**captcha_message_options(cfg,e), delete_after=10)
        return

    # ========================================================
    #  ANTI-COMANDOS EXTRAÑOS (OPTIMIZADO - set + early break)
    # ========================================================
    if not es_exento(uid,author):
        contenido_lower = message.content.lower()
        # Lista de patrones como tupla para iteración más rápida
        patrones_peligrosos = (
            r'!eval\b', r'!exec\b', r'!shutdown\b', r'!kill\b', r'!destroy\b',
            r'!raid\b', r'!nuke\b', r'token\s*[:=]?\s*[\w\-]+', r'bot[_\s]*token\b',
            r'/ban\s+@?everyone', r'/kick\s+@?everyone', r'!selfdestruct',
            r'/seguridad antiraid\s+off', r'/emergency\s+off'
        )
        for patron in patrones_peligrosos:
            if patron in contenido_lower:
                try:
                    await message.author.kick(reason=f"Comando extraño detectado: {patron}")
                    await message.channel.send(embed=embed_warn("👢 Usuario expulsado automáticamente", f"{message.author.mention} fue expulsado."), delete_after=10)
                except discord.Forbidden:
                    await message.channel.send(embed=embed_warn("⚠️ Intento de comando extraño bloqueado", f"{message.author.mention} intentó usar un comando no autorizado.\n**Comando detectado:** `{patron}`"), delete_after=15)
                except Exception:
                    pass
                await log_guild(bot, message.guild, "🚨 COMANDO EXTRAÑO DETECTADO", f"**Usuario:** {message.author.mention}\n**Comando detectado:** `{patron}`", color=0x8B0000, miembro=message.author)
                try:
                    await message.delete()
                except:
                    pass
                return

    # ========================================================
    #  FUNCIONES DE VERIFICACIÓN RÁPIDA (cacheadas)
    # ========================================================
    es_exento_flag = es_exento(uid,author)
    
    # Optimización: solo continuar si no es exento
    if not es_exento_flag:

        # ── ANTI ZALGO ──
        from nexus_v142_security import zalgo
        if cfg["anti_zalgo"] and zalgo(contenido):
            try:
                await message.delete()
            except:
                pass
            asyncio.create_task(aplicar_mute(author, 5, "Anti-Zalgo"))
            from nexus_event_studio import decorate
            e=discord.Embed(title="✦ Anti-Zalgo",description="Texto abusivo bloqueado. Evita caracteres combinados excesivos.",color=0xB93346).set_image(url="https://www.nexusforms.lat/studio/banner/zalgo_v142")
            decorate(e,bot,message.guild,'notice_zalgo')
            try:await message.channel.send(embed=e,delete_after=10,allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:pass
            return

        # ── ANTI MAYÚSCULAS (optimizado: cálculo más rápido) ──
        if cfg["anti_mayusculas"] and len(contenido) > 10:
            mayusculas = sum(1 for c in contenido if c.isupper())
            if (mayusculas / len(contenido)) * 100 > MAX_MAYUSCULAS_PORCENTAJE:
                try:
                    await message.delete()
                except:
                    pass
                asyncio.create_task(aplicar_mute(author, 3, f"Mayúsculas excesivas"))
                return

        # ── ANTI REPETICIÓN (optimizado) ──
        if cfg["anti_repeticion"]:
            chars = list(contenido)
            rep_detectada = False
            for i in range(len(chars) - MAX_REPETICION_CARACTER + 1):
                if len(set(chars[i:i + MAX_REPETICION_CARACTER])) == 1:
                    rep_detectada = True
                    break
            if rep_detectada:
                try:
                    await message.delete()
                except:
                    pass
                asyncio.create_task(aplicar_mute(author, 5, "Anti-Repetición"))
                return

        # ── ANTI PALABRAS (optimizado con break) ──
        if cfg["filtrar_palabras"]:
            palabras_server = cfg.get("palabras_prohibidas", [])
            palabra_encontrada = None
            for p in palabras_server:
                if p in contenido_lower:
                    palabra_encontrada = p
                    break
            if palabra_encontrada:
                try:
                    await message.delete()
                except:
                    pass
                record_guild_warn(guild,uid,{"razon": palabra_encontrada, "fecha": ahora.strftime("%d/%m/%Y %H:%M")})
                await automod_notice(message, 'Lenguaje bloqueado', f'El mensaje de {author.mention} contenía una palabra filtrada por el staff.')
                await log_guild(bot, guild, '🚫 Lenguaje bloqueado', f'**Usuario:** {author} (`{author.id}`)\n**Canal:** {message.channel.mention}\n**Palabra detectada:** `{palabra_encontrada}`', color=0xF4B860, miembro=author)
                return

        # ── ANTI MENTION ──
        total_menciones = len(message.mentions) + len(message.role_mentions)
        if total_menciones >= config.MAX_MENCIONES:
            try:
                await message.delete()
            except:
                pass
            asyncio.create_task(aplicar_mute(author, config.MENTION_MUTE_MIN, "Mention Spam"))
            return

        # ── ANTI EVERYONE ──
        if cfg["anti_everyone"] and ("@everyone" in contenido or "@here" in contenido):
            if not author.guild_permissions.mention_everyone:
                try:
                    await message.delete()
                except:
                    pass
                await automod_notice(message, 'Mención masiva bloqueada', f'El sistema detectó demasiadas menciones en un solo mensaje de {author.mention}.')
                await log_guild(bot, guild, '📣 Mention spam bloqueado', f'**Usuario:** {author} (`{author.id}`)\n**Canal:** {message.channel.mention}\n**Menciones:** `{total_menciones}`', color=0xF4B860, miembro=author)
                return

        # ── ANTI SPAM (optimizado) ──
        # Limpiar tracker viejo
        spam_tracker[(gid,uid)] = [t for t in spam_tracker[(gid,uid)] if (ahora - t).total_seconds() < config.SPAM_SEGUNDOS]
        spam_tracker[(gid,uid)].append(ahora)

        spam_content[(gid,uid)].append(contenido)
        if len(spam_content[(gid,uid)]) > config.SPAM_IGUAL_MSG:
            spam_content[(gid,uid)] = spam_content[(gid,uid)][-config.SPAM_IGUAL_MSG:]

        contenido_igual = (len(spam_content[(gid,uid)]) >= config.SPAM_IGUAL_MSG and 
                          len(set(spam_content[(gid,uid)])) == 1 and 
                          len(contenido.strip()) > 3)

        if (len(spam_tracker[(gid,uid)]) >= config.SPAM_MENSAJES or contenido_igual):
            spam_tracker[(gid,uid)].clear()
            spam_content[(gid,uid)].clear()
            try:
                await message.channel.purge(limit=20, check=lambda m: m.author.id == uid)
            except:
                pass
            await automod_notice(message, 'Spam bloqueado', f'Se detectó spam de {author.mention}. Los mensajes recientes fueron retirados automáticamente.')
            await log_guild(bot, guild, '🚨 Spam bloqueado', f'**Usuario:** {author} (`{author.id}`)\n**Canal:** {message.channel.mention}\n**Acción:** limpieza de mensajes + mute automático', color=0xEF5675, miembro=author)
            asyncio.create_task(aplicar_mute(author, config.SPAM_MUTE_MIN, "Spam"))
            return

    # ========================================================
    #  XP (PROCESAMIENTO EN BACKGROUND)
    # ========================================================
    from nexus_v14 import moderate as v14_moderate, xp_gain as v14_xp, cfg as v14_cfg, afk_message
    if await v14_moderate(bot,message): return
    if not cfg.get('raid_mode') and not cfg.get('emergency_mode') and not (cfg.get('captcha') and str(cfg.get('captcha_channel'))==str(message.channel.id)):
        from nexus_community_live import counting_message
        if await counting_message(message,cfg):
            await afk_message(bot,message)
            return

    if v14_cfg(bot,guild).get("levels",{}).get("enabled"):
        asyncio.create_task(v14_xp(bot,author,message.channel.id))
    elif "levels" not in v14_cfg(bot,guild):
        asyncio.create_task(procesar_xp(author, guild,message.channel))
    if not mantenimiento_activo:
        try:
            from nexus_community_plus import message_activity
            await message_activity(bot,message)
        except Exception as exc:
            trace_activity(message,'Error interno del contador: '+type(exc).__name__)
            logging.getLogger(__name__).exception('[Achievements] guild=%s',gid)
    try:
        await afk_message(bot,message)
    except Exception as exc:
        print(f'[AFK] guild={gid} error={type(exc).__name__}')

    # Custom guild prefixes are independent of the legacy global prefix.
    # Execute only after existing protections, before autoresponses and AI.
    try:
        from nexus_custom_commands import on_prefix as custom_prefix_message
        if await custom_prefix_message(bot,message):
            return
    except Exception as exc:
        # A failed optional command must not break the conversational assistant.
        print(f'[Custom commands] guild={gid} error={type(exc).__name__}')

    # Meme Center uses exact triggers only and runs after existing moderation.
    if not mantenimiento_activo and not cfg.get('raid_mode') and not cfg.get('emergency_mode') and not cfg.get('lockdown_mode'):
        try:
            from nexus_memes import on_message as meme_message
            if await meme_message(message,cfg):return
        except Exception as exc:
            print(f'[Meme Center] guild={gid} error={type(exc).__name__}')

    # Deterministic role requests never go to the AI provider.
    if await bot.nexus_community_access.message(message):return

    # Explicit AI requests take precedence over optional Premium autoresponses.
    # All existing moderation and custom command checks still run first.
    if not bot.nexus_ai.enabled and await nexus_ai_mention(message):
        return
    if not mantenimiento_activo:
        from nexus_community_plus import roleplay
        try:
            if await roleplay(bot,message):return
        except Exception as exc:
            print(f'[Roleplay] guild={gid} error={type(exc).__name__}')
            return
    if await nexus_ai_mention(message):
        return

    from nexus_premium_features import reply as premium_reply
    await premium_reply(bot,message)

    # ========================================================
    #  COMANDOS
    # ========================================================
    if config.LEGACY_PREFIX:
        await bot.process_commands(message)


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.author.bot or not before.guild:
        return
    if before.content == after.content and before.attachments == after.attachments:
        return
    
    uid = before.author.id
    cfg = get_guild_cfg(before.guild.id)
    
    from nexus_v142_guard import protect_message, detect_scam
    if await protect_message(after,cfg,lambda title,body: log_guild(bot,after.guild,title,body,color=0xB93346,miembro=after.author)):return
    # ── Anti-Scam en edición ─────────────────────────────────
    if cfg.get("anti_scam") and not es_exento(uid,after.author) and not after.author.guild_permissions.administrator and uid!=after.guild.owner_id and (after.content or after.attachments):
        resultado_scam=await detect_scam(after,cfg)
        if resultado_scam["es_scam"]:
            await manejar_scam(after, resultado_scam)
            return
    
    from nexus_v12 import enforce as enforce_links
    if await enforce_links(bot,after,cfg,automod_notice,log_guild): return
    from nexus_ai_review import queue_review
    queue_review(bot,after,cfg,log_guild)
    from nexus_v14 import moderate
    if await moderate(bot,after):return
    if getattr(bot,'nexus_initialized',False) and not mantenimiento_activo:
        try:
            from nexus_community_plus import message_activity
            await message_activity(bot,after,before)
        except Exception as exc:
            print(f'[Achievements] guild={after.guild.id} error={type(exc).__name__}')

    # Audit Center records edits and deletions through raw gateway events.


async def send_standard_welcome(member):
    guild=member.guild
    # ── BIENVENIDA PERSONALIZADA ──────────────────────────
    cfg_welcome = get_guild_cfg(guild.id)
    try:
        from nexus_v12 import rank as _nexus_rank
        if _nexus_rank(bot,guild)<4:cfg_welcome=dict(cfg_welcome,welcome_gif_enabled=False)
    except Exception:cfg_welcome=dict(cfg_welcome,welcome_gif_enabled=False)
    from nexus_embed_studio import policy,effective_style,apply_style
    from nexus_ui import set_command_style
    set_command_style(bot,guild,"evento bienvenida")
    locked=policy().get("evento bienvenida",{}).get("locked",False)
    if locked:
        cfg_welcome=dict(cfg_welcome,welcome_title="✦ ¡Bienvenido a la comunidad!",welcome_message="¡Bienvenido/a {mencion} a **{server}**! Respeta las reglas, trata bien a los demás y disfruta tu estancia.",welcome_mode="embed",welcome_image_url=None,welcome_upload=None,welcome_button_channel=None,welcome_card_template="original")
    welcome_channel_id = cfg_welcome.get("welcome_channel")
    welcome_channel=guild.get_channel(int(welcome_channel_id or 0))
    if not welcome_channel and cfg_welcome.get('welcome_auto',True):
        from nexus_welcome_links import default_welcome_channel
        welcome_channel=default_welcome_channel(guild)
    if welcome_channel:
        if welcome_channel:
            mensaje_template = cfg_welcome.get("welcome_message", "🎉 ¡Bienvenido(a) {mencion} a **{server}**!\nRespeta las reglas de la comunidad, trata bien a los demás y disfruta tu estancia.")
            if mensaje_template in ("🎉 ¡Bienvenido(a) {mencion} a **{server}**!", "🎉 ¡Bienvenido(a) {mencion} a **{server}**! Somos {miembros} miembros"):
                mensaje_template += "\nRespeta las reglas de la comunidad, trata bien a los demás y disfruta tu estancia."
            from nexus_translation import welcome_template
            mensaje_template=welcome_template(cfg_welcome.get("control_lang","es"),mensaje_template)
            welcome_msg = mensaje_template.format(
                mencion=member.mention,
                user=str(member),
                server=guild.name,
                miembros=guild.member_count
            )
            embed_welcome = NexusEmbed(
                title=cfg_welcome.get("welcome_title") or "✦ ¡Bienvenido a la comunidad!",
                description=welcome_msg,
                color=0x2ecc71,
                timestamp=datetime.now(timezone.utc)
            )
            style,source=effective_style(bot,guild,"evento bienvenida",cfg_welcome.get("embed_styles",{}).get("evento bienvenida",{}))
            from nexus_translation import translate_embed
            await translate_embed(embed_welcome,cfg_welcome)
            apply_style(embed_welcome,bot,source,"evento bienvenida",style)
            embed_welcome.set_thumbnail(url=member.display_avatar.url)
            embed_welcome.set_footer(text=f"ID: {member.id}")
            from nexus_event_studio import decorate
            decorate(embed_welcome,bot,guild,'evento bienvenida')
            img_url = cfg_welcome.get("welcome_image_url")
            if img_url and (not str(img_url).lower().split('?',1)[0].endswith('.gif') or cfg_welcome.get('welcome_gif_enabled', False)):
                embed_welcome.set_image(url=img_url)
            from nexus_welcome_links import button_options
            link_opts=button_options(guild,cfg_welcome,"welcome")
            from nexus_member_cards import send_member_card
            if await send_member_card(welcome_channel,member,cfg_welcome,"welcome",embed_welcome,welcome_msg,link_opts):return
            from nexus_embed_studio import uploaded_banner
            opts=uploaded_banner(embed_welcome,cfg_welcome['welcome_upload']) if cfg_welcome.get('welcome_upload') and welcome_channel.permissions_for(guild.me).attach_files else auto_banner(embed_welcome,guild,kind='welcome',channel=welcome_channel)
            if cfg_welcome.get("welcome_mode")=="text":
                # Plain-text mode still attaches the configured/animated GIF banner.
                content=welcome_msg
                banner_url=getattr(embed_welcome.image,'url',None)
                if banner_url and not str(banner_url).startswith('attachment://'):
                    content=(content+'\n'+str(banner_url))[:1990]
                await welcome_channel.send(content,**opts,**link_opts,allowed_mentions=discord.AllowedMentions.none())
            else:
                await welcome_channel.send(embed=embed_welcome,**opts,**link_opts,allowed_mentions=discord.AllowedMentions.none())



@bot.event
async def on_member_join(member: discord.Member):
    if not getattr(bot,"nexus_initialized",False): return
    set_style_context(bot,member.guild)
    ahora    = datetime.now(timezone.utc)
    guild    = member.guild
    guild_id = guild.id
    cfg      = get_guild_cfg(guild_id)

    from nexus_v142_guard import global_join
    if await global_join(bot,member):return
    # ── Blacklist Global (NUEVO) — verificar PRIMERO ──────
    if not member.bot:
        if await aplicar_blacklist(member):
            return  # Acción tomada, no continuar

    # Rastrear joins por servidor
    join_tracker[guild_id] = [t for t in join_tracker[guild_id]
                               if (ahora - t).total_seconds() < config.RAID_SEGUNDOS]
    join_tracker[guild_id].append(ahora)

    # Notify separately, so a slow log channel never delays AntiBots.
    if member.bot and cfg.get("bot_join_channel"):
        from nexus_bot_joins import notify_member
        asyncio.create_task(notify_member(bot, member, cfg["bot_join_channel"], cfg.get("bot_join_mode")))

    # Verified bot flag is provided by Discord, not a heuristic on human accounts.
    if member.bot:
        if es_exento(member.id,member) or member.id==bot.user.id or allowed_bot(cfg,bots_permitidos,guild.id,member.id) or not bot_blocked(cfg,member): return
        verified=member.public_flags.verified_bot
        kind='Verificado por Discord' if verified else 'No verificado por Discord'
        kicked=False
        if cfg.get('anti_bots_action','kick')=='kick':
            try:
                if guild.me.guild_permissions.kick_members and guild.me.top_role>member.top_role:
                    await member.kick(reason='NexusGuard AntiBots · '+kind); kicked=True
            except discord.HTTPException: pass
        await log_guild(bot,guild,'AntiBots · Control de acceso',f'**Bot:** {member} (`{member.id}`)\n**Tipo:** {kind}\n**Resultado:** '+('Expulsado' if kicked else 'Detectado; no expulsado'),color=0xB93346,miembro=member)
        return

    # Independent AntiRaid detection with persistent permission backups.
    if await bot.defense.joined(member):
        return

    edad = edad_cuenta(member)
    if edad < config.CUENTA_DIAS_MIN and not cfg.get("anti_alts") and not es_exento(member.id,member):
        await accion_cuenta_nueva(member, edad)
        return

    # Anti-Mass DM
    if cfg["anti_massdm"]:
        recientes = [t for t in join_tracker[guild_id] if (ahora - t).total_seconds() < 10]
        if len(recientes) >= 5:
            await log_guild(bot, guild, "⚠️ Posible Anti-Mass DM",
                            f"**{len(recientes)}** usuarios se unieron en los últimos 10 segundos.",
                            color=0xf39c12)

    # ── Anti-Alts automático (NUEVO) ──────────────────────
    if await procesar_anti_alt(member): return

    # Captcha al unirse
    if cfg["captcha"]:
        codigo = ''.join(random.choices(string.ascii_uppercase + string.digits, k=int(cfg.get('captcha_length') or 6)))
        canal_verificacion = (guild.get_channel(cfg.get('captcha_channel') or 0) or discord.utils.get(guild.text_channels, name="verificacion")
                              or discord.utils.get(guild.text_channels, name="verification"))
        destino = canal_verificacion or guild.system_channel
        from nexus_v142_security import verification_role as safe_role
        pending=guild.get_role(int(cfg.get('captcha_pending_role') or 0))
        if safe_role(guild,pending):
            try:await member.add_roles(pending,reason='Nexus verificación pendiente')
            except discord.HTTPException:pass
        captcha_pendiente[(guild.id,member.id)] = {"codigo": codigo,"intentos": 0,"channel_id":getattr(destino,"id",None)}
        view    = CaptchaView(member=member, guild=guild, canal_verificacion=destino)
        
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # 📍 EMBED PARA EL CANAL DE VERIFICACIÓN
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        embed_captcha = NexusEmbed(
            title="🔐 Verificación Requerida",
            description=f"¡Bienvenido/a {member.mention} al servidor! Para acceder debes verificarte.",
            color=0x5865F2,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed_captcha.add_field(
            name="📋 Tu código de verificación",
            value="Revisa tus mensajes privados o pulsa Reenviar código para verlo de forma privada.",
            inline=False
        )
        
        embed_captcha.add_field(
            name="✏️ Instrucciones",
            value=(
                "**1.** Escribe el código **exactamente** como lo recibiste en privado\n"
                "**2.** Tienes **3 intentos** antes de ser expulsado\n"
                "**3.** Si no recibiste el código por DM, usa el botón de abajo\n"
                "**4.** Una vez verificado, recibirás acceso al servidor"
            ),
            inline=False
        )
        
        embed_captcha.add_field(
            name="📩 ¿No recibiste el código?",
            value="🔹 Presiona el botón **«Reenviar código»**\n🔹 Revisa tus **mensajes privados**\n🔹 Asegúrate de tener los DMs abiertos",
            inline=False
        )
        
        embed_captcha.set_footer(
            text=f"NEXUS GUARD • Verificación",
            icon_url=guild.icon.url if guild.icon else bot.user.display_avatar.url
        )
        
        if destino:
            try:
                from nexus_event_studio import decorate
                decorate(embed_captcha,bot,guild,"notice_captcha")
                public_prompt=await destino.send(**captcha_message_options(cfg,embed_captcha),view=view,allowed_mentions=discord.AllowedMentions(users=[member],roles=False,everyone=False,replied_user=False))
                captcha_pendiente[(guild.id,member.id)]['prompt']=public_prompt
            except Exception:
                pass
        
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # 📍 EMBED PARA MENSAJE PRIVADO (DM)
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        try:
            embed_dm = NexusEmbed(
                title=f"🔐 Verificación - {guild.name}",
                description="Código de acceso al servidor",
                color=0x5865F2,
                timestamp=datetime.now(timezone.utc)
            )
            
            embed_dm.add_field(
                name="🎫 Tu código de verificación",
                value=f"```\n{codigo}\n```",
                inline=False
            )
            
            embed_dm.add_field(
                name="✏️ Cómo verificarte",
                value=(
                    "**1.** Ve al canal **#verificacion** del servidor\n"
                    "**2.** Escribe EXACTAMENTE este código\n"
                    "**3.** Espera a que el bot te asigne el rol\n"
                    "**4.** ¡Bienvenido al servidor!"
                ),
                inline=False
            )
            
            embed_dm.add_field(
                name="⚠️ Información importante",
                value=(
                    "• Tienes **3 intentos** disponibles\n"
                    "• El código es **sensible a mayúsculas**\n"
                    "• Si fallas, usa el botón **Reenviar código**\n"
                    "• El código expira después de **5 minutos**"
                ),
                inline=False
            )
            
            embed_dm.set_thumbnail(url=guild.icon.url if guild.icon else bot.user.display_avatar.url)
            embed_dm.set_footer(
                text="NEXUS GUARD • Sistema de Verificación",
                icon_url=bot.user.display_avatar.url
            )
            
            from nexus_event_studio import decorate
            decorate(embed_dm,bot,guild,'notice_captcha')
            await member.send(**captcha_message_options(cfg,embed_dm))
            # Keep private code readable. Remove the redundant public prompt only after DM delivery.
            prompt=captcha_pendiente.get((guild.id,member.id),{}).get('prompt')
            if prompt:asyncio.create_task(delete_captcha_prompt(prompt,10))
        except Exception:
            pass
        
        from nexus_dm_welcome import send_dm_welcome
        if cfg.get('dmwelcome_enabled') is True: asyncio.create_task(send_dm_welcome(member,dict(cfg)))
        try:await send_standard_welcome(member)
        except discord.HTTPException:pass
        await log_guild(bot, guild, "🔐 Captcha enviado",
                        f"**{member}** recibió captcha.", color=0x3498db, miembro=member)
        return

    # Auto-roles
    if config.AUTO_ROLES:
        for nombre_rol in config.AUTO_ROLES:
            rol = discord.utils.get(guild.roles, name=nombre_rol)
            if rol:
                try:
                    await member.add_roles(rol, reason="Auto-Role al unirse")
                except Exception:
                    pass

    from nexus_dm_welcome import send_dm_welcome
    if cfg.get('dmwelcome_enabled') is True: asyncio.create_task(send_dm_welcome(member,dict(cfg)))
    try:await send_standard_welcome(member)
    except discord.HTTPException:pass

    from nexus_premium_features import welcome as premium_welcome, on_join_vip
    await premium_welcome(bot,member)
    await on_join_vip(bot,member)

    await log_guild(bot, guild, "📥 Nuevo miembro",   # ← este ya existía
                    f"**{member}** (`{member.id}`) se unió.\n"
                    f"Cuenta creada: {member.created_at.strftime('%d/%m/%Y')} ({edad} días)",
                    color=0x2ecc71, miembro=member)

    resultado = calcular_riesgo_alt(member, guild)
    if "Alto" in resultado["nivel"]:
        razones = "\n".join([f"• {r}" for r in resultado["razones"]])
        await log_guild(bot, guild, "🕵️ Posible Alt detectado al unirse",
                        f"**{member}** riesgo alto ({resultado['puntos']}/100)\n\n{razones}",
                        color=0xe74c3c, miembro=member)

        # Detección de cuentas sospechosas (bots + VPN/proxy)
    sospechoso = es_cuenta_sospechosa(member)
    if sospechoso["es_sospechoso"] and not member.bot:
        razones = "\n".join([f"• {r}" for r in sospechoso["razones"][:3]])
        await log_guild(bot, guild, f"{sospechoso['nivel']} Cuenta sospechosa",
                        f"**{member}** ({member.id})\n"
                        f"**Puntaje:** {sospechoso['puntos']}/100\n\n"
                        f"**Razones:**\n{razones}",
                        color=0xe74c3c, miembro=member)
        
        # Expulsar automáticamente si puntaje >= 70 y antivpn activado
        if sospechoso["puntos"] >= 70 and cfg.get("anti_vpn_proxy", False):
            try:
                await member.kick(reason=f"VPN/Proxy detectado: {sospechoso['puntos']}/100 puntos")
                await log_guild(bot, guild, "🚨 VPN/Proxy - Expulsado",
                                f"**{member}** fue expulsado automáticamente.",
                                color=0xe74c3c, miembro=member)
            except Exception:
                pass
        
@bot.event
async def on_member_remove(member: discord.Member):
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    #  DETECTAR MOTIVO DE SALIDA (kick, ban, o voluntario)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    guild = member.guild
    # History is independent of the delivery channel; never blocks moderation logs.
    departure_count=None
    member_card_cfg=get_guild_cfg(guild.id)
    if not member.bot and any(member_card_cfg.get(k+'_card_template','glass' if k=='dmwelcome' else 'original') in ('glass','center','minimal') for k in ('welcome','goodbye','dmwelcome') if k!='dmwelcome' or member_card_cfg.get('dmwelcome_enabled') is True):
        from nexus_member_cards import record_departure
        try:departure_count=await asyncio.to_thread(record_departure,guild.id,member.id)
        except (OSError,ValueError): logging.getLogger(__name__).warning('Member card history could not be saved guild=%s',guild.id)
    motivo = "abandonó voluntariamente"
    responsable = None
    razon = None
    accion = None
    
    try:
        # Buscar en audit logs si fue kick o ban
        async for entry in guild.audit_logs(limit=5):
            # Caso 1: Fue expulsado (KICK)
            if entry.action == discord.AuditLogAction.kick and entry.target.id == member.id:
                motivo = "fue **EXPULSADO**"
                responsable = entry.user
                razon = entry.reason
                accion = "kick"
                break
            
            # Caso 2: Fue baneado (BAN)
            elif entry.action == discord.AuditLogAction.ban and entry.target.id == member.id:
                motivo = "fue **BANEADO**"
                responsable = entry.user
                razon = entry.reason
                accion = "ban"
                break
            
            # Caso 3: Salió solo (sin acción en audit logs)
            else:
                motivo = "abandonó voluntariamente"
                responsable = None
                razon = None
                accion = "leave"
    
    except Exception as e:
        print(f"Error detectando motivo de salida: {e}")
        motivo = "abandonó el servidor (sin detalles)"
    
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    #  📤 LOG ORIGINAL (MEJORADO con más info)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    
    # Colores según el motivo
    if accion == "kick":
        color_log = 0xe67e22  # Naranja
        emoji = "👢"
        titulo_log = "MIEMBRO EXPULSADO"
    elif accion == "ban":
        color_log = 0xe74c3c  # Rojo
        emoji = "🔨"
        titulo_log = "MIEMBRO BANEADO"
    else:
        color_log = 0x95a5a6  # Gris
        emoji = "📤"
        titulo_log = "MIEMBRO SALIÓ"
    
    # Construir descripción mejorada con formato de caja
    desc_log = f"```yaml\n┌─────────────────────────────────────┐\n│ {emoji} {titulo_log}\n└─────────────────────────────────────┘\n```\n"
    desc_log += f"**👤 Miembro:** {member.mention}\n"
    desc_log += f"**🆔 ID:** `{member.id}`\n"
    desc_log += f"**🤖 Bot:** {'Sí' if member.bot else 'No'}\n"
    desc_log += f"**📅 Cuenta creada:** {member.created_at.strftime('%d/%m/%Y %H:%M')}\n"
    
    if member.joined_at:
        tiempo_en_servidor = (datetime.now(timezone.utc) - member.joined_at).days
        desc_log += f"**⏱️ Tiempo en servidor:** {tiempo_en_servidor} días\n"
    
    desc_log += f"\n**📌 Motivo:** {motivo}\n"
    
    if responsable:
        tipo_responsable = "👑 Owner" if es_owner(responsable.id) else "🤖 Bot" if responsable.bot else "🛡️ Moderador/Admin"
        desc_log += f"\n**👤 Responsable:** {responsable.mention}\n"
        desc_log += f"**🆔 ID responsable:** `{responsable.id}`\n"
        desc_log += f"**🏷️ Tipo:** {tipo_responsable}\n"
        if razon:
            desc_log += f"**📝 Razón:** ```{razon[:200]}```\n"
    
    # Roles que tenía (opcional, hasta 5)
    roles = [r.mention for r in member.roles if r.name != "@everyone"]
    if roles:
        desc_log += f"\n**🎭 Roles:** {', '.join(roles[:5])}\n"
        if len(roles) > 5:
            desc_log += f"*... y {len(roles) - 5} más*\n"
    
    # Estadísticas del servidor después de la salida
    miembros_restantes = len([m for m in guild.members if not m.bot])
    bots_restantes = len([m for m in guild.members if m.bot])
    desc_log += f"\n**📊 Servidor actualizado:**\n"
    desc_log += f"├ 👥 Humanos: **{miembros_restantes}**\n"
    desc_log += f"└ 🤖 Bots: **{bots_restantes}**\n"
    
    # Hora del evento
    desc_log += f"\n**⏰ Hora:** <t:{int(datetime.now(timezone.utc).timestamp())}:F> (<t:{int(datetime.now(timezone.utc).timestamp())}:R>)\n"
    
    await log_guild(bot, guild, f"{emoji} {titulo_log}", desc_log, color=color_log)
    
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    #  👋 MENSAJE DE DESPEDIDA ORIGINAL (INTACTO)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    cfg_goodbye = get_guild_cfg(guild.id)
    try:
        from nexus_v12 import rank as _nexus_rank
        if _nexus_rank(bot,guild)<4:cfg_goodbye=dict(cfg_goodbye,goodbye_gif_enabled=False)
    except Exception:cfg_goodbye=dict(cfg_goodbye,goodbye_gif_enabled=False)
    from nexus_embed_studio import policy
    if policy().get("evento despedida",{}).get("locked"):cfg_goodbye=dict(cfg_goodbye,goodbye_gif_enabled=False,goodbye_card_template="original")
    goodbye_channel_id = cfg_goodbye.get("goodbye_channel")
    
    if goodbye_channel_id:
        goodbye_channel = guild.get_channel(goodbye_channel_id)
        if goodbye_channel:
            mensaje_template = cfg_goodbye.get("goodbye_message", "👋 {user} salió del servidor. ¡Te extrañaremos!")
            goodbye_msg = mensaje_template.format(
                user=str(member),
                server=guild.name
            )
            
            # Personalizar mensaje según el motivo
            if accion == "kick":
                goodbye_msg = f"👢 **{member}** fue expulsado del servidor."
            elif accion == "ban":
                goodbye_msg = f"🔨 **{member}** fue baneado del servidor."
            
            embed_goodbye = NexusEmbed(
                title="👋 ¡Hasta luego!",
                description=goodbye_msg,
                color=0x95a5a6,
                timestamp=datetime.now(timezone.utc)
            )
            
            from nexus_welcome_links import button_options
            link_opts=button_options(guild,cfg_goodbye,"goodbye")
            from nexus_member_cards import send_member_card
            if cfg_goodbye.get('goodbye_card_template','original')!='original' or cfg_goodbye.get('goodbye_gif_enabled'):
                from nexus_embed_studio import event_style
                from nexus_translation import translate_embed
                event_style(embed_goodbye,bot,guild,'evento despedida')
                await translate_embed(embed_goodbye,cfg_goodbye)
                card_cfg=cfg_goodbye if departure_count is not None else dict(cfg_goodbye,goodbye_card_badge=False)
                if await send_member_card(goodbye_channel,member,card_cfg,'goodbye',embed_goodbye,goodbye_msg,link_opts,returning=(departure_count or 0)>1):return
            goodbye_image = cfg_goodbye.get("goodbye_image_url")
            if goodbye_image and (not str(goodbye_image).lower().split('?',1)[0].endswith('.gif') or cfg_goodbye.get('goodbye_gif_enabled', False)):
                embed_goodbye.set_image(url=goodbye_image)
            if cfg_goodbye.get("goodbye_mode")=="text":
                content=goodbye_msg
                image_url=getattr(embed_goodbye.image,'url',None)
                if image_url and not str(image_url).startswith('attachment://'):content=(content+'\n'+str(image_url))[:1990]
                await goodbye_channel.send(content,**link_opts,allowed_mentions=discord.AllowedMentions.none())
            else:
                from nexus_embed_studio import uploaded_banner,event_style
                event_style(embed_goodbye,bot,guild,'evento despedida')
                from nexus_translation import translate_embed
                await translate_embed(embed_goodbye,cfg_goodbye)
                opts=uploaded_banner(embed_goodbye,cfg_goodbye['goodbye_upload']) if cfg_goodbye.get('goodbye_upload') and goodbye_channel.permissions_for(guild.me).attach_files else auto_banner(embed_goodbye,guild,kind='welcome',channel=goodbye_channel)
                await goodbye_channel.send(embed=embed_goodbye,**opts,**link_opts,allowed_mentions=discord.AllowedMentions.none())

@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    from nexus_community_plus import boost
    try:await boost(bot,before,after)
    except Exception as exc:print(f'[Boost] guild={after.guild.id} error={type(exc).__name__}')
    roles_dados = set(after.roles) - set(before.roles)
    roles_quitados = set(before.roles) - set(after.roles)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 🎭 ROLES ACTUALIZADOS
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    if roles_dados or roles_quitados:

        responsable = None
        razon = None
        accion = None

        try:
            async for entry in after.guild.audit_logs(
                limit=5,
                action=discord.AuditLogAction.member_role_update
            ):
                if entry.target.id == after.id:

                    responsable = entry.user
                    razon = entry.reason

                    if roles_dados:
                        accion = "agregó"

                    elif roles_quitados:
                        accion = "quitó"

                    break

        except Exception:
            pass

        # ─────────────────────────────────────────────
        # EMBED
        # ─────────────────────────────────────────────
        embed = NexusEmbed(
            title="🎭 ROLES ACTUALIZADOS",
            description=(
                f"╭────────────────────╮\n"
                f"👤 Usuario: {after.mention}\n"
                f"📛 Nombre: `{after.display_name}`\n"
                f"╰────────────────────╯"
            ),
            color=0x3498db,
            timestamp=datetime.now(timezone.utc)
        )

        embed.set_thumbnail(url=after.display_avatar.url)

        # Roles agregados
        if roles_dados:
            embed.add_field(
                name="✅ Roles agregados",
                value="\n".join(
                    [f"➜ {r.mention}" for r in roles_dados]
                ),
                inline=False
            )

        # Roles removidos
        if roles_quitados:
            embed.add_field(
                name="❌ Roles removidos",
                value="\n".join(
                    [f"➜ {r.mention}" for r in roles_quitados]
                ),
                inline=False
            )

        # Responsable
        if responsable:

            tipo = (
                "👑 Owner"
                if es_owner(responsable.id)
                else "🤖 Bot"
                if responsable.bot
                else "🛡️ Moderador"
            )

            embed.add_field(
                name="👤 Responsable",
                value=(
                    f"{responsable.mention}\n"
                    f"`{responsable}`\n"
                    f"{tipo}"
                ),
                inline=True
            )

            if razon:
                embed.add_field(
                    name="📝 Razón",
                    value=f"```{razon}```",
                    inline=True
                )

        else:
            embed.add_field(
                name="👤 Responsable",
                value="```No identificado```",
                inline=True
            )

        # Acción
        if accion:
            embed.add_field(
                name="⚡ Acción",
                value=f"```Se {accion} un rol```",
                inline=True
            )

        # Hora
        embed.add_field(
            name="🕒 Tiempo",
            value=f"<t:{int(datetime.now(timezone.utc).timestamp())}:R>",
            inline=False
        )

        # Footer
        embed.set_footer(
            text=f"NEXUS GUARD • ID: {after.id}",
            icon_url=bot.user.display_avatar.url
        )
        
        canal_log = general_log_channel(after.guild)
        if canal_log:
            from nexus_event_studio import decorate
            decorate(embed,bot,after.guild,'audit_staff')
            await canal_log.send(embed=embed)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    #  🏷️ ANTI-NICK SPAM (CORREGIDO)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    cfg = get_guild_cfg(after.guild.id)
    if not cfg["anti_nick_spam"]:
        return
    if after.id == bot.user.id or before.display_name == after.display_name or es_exento(after.id,after):
        return
    
    ahora = datetime.now(timezone.utc)
    uid = after.id
    
    if (after.guild.id,uid) not in nick_tracker:
        nick_tracker[(after.guild.id,uid)] = []
    
    nick_tracker[(after.guild.id,uid)] = [t for t in nick_tracker[(after.guild.id,uid)] if (ahora - t).total_seconds() < NICK_SEGUNDOS]
    nick_tracker[(after.guild.id,uid)].append(ahora)
    
    if len(nick_tracker[(after.guild.id,uid)]) >= NICK_CAMBIOS_MAX:
        nick_tracker[(after.guild.id,uid)] = []
        try:
            await after.edit(nick=None, reason="Anti-Nick Spam")
        except Exception:
            pass
        asyncio.create_task(aplicar_mute(after, 5, f"Anti-Nick Spam"))
        
        # ✅ CORREGIDO: Usar título y descripción, NO embed
        await log_guild(
            bot, 
            after.guild,
            "🏷️ **Anti-Nick Spam**",
            f"**{after.display_name}** ({after.mention}) cambió su nick demasiadas veces.\nNick reseteado y usuario silenciado por 5 minutos",
            color=0xf39c12,
            miembro=after
        )


@bot.event
async def on_member_ban(guild: discord.Guild, user: discord.User):
    try:
        e=NexusEmbed(
            title=f"🔨 Has sido baneado de {guild.name}",
            description=(
                "Si crees que fue un error, puedes apelar enviándome un **mensaje privado** con:\n\n"
                f"```\n!apelar {guild.id} <tu razón aquí>\n```\n"
                "Ejemplo: `/apelar 123456789 No rompí ninguna regla`"
            ),
            color=0xe74c3c
        )
        from nexus_event_studio import decorate
        decorate(e,bot,guild,'notice_ban')
        await user.send(embed=e)
    except Exception:
        pass


@bot.event
async def on_member_unban(guild: discord.Guild, user: discord.User):
    await log_guild(bot, guild, "🔓 Usuario desbaneado",
                    f"**{user}** (`{user.id}`) fue desbaneado.", color=0x2ecc71)


# Channel/role/webhook defense now uses on_audit_log_entry_create in nexus_defense.
# Audit Center continues to log the official native events independently.

# ============================================================
#                   COMANDOS — SCAN / INFO
# ============================================================

@bot.command(name="scan")
@solo_owners()
async def cmd_scan(ctx, miembro: discord.Member = None):
    await _logica_scan(ctx.send, ctx.guild, ctx.author, miembro)

@bot.tree.command(name="scan", description="Escanea un usuario o todo el servidor en busca de alts/sospechosos")
@app_commands.describe(miembro="Usuario a escanear (opcional)")
async def slash_scan(interaction: discord.Interaction, miembro: discord.Member = None):
    if not await slash_es_owner(interaction):
        return
    await interaction.response.defer(ephemeral=True)
    async def private_send(*a,**kw):
        return await interaction.followup.send(*a,**kw,ephemeral=True)
    await _logica_scan(private_send, interaction.guild, interaction.user, miembro)

async def _logica_scan(send_fn, guild, autor, miembro):
    if miembro:
        edad_dias = edad_cuenta(miembro)
        resultado = calcular_riesgo_alt(miembro, guild)
        warns     = guild_warns(guild,miembro.id)
        en_blacklist = miembro.id in global_blacklist
        color = 0x2ecc71 if "Bajo" in resultado["nivel"] else \
                0xf39c12 if "Medio" in resultado["nivel"] else 0xe74c3c
        e = NexusEmbed(title=f"🔍 Scan — {miembro}", color=color)
        e.set_thumbnail(url=miembro.display_avatar.url)
        e.add_field(name="👤 Info básica", value=(
            f"**ID:** `{miembro.id}`\n**Nombre:** {miembro}\n**Nick:** {miembro.display_name}\n"
            f"**Bot:** {'Sí' if miembro.bot else 'No'}\n**Avatar:** {'✅' if miembro.avatar else '❌'}\n"
            f"**Blacklist Global:** {'⛔ SÍ' if en_blacklist else '✅ No'}"
        ), inline=False)
        e.add_field(name="📅 Fechas", value=(
            f"**Creada:** {miembro.created_at.strftime('%d/%m/%Y %H:%M')} ({edad_dias}d)\n"
            f"**Unión:** {miembro.joined_at.strftime('%d/%m/%Y %H:%M') if miembro.joined_at else '?'}"
        ), inline=False)
        roles = [r.mention for r in miembro.roles[1:]]
        e.add_field(name=f"🎭 Roles ({len(roles)})", value=" ".join(roles) if roles else "Ninguno", inline=False)
        if warns:
            lista = "\n".join([f"`{i+1}.` {w['fecha']} — {w['razon']}" for i, w in enumerate(warns)])
            e.add_field(name=f"⚠️ Warns ({len(warns)})", value=lista, inline=False)
        else:
            e.add_field(name="⚠️ Warns", value="Ninguno ✅", inline=False)
        razones_txt = "\n".join([f"• {r}" for r in resultado["razones"]]) or "• Sin factores de riesgo"
        e.add_field(name=f"🕵️ Riesgo alt — {resultado['nivel']} ({resultado['puntos']}/100)",
                    value=razones_txt, inline=False)
        if resultado["posibles_alts"]:
            alts_txt = "\n".join([f"• {m.mention} (`{m.id}`) — {edad_cuenta(m)}d"
                                  for m in resultado["posibles_alts"][:5]])
            e.add_field(name="🔗 Cuentas relacionadas", value=alts_txt, inline=False)
        e.set_footer(text=f"Por {autor} • NEXUS GUARD")
        e.timestamp = datetime.now(timezone.utc)
        await send_fn(embed=e)
    else:
        await send_fn(embed=embed_info("Escaneando servidor...", f"Analizando **{guild.member_count}** miembros..."))
        sospechosos, medios, con_warns, en_bl = [], [], [], []
        for m in guild.members:
            if m.bot:
                continue
            resultado   = calcular_riesgo_alt(m, guild)
            warns_count = len(guild_warns(guild,m.id))
            edad_dias   = edad_cuenta(m)
            entry = {"member": m, "puntos": resultado["puntos"], "nivel": resultado["nivel"],
                     "razones": resultado["razones"], "warns": warns_count, "edad_dias": edad_dias,
                     "posibles_alts": resultado["posibles_alts"]}
            if "Alto"    in resultado["nivel"]: sospechosos.append(entry)
            elif "Medio" in resultado["nivel"]: medios.append(entry)
            if warns_count > 0: con_warns.append(entry)
            if m.id in global_blacklist: en_bl.append(entry)
        sospechosos.sort(key=lambda x: x["puntos"], reverse=True)
        medios.sort(key=lambda x: x["puntos"], reverse=True)
        con_warns.sort(key=lambda x: x["warns"], reverse=True)
        resumen = NexusEmbed(
            title=f"🔍 Scan completo — {guild.name}",
            description=(f"**Escaneados:** {guild.member_count}\n🔴 Alto: **{len(sospechosos)}**\n"
                         f"🟡 Medio: **{len(medios)}**\n⚠️ Warns: **{len(con_warns)}**\n"
                         f"⛔ Blacklist: **{len(en_bl)}**"),
            color=0xe74c3c if sospechosos else 0xf39c12 if medios else 0x2ecc71
        )
        resumen.set_footer(text=f"Usá /scan @u para detalle")
        resumen.timestamp = datetime.now(timezone.utc)
        await send_fn(embed=resumen)
        if en_bl:
            lineas = [f"⛔ **{e['member']}** (`{e['member'].id}`)" for e in en_bl[:10]]
            await send_fn(embed=NexusEmbed(title="⛔ En Blacklist Global", description="\n".join(lineas), color=0x8B0000))
        if sospechosos:
            lineas = []
            for entry in sospechosos[:15]:
                m    = entry["member"]
                alts = f" → alt de {entry['posibles_alts'][0].name}" if entry["posibles_alts"] else ""
                lineas.append(f"**{m}** (`{m.id}`) — {entry['nivel']} | {entry['edad_dias']}d | {entry['warns']}w{alts}")
            await send_fn(embed=NexusEmbed(title="🔴 Riesgo alto", description="\n".join(lineas), color=0xe74c3c))
        if medios:
            lineas = [f"**{e['member']}** — {e['nivel']} | {e['edad_dias']}d" for e in medios[:10]]
            await send_fn(embed=NexusEmbed(title="🟡 Riesgo medio", description="\n".join(lineas), color=0xf39c12))
        if con_warns:
            lineas = [f"**{e['member']}** — **{e['warns']} warn(s)**" for e in con_warns[:10]]
            await send_fn(embed=NexusEmbed(title="⚠️ Con advertencias", description="\n".join(lineas), color=0xf39c12))
        if not sospechosos and not medios and not con_warns and not en_bl:
            await send_fn(embed=embed_ok("Servidor limpio", "No se detectaron usuarios sospechosos. ✅"))


@bot.command(name="scanalt")
@solo_owners()
async def cmd_scanalt(ctx):
    await _logica_scanalt(ctx.send, ctx.guild)

@bot.tree.command(name="scanalt", description="Busca grupos de posibles alts por similitud de nombre")
async def slash_scanalt(interaction: discord.Interaction):
    if not await slash_es_owner(interaction):
        return
    await interaction.response.defer(ephemeral=True)
    async def private_send(*a,**kw):
        return await interaction.followup.send(*a,**kw,ephemeral=True)
    await _logica_scanalt(private_send, interaction.guild)

async def _logica_scanalt(send_fn, guild):
    grupos, vistos = [], set()
    miembros = [m for m in guild.members if not m.bot]
    for i, m1 in enumerate(miembros):
        if m1.id in vistos:
            continue
        n1 = re.sub(r'[\d_\-\.]+', '', m1.name.lower()).strip()
        if len(n1) < 3:
            continue
        grupo = {m1}
        for m2 in miembros[i+1:]:
            n2 = re.sub(r'[\d_\-\.]+', '', m2.name.lower()).strip()
            if len(n2) >= 3 and (n1 in n2 or n2 in n1) and abs(len(n1) - len(n2)) <= 4:
                grupo.add(m2)
        if len(grupo) > 1:
            ids = frozenset(m.id for m in grupo)
            if ids not in [frozenset(g_set) for g_set in grupos]:
                grupos.append(grupo)
                vistos.update(m.id for m in grupo)
    if not grupos:
        return await send_fn(embed=embed_ok("Sin alts", "No se encontraron grupos con nombres similares."))
    lineas = []
    for grupo in grupos[:10]:
        ordenados = sorted(grupo, key=lambda m: m.created_at)
        info = " | ".join([f"**{m.name}** ({edad_cuenta(m)}d)" for m in ordenados])
        lineas.append(f"• {info}")
    e = NexusEmbed(title=f"🕵️ Posibles alts ({len(grupos)} grupos)", description="\n".join(lineas), color=0xe74c3c)
    e.set_footer(text=f"Usá /scan @u para detalle.")
    e.timestamp = datetime.now(timezone.utc)
    await send_fn(embed=e)

# ============================================================
# ══════ NUEVOS COMANDOS — BLACKLIST GLOBAL ═══════════════════
# ============================================================

@bot.hybrid_command(name="blacklist")
@solo_owners()
async def cmd_blacklist(ctx, accion: str, usuario: str = None):
    """
    Gestiona la blacklist global.
    Uso: /filtros blacklist add <id/mención> | remove <id> | list | accion <ban/kick/warn>
    """
    global GLOBAL_BLACKLIST_ACCION

    if accion.lower() == "add":
        if usuario is None:
            return await ctx.send(embed=embed_err("Error", "Indicá el ID o menciona al usuario."))
        uid = None
        if re.fullmatch(r"<@!?\d+>", usuario):
            uid = int(re.sub(r"\D", "", usuario))
        else:
            try:
                uid = int(usuario)
            except ValueError:
                return await ctx.send(embed=embed_err("ID inválida", "Usá un ID numérico válido."))
        if uid in global_blacklist:
            return await ctx.send(embed=embed_warn("Ya está", f"`{uid}` ya está en la blacklist global."))
        global_blacklist.add(uid)
        guardar_blacklist_global()
        # Banear en todos los servidores donde el bot está
        baneados = 0
        for g in bot.guilds:
            m = g.get_member(uid)
            if m and not es_owner(uid):
                try:
                    await g.ban(m, reason="Blacklist global", delete_message_days=0)
                    baneados += 1
                except Exception:
                    pass
        await ctx.send(embed=embed_ok(
            "⛔ Añadido a Blacklist Global",
            f"ID `{uid}` añadido.\nBaneado en **{baneados}** servidor(es) activos."
        ))
        await log_guild(bot, ctx.guild, "⛔ Blacklist Global — añadido",
                        f"ID `{uid}` añadido por **{ctx.author}**. Baneado en {baneados} srv.", color=0x8B0000)

    elif accion.lower() == "remove":
        if usuario is None:
            return await ctx.send(embed=embed_err("Error", "Indicá el ID."))
        try:
            uid = int(usuario)
        except ValueError:
            return await ctx.send(embed=embed_err("ID inválida", "Usá un ID numérico válido."))
        if uid not in global_blacklist:
            return await ctx.send(embed=embed_err("No encontrado", f"`{uid}` no está en la blacklist."))
        global_blacklist.discard(uid)
        guardar_blacklist_global()
        await ctx.send(embed=embed_ok("✅ Removido de Blacklist Global", f"ID `{uid}` removido."))

    elif accion.lower() == "list":
        if not global_blacklist:
            return await ctx.send(embed=embed_info("Blacklist vacía", "No hay usuarios en la blacklist global."))
        ids_list = sorted(global_blacklist)
        lineas   = [f"`{uid}`" for uid in ids_list[:30]]
        e = NexusEmbed(
            title=f"⛔ Blacklist Global ({len(global_blacklist)})",
            description="\n".join(lineas) + (f"\n... y {len(global_blacklist)-30} más" if len(global_blacklist) > 30 else ""),
            color=0x8B0000
        )
        e.set_footer(text=f"Acción actual: {GLOBAL_BLACKLIST_ACCION.upper()}")
        await ctx.send(embed=e)

    elif accion.lower() == "accion":
        if usuario not in ("ban", "kick", "warn"):
            return await ctx.send(embed=embed_err("Acción inválida", "Usá `ban`, `kick` o `warn`."))
        GLOBAL_BLACKLIST_ACCION = usuario
        await ctx.send(embed=embed_ok("Acción actualizada",
                                      f"Al detectar un usuario en blacklist se aplicará: **{usuario.upper()}**"))

    elif accion.lower() == "status":
        cfg = get_guild_cfg(ctx.guild.id)
        st  = "🟢 Activo" if cfg["blacklist_global"] else "🔴 Inactivo"
        await ctx.send(embed=embed_info(
            "⛔ Estado — Blacklist Global",
            f"Estado en este servidor: **{st}**\n"
            f"Total de IDs en blacklist: **{len(global_blacklist)}**\n"
            f"Acción: **{GLOBAL_BLACKLIST_ACCION.upper()}**\n\n"
            f"Activa/desactiva con `/seguridad blacklist_toggle on/off`"
        ))
    else:
        await ctx.send(embed=embed_err("Acción inválida",
                                       f"Usá: `add`, `remove`, `list`, `accion`, `status`"))

@bot.hybrid_command(name="blacklist_toggle")
@solo_owners()
async def cmd_blacklist_toggle(ctx, estado: str):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado.lower() == "on":
        cfg["blacklist_global"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("⛔ Blacklist Global activada",
                                      "Los usuarios en blacklist serán sancionados al unirse."))
    elif estado.lower() == "off":
        cfg["blacklist_global"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Blacklist Global desactivada",
                                      "Los usuarios en blacklist podrán unirse libremente a este servidor."))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

# ============================================================
# ══════ NUEVOS COMANDOS — ANTI-BOTS EXTERNOS ══════════════════
# ============================================================

@bot.hybrid_command(name="antibots")
@solo_owners()
async def cmd_antibots(ctx, estado: str = "status"):
    e,v=dashboard_card(ctx.guild,restricted=True)
    await ctx.send(embed=e,view=v,ephemeral=True)

@bot.hybrid_command(name="antibots_allow")
@solo_owners()
async def cmd_antibots_allow(ctx, bot_id: SnowflakeID):
    e,v=dashboard_card(ctx.guild,restricted=True)
    await ctx.send(embed=e,view=v,ephemeral=True)

@bot.hybrid_command(name="antibots_deny")
@solo_owners()
async def cmd_antibots_deny(ctx, bot_id: SnowflakeID):
    e,v=dashboard_card(ctx.guild,restricted=True)
    await ctx.send(embed=e,view=v,ephemeral=True)

@bot.hybrid_command(name="antibots_list")
@solo_owners()
async def cmd_antibots_list(ctx):
    cfg=get_guild_cfg(ctx.guild.id)
    ids=cfg.get('anti_bots_allowlist')
    if ids is None: ids=sorted(str(x) for x in bots_permitidos.get(ctx.guild.id,set()))
    e,v=dashboard_card(ctx.guild,restricted=True)
    e.add_field(name='Bots autorizados',value='\n'.join(f'`{x}`' for x in ids[:40]) or 'Ninguno',inline=False)
    await ctx.send(embed=e,view=v,ephemeral=True)

@bot.hybrid_command(name="antibots_kick")
@solo_owners()
async def cmd_antibots_kick(ctx, bot_id: SnowflakeID):
    """Expulsa manualmente un bot externo del servidor."""
    bot_member = ctx.guild.get_member(bot_id)
    if not bot_member:
        return await ctx.send(embed=embed_err("No encontrado", f"No hay ningún bot con ID `{bot_id}` en este servidor."))
    if not bot_member.bot:
        return await ctx.send(embed=embed_err("No es bot", f"`{bot_id}` no es un bot."))
    try:
        await ctx.guild.kick(bot_member, reason=f"Bot externo expulsado manualmente por {ctx.author}")
        await ctx.send(embed=embed_ok("✅ Bot expulsado", f"**{bot_member}** fue expulsado del servidor."))
        await log_guild(bot, ctx.guild, "🤖 Bot externo expulsado manualmente",
                        f"**{bot_member}** (`{bot_id}`) expulsado por **{ctx.author}**",
                        color=0xe74c3c)
    except Exception as e:
        await ctx.send(embed=embed_err("Error", f"No se pudo expulsar: {e}"))

# ============================================================
# ══════ NUEVOS COMANDOS — ANTI-ALTS MEJORADO ════════════════
# ============================================================

@bot.hybrid_command(name="antialts")
@solo_owners()
async def cmd_antialts(ctx, estado: str = "status"):
    cfg=get_guild_cfg(ctx.guild.id)
    if estado.lower() in ('on','off'):
        cfg['anti_alts']=estado.lower()=='on';guardar_guild_configs()
    await ctx.send(embed=embed_info('AntiAlts · Adaptativo',f"Estado: {'Activo' if cfg['anti_alts'] else 'Inactivo'}\nBajo: registro · Medio: cuarentena · Alto: kick con revisión del staff · Crítico: ban con ID confirmado por staff. Configura los roles y el canal en el dashboard."))

@bot.hybrid_command(name="antialts_umbral")
@solo_owners()
async def cmd_antialts_umbral(ctx, umbral: int):
    await ctx.send(embed=embed_info('AntiAlts adaptativo','El nuevo sistema usa señales y cuatro niveles; el umbral fijo ya no se aplica.'))

@bot.hybrid_command(name="antialts_accion")
@solo_owners()
async def cmd_antialts_accion(ctx, accion: str):
    await ctx.send(embed=embed_info('AntiAlts adaptativo','La respuesta depende del nivel de riesgo. Configura los roles y las cuentas confirmadas en el dashboard.'))

@bot.hybrid_command(name="antialts_historial")
@solo_owners()
async def cmd_antialts_historial(ctx):
    """Muestra el historial de alts detectados en esta sesión."""
    historial = alts_detectados.get(ctx.guild.id, [])
    if not historial:
        return await ctx.send(embed=embed_info("Sin historial", "No se detectaron alts en esta sesión."))
    lineas = []
    for entry in historial[-15:]:  # últimos 15
        lineas.append(
            f"**{entry['member_name']}** — {entry['nivel']} ({entry['puntos']}/100)"
        )
    e = NexusEmbed(
        title=f"🕵️ Historial Anti-Alts — {ctx.guild.name} ({len(historial)} total)",
        description="\n".join(lineas),
        color=0xe74c3c
    )
    e.set_footer(text="Mostrando los últimos 15 detectados esta sesión.")
    await ctx.send(embed=e)

# ============================================================
# ══════ NUEVOS COMANDOS — ANTI-SCAM ══════════════════════════
# ============================================================

@bot.hybrid_command(name="antiscam")
@solo_owners()
async def cmd_antiscam(ctx, estado: str = "status"):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado.lower() == "on":
        cfg["anti_scam"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok(
            "🎣 Anti-Scam activado",
            f"Se detectarán y eliminarán mensajes con patrones de estafa.\n"
            f"Acción actual: **{cfg['anti_scam_accion'].upper()}**\n"
            f"Cambiá la acción con `/seguridad antiscam_accion <delete/warn/mute/kick/ban>`"
        ))
    elif estado.lower() == "off":
        cfg["anti_scam"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Scam desactivado",
                                      "Ya no se filtrarán mensajes de scam automáticamente."))
    else:
        st = "🟢 Activo" if cfg["anti_scam"] else "🔴 Inactivo"
        await ctx.send(embed=embed_info(
            "🎣 Anti-Scam",
            f"Estado: **{st}**\n"
            f"Acción: **{cfg['anti_scam_accion'].upper()}**\n"
            "Detector local: texto, dominios y huellas de imágenes conocidas. Un enlace aislado no activa sanciones."
        ))

@bot.hybrid_command(name="antiscam_accion")
@solo_owners()
async def cmd_antiscam_accion(ctx, accion: str):
    """Configura la acción del Anti-Scam: delete | warn | mute | kick | ban"""
    if accion.lower() not in ("delete", "warn", "mute", "kick", "ban"):
        return await ctx.send(embed=embed_err("Acción inválida",
                                              "Usá: `delete`, `warn`, `mute`, `kick`, `ban`"))
    cfg = get_guild_cfg(ctx.guild.id)
    cfg["anti_scam_accion"] = accion.lower()
    guardar_guild_configs()
    await ctx.send(embed=embed_ok("Acción Anti-Scam actualizada",
                                  f"Al detectar scam se aplicará: **{accion.upper()}**"))

@bot.hybrid_command(name="antiscam_test")
@solo_owners()
async def cmd_antiscam_test(ctx, *, texto: str):
    """
    Prueba el detector de scam con un texto personalizado.
    Solo visible para owners, no toma ninguna acción.
    """
    resultado = analizar_scam(texto)
    color  = 0xe74c3c if resultado["es_scam"] else 0x2ecc71
    estado = "🚨 SCAM DETECTADO" if resultado["es_scam"] else "✅ Texto limpio"
    e = NexusEmbed(title=f"🎣 Anti-Scam Test — {estado}", color=color)
    e.add_field(name="Texto analizado", value=f"```{texto[:500]}```", inline=False)
    e.add_field(name="Puntaje", value=f"**{resultado['puntaje']}** / umbral: {SCAM_UMBRAL}", inline=True)
    e.add_field(name="Patrones encontrados", value=str(resultado["patrones"]), inline=True)
    e.add_field(name="¿Es scam?", value="Sí 🚨" if resultado["es_scam"] else "No ✅", inline=True)
    e.set_footer(text="Esto es solo una prueba, no se tomó ninguna acción.")
    await ctx.send(embed=e)

# ============================================================
#         COMANDOS DE MODERACIÓN — SOLO OWNERS
# ============================================================


async def moderation_slash(i,action,uid,reason,minutes):
    if not staff_allowed(i.user,i.guild):
        return await send_access_denied(i,'Solo administradores y propietarios pueden realizar esta acción.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:
        if action=='unban' and not str(uid).isdigit():
            matches=[x.user async for x in i.guild.bans(limit=None) if str(x.user).casefold()==str(uid).casefold() or x.user.name.casefold()==str(uid).casefold()]
            if len(matches)!=1: raise ValueError('No hay coincidencia única. Utiliza el ID de Discord.')
            uid=matches[0].id
        target=await perform(i.guild,i.user,action,uid,reason,minutes)
    except PermissionError as exc:
        return await send_access_denied(i,str(exc) or 'Permisos insuficientes.')
    except (ValueError,RuntimeError) as exc:
        return await themed_interaction_send(i,embed=embed_err('Acción no completada',str(exc)),ephemeral=True,followup=True)
    e=sanction_embed(i.guild,i.user,target,action,reason,minutes)
    await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none(),**auto_banner(e,i.guild,kind=KINDS[action],channel=i.channel))
    await log_guild(bot,i.guild,'Moderación · '+action,f'**Usuario:** {target.id} · **Staff:** {i.user.id}\n**Motivo:** {reason}',color=e.color.value,miembro=target)

async def moderation_context(ctx,action,uid,reason,minutes):
    try:
        if action=='unban' and not str(uid).isdigit():
            matches=[x.user async for x in ctx.guild.bans(limit=None) if str(x.user).casefold()==str(uid).casefold() or x.user.name.casefold()==str(uid).casefold()]
            if len(matches)!=1: raise ValueError('No hay coincidencia única. Utiliza el ID de Discord.')
            uid=matches[0].id
        target=await perform(ctx.guild,ctx.author,action,uid,reason,minutes)
    except PermissionError as exc:
        return await ctx.send(embed=access_denied(str(exc) or 'Permisos insuficientes.'),ephemeral=True)
    except (ValueError,RuntimeError) as exc:
        return await ctx.send(embed=embed_err('Acción no completada',str(exc)),ephemeral=True)
    e=sanction_embed(ctx.guild,ctx.author,target,action,reason,minutes)
    await ctx.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    await log_guild(bot,ctx.guild,'Moderación · '+action,f'**Usuario:** {target.id} · **Staff:** {ctx.author.id}\n**Motivo:** {reason}',color=e.color.value,miembro=target)

@bot.command(name="ban")
@solo_owners()
async def cmd_ban(ctx, miembro: discord.Member, *, razon: str = "Sin razón"):
    await moderation_context(ctx,'ban',miembro.id,razon,10)

@bot.tree.command(name="ban", description="Banea a un usuario del servidor")
@app_commands.describe(miembro="Usuario a banear", razon="Razón del ban")
async def slash_ban(interaction: discord.Interaction, miembro: discord.Member, razon: str = "Sin razón"):
    await moderation_slash(interaction,'ban',miembro.id,razon,10)


@bot.command(name="unban")
@solo_owners()
async def cmd_unban(ctx, *, usuario: str):
    await moderation_context(ctx,'unban',usuario,'Retirada manual',10)

@bot.tree.command(name="unban", description="Desbanea a un usuario por nombre o ID")
@app_commands.describe(usuario="Nombre exacto del usuario o su ID")
async def slash_unban(interaction: discord.Interaction, usuario: str):
    await moderation_slash(interaction,'unban',usuario,'Retirada manual',10)


@bot.command(name="kick")
@solo_owners()
async def cmd_kick(ctx, miembro: discord.Member, *, razon: str = "Sin razón"):
    await moderation_context(ctx,'kick',miembro.id,razon,10)

@bot.tree.command(name="kick", description="Expulsa a un usuario del servidor")
@app_commands.describe(miembro="Usuario a expulsar", razon="Razón de la expulsión")
async def slash_kick(interaction: discord.Interaction, miembro: discord.Member, razon: str = "Sin razón"):
    await moderation_slash(interaction,'kick',miembro.id,razon,10)


@bot.command(name="timeout", aliases=["to"])
@solo_owners()
async def cmd_timeout(ctx, miembro: discord.Member, minutos: int = 5, *, razon: str = "Sin razón"):
    await moderation_context(ctx,'timeout',miembro.id,razon,minutos)

@bot.tree.command(name="timeout", description="Aplica timeout a un usuario")
@app_commands.describe(miembro="Usuario", minutos="Duración en minutos", razon="Razón")
async def slash_timeout(interaction: discord.Interaction, miembro: discord.Member, minutos: int = 5, razon: str = "Sin razón"):
    await moderation_slash(interaction,'timeout',miembro.id,razon,minutos)


@bot.command(name="untimeout", aliases=["uto"])
@solo_owners()
async def cmd_untimeout(ctx, miembro: discord.Member):
    await moderation_context(ctx,'untimeout',miembro.id,'Retirada manual',10)

@bot.tree.command(name="untimeout", description="Remueve el timeout de un usuario")
@app_commands.describe(miembro="Usuario")
async def slash_untimeout(interaction: discord.Interaction, miembro: discord.Member):
    await moderation_slash(interaction,'untimeout',miembro.id,'Retirada manual',10)


@bot.command(name="warn", aliases=["advertir"])
@solo_owners()
async def cmd_warn(ctx, miembro: discord.Member, *, razon: str = "Sin razón"):
    if not ctx.guild or not staff_allowed(ctx.author,ctx.guild) or miembro.id==ctx.guild.owner_id or miembro.guild_permissions.administrator or (ctx.author.id!=ctx.guild.owner_id and miembro.top_role>=ctx.author.top_role) or not ctx.guild.me or miembro.top_role>=ctx.guild.me.top_role:
        return await ctx.send(embed=embed_err("Acceso restringido","No puedes advertir a ese usuario por permisos o jerarquía."),ephemeral=True)
    record_guild_warn(ctx.guild,miembro.id,{"razon": razon, "fecha": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M")})
    total = len(guild_warns(ctx.guild,miembro.id))
    try:
        await miembro.send(embed=embed_warn(f"Advertencia en {ctx.guild.name}", f"#{total} — {razon}"))
    except Exception:
        pass
    await ctx.send(embed=embed_ok("Advertencia", f"**{miembro}** advertido ({total} total).\nRazón: `{razon}`"))
    await log_guild(bot, ctx.guild, f"⚠️ Warn #{total}",
                    f"**{miembro}** warn de **{ctx.author}**\nRazón: {razon}", color=0xf39c12, miembro=miembro)
    if total >= 5:
        await miembro.ban(reason="5 advertencias")
        await ctx.send(embed=embed_warn("Ban automático", f"**{miembro}** baneado por 5 warns."))
    elif total >= 3:
        muted_role = await obtener_o_crear_muted_role(ctx.guild)
        await miembro.add_roles(muted_role, reason="3 advertencias")
        await ctx.send(embed=embed_warn("Mute automático", f"**{miembro}** silenciado por 3 warns."))

@bot.tree.command(name="warn", description="Advierte a un usuario")
@app_commands.describe(miembro="Usuario a advertir", razon="Razón")
async def slash_warn(interaction: discord.Interaction, miembro: discord.Member, razon: str = "Sin razón"):
    if not await slash_es_owner(interaction):
        return
    if not interaction.guild or not staff_allowed(interaction.user,interaction.guild) or miembro.id==interaction.guild.owner_id or miembro.guild_permissions.administrator or (interaction.user.id!=interaction.guild.owner_id and miembro.top_role>=interaction.user.top_role) or not interaction.guild.me or miembro.top_role>=interaction.guild.me.top_role:
        return await themed_interaction_send(interaction,embed=embed_err("Acceso restringido","No puedes advertir a ese usuario por permisos o jerarquía."),ephemeral=True)
    record_guild_warn(interaction.guild,miembro.id,{"razon": razon, "fecha": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M")})
    total = len(guild_warns(interaction.guild,miembro.id))
    try:
        await miembro.send(embed=embed_warn(f"Advertencia en {interaction.guild.name}", f"#{total} — {razon}"))
    except Exception:
        pass
    await themed_interaction_send(interaction, embed=embed_ok("Advertencia", f"**{miembro}** advertido ({total} total)."))
    await log_guild(bot, interaction.guild, f"⚠️ Warn #{total}",
                    f"**{miembro}** warn de **{interaction.user}**\nRazón: {razon}", color=0xf39c12, miembro=miembro)
    if total >= 5:
        await miembro.ban(reason="5 advertencias")
        await themed_interaction_send(interaction, followup=True, embed=embed_warn("Ban automático", f"**{miembro}** baneado."))
    elif total >= 3:
        muted_role = await obtener_o_crear_muted_role(interaction.guild)
        await miembro.add_roles(muted_role, reason="3 advertencias")
        await themed_interaction_send(interaction, followup=True, embed=embed_warn("Mute automático", f"**{miembro}** silenciado."))


@bot.hybrid_command(name="unwarn")
@solo_owners()
async def cmd_unwarn(ctx, miembro: discord.Member, numero: int = None):
    warns = guild_warns(ctx.guild,miembro.id)
    if not warns:
        return await ctx.send(embed=embed_err("Sin warns", f"**{miembro}** no tiene advertencias."))
    if numero is not None and not 1<=numero<=len(warns):return await ctx.send(embed=embed_err("Número inválido","Selecciona una advertencia existente."))
    if numero is None:
        guild_warns(ctx.guild,miembro.id).pop();guardar_guild_configs();_riesgo_cache.pop((ctx.guild.id,miembro.id),None)
        await ctx.send(embed=embed_ok("Warn removido", f"Último warn de **{miembro}** eliminado."))
    else:
        guild_warns(ctx.guild,miembro.id).pop(numero - 1);guardar_guild_configs();_riesgo_cache.pop((ctx.guild.id,miembro.id),None)
        await ctx.send(embed=embed_ok("Warn removido", f"Warn #{numero} de **{miembro}** eliminado."))


@bot.command(name="warns")
@solo_owners()
async def cmd_warns(ctx, miembro: discord.Member):
    warns = guild_warns(ctx.guild,miembro.id)
    if not warns:
        return await ctx.send(embed=embed_info("Sin warns", f"**{miembro}** no tiene advertencias."))
    lista = "\n".join([f"`{i+1}.` {w['fecha']} — {w['razon']}" for i, w in enumerate(warns)])
    await ctx.send(embed=embed_info(f"Warns de {miembro} ({len(warns)})", lista))

@bot.tree.command(name="warns", description="Ver advertencias de un usuario")
@app_commands.describe(miembro="Usuario")
async def slash_warns(interaction: discord.Interaction, miembro: discord.Member):
    if not await slash_es_owner(interaction):
        return
    warns = guild_warns(interaction.guild,miembro.id)
    if not warns:
        return await themed_interaction_send(interaction, embed=embed_info("Sin warns", f"**{miembro}** no tiene advertencias."), ephemeral=True)
    lista = "\n".join([f"`{i+1}.` {w['fecha']} — {w['razon']}" for i, w in enumerate(warns)])
    await themed_interaction_send(interaction, embed=embed_info(f"Warns de {miembro} ({len(warns)})", lista), ephemeral=True)


@bot.command(name="clearwarns")
@solo_owners()
async def cmd_clearwarns(ctx, miembro: discord.Member):
    clear_guild_warns(ctx.guild,miembro.id)
    await ctx.send(embed=embed_ok("Warns borrados", f"Advertencias de **{miembro}** borradas."))

@bot.tree.command(name="clearwarns", description="Borra todas las advertencias de un usuario")
@app_commands.describe(miembro="Usuario")
async def slash_clearwarns(interaction: discord.Interaction, miembro: discord.Member):
    if not await slash_es_owner(interaction):
        return
    clear_guild_warns(interaction.guild,miembro.id)
    await themed_interaction_send(interaction, embed=embed_ok("Warns borrados", f"Advertencias de **{miembro}** borradas."))


@bot.command(name="nick")
@solo_owners()
async def cmd_nick(ctx, miembro: discord.Member, *, nuevo: str = None):
    await miembro.edit(nick=nuevo, reason=f"Por {ctx.author}")
    await ctx.send(embed=embed_ok("Nick cambiado" if nuevo else "Nick reseteado",
                                  f"**{miembro}** → `{nuevo}`." if nuevo else f"Nick de **{miembro}** reseteado."))

@bot.tree.command(name="nick", description="Cambia o resetea el nick de un usuario")
@app_commands.describe(miembro="Usuario", nuevo="Nuevo nick (dejar vacío para resetear)")
async def slash_nick(interaction: discord.Interaction, miembro: discord.Member, nuevo: str = None):
    if not await slash_es_owner(interaction):
        return
    await miembro.edit(nick=nuevo, reason=f"Por {interaction.user}")
    await themed_interaction_send(interaction, embed=embed_ok(
        "Nick cambiado" if nuevo else "Nick reseteado",
        f"**{miembro}** → `{nuevo}`." if nuevo else f"Nick de **{miembro}** reseteado."))


@bot.hybrid_command(name="bans")
@solo_owners()
async def cmd_bans(ctx):
    banned = [e async for e in ctx.guild.bans()]
    if not banned:
        return await ctx.send(embed=embed_info("Sin bans", "No hay usuarios baneados."))
    lista = "\n".join([f"`{e.user}` (`{e.user.id}`) — {e.reason or 'Sin razón'}" for e in banned[:20]])
    await ctx.send(embed=embed_info(f"Bans ({len(banned)})", lista + ("\n..." if len(banned) > 20 else "")))


@bot.command(name="userinfo", aliases=["info", "whois"])
@solo_owners()
async def cmd_userinfo(ctx, miembro: discord.Member = None):
    miembro = miembro or ctx.author
    edad    = edad_cuenta(miembro)
    en_bl   = miembro.id in global_blacklist
    e = NexusEmbed(title=f"Info — {miembro}", color=miembro.color or 0x5865F2)
    e.set_thumbnail(url=miembro.display_avatar.url)
    e.add_field(name="ID", value=miembro.id, inline=True)
    e.add_field(name="Bot", value="Sí" if miembro.bot else "No", inline=True)
    e.add_field(name="Edad cuenta", value=f"{edad} días", inline=True)
    e.add_field(name="Creada", value=miembro.created_at.strftime("%d/%m/%Y"), inline=True)
    e.add_field(name="Se unió", value=miembro.joined_at.strftime("%d/%m/%Y") if miembro.joined_at else "?", inline=True)
    e.add_field(name="Warns", value=len(guild_warns(ctx.guild,miembro.id)), inline=True)
    e.add_field(name="Blacklist Global", value="⛔ SÍ" if en_bl else "✅ No", inline=True)
    roles = [r.mention for r in miembro.roles[1:]]
    e.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles) if roles else "Ninguno", inline=False)
    await ctx.send(embed=e)

@bot.tree.command(name="userinfo", description="Información de un usuario")
@app_commands.describe(miembro="Usuario (opcional)")
async def slash_userinfo(interaction: discord.Interaction, miembro: discord.Member = None):
    if not await slash_es_owner(interaction):
        return
    miembro = miembro or interaction.user
    edad    = edad_cuenta(miembro)
    en_bl   = miembro.id in global_blacklist
    e = NexusEmbed(title=f"Info — {miembro}", color=miembro.color or 0x5865F2)
    e.set_thumbnail(url=miembro.display_avatar.url)
    e.add_field(name="ID", value=miembro.id, inline=True)
    e.add_field(name="Bot", value="Sí" if miembro.bot else "No", inline=True)
    e.add_field(name="Edad cuenta", value=f"{edad} días", inline=True)
    e.add_field(name="Creada", value=miembro.created_at.strftime("%d/%m/%Y"), inline=True)
    e.add_field(name="Se unió", value=miembro.joined_at.strftime("%d/%m/%Y") if miembro.joined_at else "?", inline=True)
    e.add_field(name="Warns", value=len(guild_warns(interaction.guild,miembro.id)), inline=True)
    e.add_field(name="Blacklist Global", value="⛔ SÍ" if en_bl else "✅ No", inline=True)
    roles = [r.mention for r in miembro.roles[1:]]
    e.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles) if roles else "Ninguno", inline=False)
    await themed_interaction_send(interaction, embed=e, ephemeral=True)


@bot.hybrid_command(name="serverinfo", aliases=["server"])
@solo_owners()
async def cmd_serverinfo(ctx):
    g    = ctx.guild
    bots = sum(1 for m in g.members if m.bot)
    e = NexusEmbed(title=f"Info — {g.name}", color=0x5865F2)
    if g.icon:
        e.set_thumbnail(url=g.icon.url)
    e.add_field(name="ID", value=g.id, inline=True)
    e.add_field(name="Owner", value=str(g.owner), inline=True)
    e.add_field(name="Miembros", value=g.member_count, inline=True)
    e.add_field(name="Humanos", value=g.member_count - bots, inline=True)
    e.add_field(name="Bots", value=bots, inline=True)
    e.add_field(name="Canales", value=len(g.channels), inline=True)
    e.add_field(name="Roles", value=len(g.roles), inline=True)
    e.add_field(name="Creado", value=g.created_at.strftime("%d/%m/%Y"), inline=True)
    await ctx.send(embed=e)

# ============================================================
#         EMERGENCY / PANIC MODE  (POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="emergency", aliases=["panic", "modoemergencia"])
@solo_owners()
async def cmd_emergency(ctx, estado: str = "status"):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado.lower() in {'on','off'} and (cfg.get('raid_mode') and (estado.lower()=='on' or 'raid_defense_backup' in cfg) or ctx.guild.id in bot.defense.jobs):
        return await ctx.send(embed=NexusEmbed(title='AntiRaid activo',description='Desactiva AntiRaid y restaura sus canales antes de cambiar el modo emergencia.'))
    
    if estado.lower() == "on":
        guardar_permisos_servidor(ctx.guild)
        cfg["emergency_mode"] = True
        guardar_guild_configs()
        guardar_permisos_backup()

        canales_bloqueados = 0
        for ch in ctx.guild.text_channels:
            try:
                if not canal_es_privado(ch):
                    await ch.set_permissions(ctx.guild.default_role, send_messages=False, read_messages=False)
                    canales_bloqueados += 1
            except Exception:
                pass

        bots_expulsados = 0
        for member in ctx.guild.members:
            if member.bot and not es_owner(member.id):
                try:
                    await member.kick(reason="Modo emergencia activado")
                    bots_expulsados += 1
                except Exception:
                    pass

        # ── EMBED PROFESIONAL PARA ACTIVACIÓN ──
        embed = NexusEmbed(
            title="🛡️ **NEXUS GUARD**",
            description="```yaml\n🔴 MODO EMERGENCIA ACTIVADO 🔴\n```",
            color=0x8B0000,  # Rojo carmesí
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.set_author(name="🚨 EMERGENCY MODE", icon_url=bot.user.display_avatar.url)
        
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        else:
            embed.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/190/190411.png")
        
        # ── Estadísticas de la acción ──
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📊 **ACCIONES REALIZADAS**",
            value=(
                f"│\n"
                f"│ 🔒 **Canales bloqueados:** {canales_bloqueados}\n"
                f"│ 🤖 **Bots expulsados:** {bots_expulsados}\n"
                f"│ 👑 **Owners pueden hablar:** ✅\n"
                f"│ 🛡️ **Canales privados:** Intactos\n"
                f"│\n└─────────────────────────────────────┘"
            ),
            inline=False
        )
        
        # ── Medidas activadas ──
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ ⚡ **MEDIDAS ACTIVADAS**",
            value=(
                f"│\n"
                f"│ ✅ Bloqueo de canales públicos\n"
                f"│ ✅ Expulsión automática de bots\n"
                f"│ ✅ Restricción de mensajes (solo owners)\n"
                f"│ ✅ Anti-Nuke independiente (según configuración)\n"
                f"│ ✅ Backup de permisos guardado\n"
                f"│\n└─────────────────────────────────────┘"
            ),
            inline=False
        )
        
        # ── Instrucciones ──
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📌 **CÓMO DESACTIVAR**",
            value=(
                f"│\n"
                f"│ `/emergency off`\n"
                f"│\n"
                f"│ ⚠️ Al desactivar se restaurarán\n"
                f"│    automáticamente los permisos\n"
                f"│    originales del servidor.\n"
                f"│\n└─────────────────────────────────────┘"
            ),
            inline=False
        )
        
        # ── Footer con advertencia ──
        embed.set_footer(
            text="🛡️ NEXUS GUARD • Modo Emergencia | Acción irreversible hasta desactivar",
            icon_url=ctx.author.display_avatar.url
        )
        
        await ctx.send(embed=embed)
        await log_guild(bot, ctx.guild, "🚨 Modo Emergencia activado", f"Por {ctx.author}", color=0xe74c3c)

    elif estado.lower() == "off":
        cfg["emergency_mode"] = False
        guardar_guild_configs()
        await restaurar_permisos_servidor(ctx.guild)
        
        # ── EMBED PROFESIONAL PARA DESACTIVACIÓN ──
        embed = NexusEmbed(
            title="🛡️ **NEXUS GUARD**",
            description="```yaml\n✅ MODO EMERGENCIA DESACTIVADO\n```",
            color=0x2ecc71,  # Verde éxito
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.set_author(name="🔓 EMERGENCY MODE - OFF", icon_url=bot.user.display_avatar.url)
        
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        else:
            embed.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/190/190411.png")
        
        # ── Estado actual ──
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ ✅ **ESTADO ACTUAL**",
            value=(
                f"│\n"
                f"│ 🔓 **Servidor:** Normal\n"
                f"│ ✅ **Permisos:** Restaurados\n"
                f"│ 🔒 **Canales públicos:** Desbloqueados\n"
                f"│ 🤖 **Bots:** Pueden unirse nuevamente\n"
                f"│ 👑 **Owners/Usuarios:** Todos pueden hablar\n"
                f"│\n└─────────────────────────────────────┘"
            ),
            inline=False
        )
        
        # ── Resumen ──
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📊 **RESUMEN**",
            value=(
                f"│\n"
                f"│ ✅ Permisos originales restaurados\n"
                f"│ ✅ Servidor vuelve a la normalidad\n"
                f"│ ✅ Canales privados conservados\n"
                f"│ ✅ Anti-Nuke conserva su configuración\n"
                f"│\n└─────────────────────────────────────┘"
            ),
            inline=False
        )
        
        embed.set_footer(
            text="🛡️ NEXUS GUARD • Modo Normal",
            icon_url=ctx.author.display_avatar.url
        )
        
        await ctx.send(embed=embed)
        await log_guild(bot, ctx.guild, "Modo Emergencia desactivado", f"Por {ctx.author}", color=0x2ecc71)

    else:
        # ── EMBED PARA VER ESTADO ──
        st_estado = "🔴 **ACTIVO**" if cfg["emergency_mode"] else "🟢 **Inactivo**"
        color = 0xe74c3c if cfg["emergency_mode"] else 0x2ecc71
        
        embed = NexusEmbed(
            title="🛡️ **NEXUS GUARD**",
            description="```yaml\n📊 Estado del Modo Emergencia\n```",
            color=color,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.set_author(name="🚨 EMERGENCY MODE", icon_url=bot.user.display_avatar.url)
        
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📌 **ESTADO ACTUAL**",
            value=f"│\n│ {st_estado}\n│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        if cfg["emergency_mode"]:
            embed.add_field(
                name="┌─────────────────────────────────────┐\n│ ⚠️ **ADVERTENCIA**",
                value=(
                    f"│\n"
                    f"│ El servidor está en modo pánico.\n"
                    f"│ Usa `/emergency off`\n"
                    f"│ para desactivar y restaurar permisos.\n"
                    f"│\n└─────────────────────────────────────┘"
                ),
                inline=False
            )
        else:
            embed.add_field(
                name="┌─────────────────────────────────────┐\n│ ℹ️ **INFO**",
                value=(
                    f"│\n"
                    f"│ El modo emergencia está desactivado.\n"
                    f"│ Usa `/emergency on`\n"
                    f"│ para activarlo en caso de ataque.\n"
                    f"│\n└─────────────────────────────────────┘"
                ),
                inline=False
            )
        
        embed.set_footer(
            text="🛡️ NEXUS GUARD • Protección 24/7",
            icon_url=ctx.author.display_avatar.url
        )
        
        await ctx.send(embed=embed)
# ============================================================
#         ANTI-PALABRAS PROHIBIDAS  (LISTA POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="antipalabras")
@solo_owners()
async def cmd_antipalabras(ctx, estado: str = "status"):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado.lower() == "on":
        cfg["filtrar_palabras"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Filtro de palabras activado",
                                      f"Palabras en este servidor: {len(cfg['palabras_prohibidas'])} registradas."))
    elif estado.lower() == "off":
        cfg["filtrar_palabras"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Filtro de palabras desactivado", "Ya no se filtrarán palabras."))
    else:
        st = "🟢 Activo" if cfg["filtrar_palabras"] else "🔴 Inactivo"
        await ctx.send(embed=embed_info("Filtro de palabras",
                                        f"Estado: **{st}**\nPalabras en este servidor: {len(cfg['palabras_prohibidas'])}\n"
                                        f"Acción: `{cfg.get('accion_palabra','delete')}`"))

@bot.hybrid_command(name="antipalabras_add")
@solo_owners()
async def cmd_antipalabras_add(ctx, *, palabra: str):
    cfg = get_guild_cfg(ctx.guild.id)
    palabra_lower = palabra.lower()
    if palabra_lower in cfg["palabras_prohibidas"]:
        return await ctx.send(embed=embed_warn("Ya existe", f"`{palabra}` ya está en la lista de este servidor."))
    cfg["palabras_prohibidas"].append(palabra_lower)
    guardar_guild_configs()
    await ctx.send(embed=embed_ok("Palabra añadida", f"`{palabra}` será bloqueada en este servidor."))

@bot.hybrid_command(name="antipalabras_remove")
@solo_owners()
async def cmd_antipalabras_remove(ctx, *, palabra: str):
    cfg = get_guild_cfg(ctx.guild.id)
    palabra_lower = palabra.lower()
    if palabra_lower not in cfg["palabras_prohibidas"]:
        return await ctx.send(embed=embed_err("No encontrada", f"`{palabra}` no está en la lista de este servidor."))
    cfg["palabras_prohibidas"].remove(palabra_lower)
    guardar_guild_configs()
    await ctx.send(embed=embed_ok("Palabra eliminada", f"`{palabra}` ya no será bloqueada en este servidor."))

@bot.hybrid_command(name="antipalabras_list")
@solo_owners()
async def cmd_antipalabras_list(ctx):
    cfg = get_guild_cfg(ctx.guild.id)
    palabras = cfg["palabras_prohibidas"]
    if not palabras:
        return await ctx.send(embed=embed_info("Lista vacía", "No hay palabras en el filtro de este servidor."))
    paginas = []
    chunk   = []
    for i, p in enumerate(sorted(palabras), 1):
        chunk.append(f"`{i}.` {p}")
        if len(chunk) == 25:
            paginas.append("\n".join(chunk))
            chunk = []
    if chunk:
        paginas.append("\n".join(chunk))
    for idx, pagina in enumerate(paginas, 1):
        e = NexusEmbed(title=f"📋 Palabras prohibidas — {ctx.guild.name} ({len(palabras)})",
                          description=pagina, color=0xf39c12)
        e.set_footer(text=f"Página {idx}/{len(paginas)}")
        await ctx.send(embed=e)

# ============================================================
#         CAPTCHA  (POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="captcha")
@solo_owners()
async def cmd_captcha(ctx, estado: str = "status"):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado.lower() == "on":
        cfg["captcha"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok(
            "🔐 Captcha Activado",
            f"Nuevos miembros deberán verificarse con un código.\n"
            f"Al verificarse recibirán el rol **{CAPTCHA_ROL_NOMBRE}**."
        ))
        await log_guild(bot, ctx.guild, "🔐 Captcha activado", f"Por **{ctx.author}**.", color=0x2ecc71)
    elif estado.lower() == "off":
        cfg["captcha"] = False
        guardar_guild_configs()
        a_borrar = [key for key in captcha_pendiente if key[0]==ctx.guild.id]
        for key in a_borrar:
            del captcha_pendiente[key]
        await ctx.send(embed=embed_ok("🔓 Captcha desactivado", "Los nuevos miembros entran sin verificación."))
        await log_guild(bot, ctx.guild, "🔓 Captcha desactivado", f"Por **{ctx.author}**.", color=0xe67e22)
    else:
        st        = "🟢 Activo" if cfg["captcha"] else "🔴 Inactivo"
        pendientes = sum(1 for key in captcha_pendiente if key[0]==ctx.guild.id)
        await ctx.send(embed=embed_info("🔐 Estado Captcha",
                                        f"Estado: **{st}**\nVerificaciones pendientes: **{pendientes}**\n"
                                        f"Rol al verificar: **{CAPTCHA_ROL_NOMBRE}**"))

# ============================================================
#         SISTEMA DE NIVELES (XP)
# ============================================================

@bot.command(name="nivel", aliases=["rank", "xp"])
async def cmd_nivel(ctx, miembro: discord.Member = None):
    await _send_level(ctx, miembro or ctx.author, ctx.guild)

@bot.tree.command(name="nivel", description="Consulta tu nivel y tarjeta de experiencia")
@app_commands.guild_only()
@app_commands.describe(miembro="Miembro cuyo nivel quieres consultar")
async def slash_nivel(interaction: discord.Interaction, miembro: discord.Member = None):
    if not interaction.response.is_done():
        await interaction.response.defer(thinking=True)
    try:
        await _send_level(interaction.followup, miembro or interaction.user, interaction.guild)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Fallo /nivel guild=%s',interaction.guild_id)
        try:await interaction.followup.send('No se pudo cargar la tarjeta de nivel. Revisa la consola de NexusGuard.',ephemeral=True)
        except discord.HTTPException:pass

async def _send_level(ctx, miembro, guild):
    if guild is None:return await ctx.send('Este comando requiere un servidor.')
    from nexus_v14 import cfg as v14_cfg, rank_card
    if "levels" in v14_cfg(bot,guild):
        if not v14_cfg(bot,guild)["levels"].get("enabled"):return await ctx.send(embed=embed_info("Niveles desactivados","Configura niveles desde el dashboard."))
        return await rank_card(bot,ctx,miembro)
    uid     = miembro.id
    datos = xp_db.get(uid, {"xp": 0, "level": 0})
    xp_actual = max(0,int(datos.get("xp",0)))
    nivel = nivel_desde_xp(xp_actual)
 
    xp_actual_nivel  = xp_para_nivel(nivel)
    xp_siguiente     = xp_para_nivel(nivel + 1)
    xp_en_nivel      = xp_actual - xp_actual_nivel
    xp_para_subir    = xp_siguiente - xp_actual_nivel
    porcentaje       = (xp_en_nivel / xp_para_subir) if xp_para_subir > 0 else 1.0
    bloques          = int(porcentaje * 20)
    barra            = "█" * bloques + "░" * (20 - bloques)
 
    from nexus_v14 import send_rank_card
    from nexus_v14 import rank_position
    pos=rank_position(guild,xp_db,miembro.id,xp_actual)
    await send_rank_card(bot,ctx,miembro,xp_actual,nivel,pos,lower=xp_actual_nivel,upper=xp_siguiente)

@bot.hybrid_command(name="nivelset", description="Establece el nivel de un miembro (solo propietario del servidor)")
@commands.guild_only()
async def cmd_nivelset(ctx, miembro: discord.Member, nivel: int):
    if ctx.author.id!=ctx.guild.owner_id:
        return await ctx.send("Solo el propietario de este servidor puede usar /nivelset.",ephemeral=True)
    from nexus_v14 import set_level,rank_card
    try:old,xp=await set_level(bot,ctx.author,miembro,nivel)
    except (ValueError,PermissionError) as exc:return await ctx.send(str(exc),ephemeral=True)
    await log_guild(bot,ctx.guild,"Niveles · Ajuste manual",f"Responsable: {ctx.author.id} · Usuario: {miembro.id} · Nivel {old} → {nivel} · {xp:,} XP",color=0xD4AF37,miembro=miembro)
    await rank_card(bot,ctx,miembro)

# ============================================================
#         ECONOMÍA VIRTUAL
# ============================================================

@bot.hybrid_command(name="coins", aliases=["balance", "bal"])
async def cmd_coins(ctx, miembro: discord.Member = None):
    miembro = miembro or ctx.author
    eco     = await obtener_economia(miembro.id)
    coins, bank = int(eco.get('coins',0)), int(eco.get('bank',0) or 0)
    fmt = lambda n: f'{n:,}'.replace(',', '.')
    name = discord.utils.escape_markdown(miembro.display_name)
    e = NexusEmbed(title='✦ Tu cartera Nexus' if miembro.id==ctx.author.id else '✦ Cartera Nexus',
        description=f'> **ECONOMÍA VIRTUAL · PERFIL**\n\n**{name}** · Consulta tu saldo y recompensas.',color=0xD4AF37)
    e.set_author(name='NEXUSGUARD  /  COINS SYSTEM')
    e.set_thumbnail(url=miembro.display_avatar.url)
    e.add_field(name='Monedas disponibles',value=f'**{fmt(coins)}**',inline=True)
    e.add_field(name='Banco',value=f'**{fmt(bank)}**',inline=True)
    e.add_field(name='Patrimonio total',value=f'**{fmt(coins+bank)} monedas**',inline=False)
    e.add_field(name='Recompensas',value='`/daily` · Recompensa diaria\n`/work` · Gana más monedas',inline=False)
    e.set_footer(text='NexusGuard · Economía virtual · Nexus Studios')
    await ctx.send(embed=e,allowed_mentions=discord.AllowedMentions.none())

@bot.hybrid_command(name="daily")
async def cmd_daily(ctx):
    eco       = await obtener_economia(ctx.author.id)
    ahora     = datetime.now(timezone.utc)
    last_daily= eco.get("last_daily")
    if last_daily:
        last = datetime.fromisoformat(last_daily) if isinstance(last_daily, str) else last_daily
        if (ahora - last).total_seconds() < 86400:
            restante = timedelta(seconds=86400 - (ahora - last).total_seconds())
            horas    = int(restante.total_seconds() // 3600)
            minutos  = int((restante.total_seconds() % 3600) // 60)
            return await ctx.send(embed=embed_err("Ya reclamado", f"Vuelve en **{horas}h {minutos}m**."))
    eco["coins"]     += DAILY_COINS
    eco["last_daily"] = ahora.isoformat()
    guardar_datos("economy")
    await ctx.send(embed=embed_ok("Daily reclamado", f"Recibiste **{DAILY_COINS} monedas**!"))

@bot.hybrid_command(name="work")
async def cmd_work(ctx):
    eco      = await obtener_economia(ctx.author.id)
    ganancia = random.randint(WORK_MIN, WORK_MAX)
    eco["coins"] += ganancia
    guardar_datos("economy")
    trabajos = ["👨‍💻 programador", "👩‍🍳 chef", "🚚 repartidor", "📝 escritor", "🎨 artista", "🔧 mecánico"]
    trabajo  = random.choice(trabajos)
    await ctx.send(embed=embed_ok("💼 Trabajo completado", f"Trabajaste como {trabajo} y ganaste **{ganancia} monedas**!"))

@bot.hybrid_command(name="rob")
async def cmd_rob(ctx, miembro: discord.Member):
    if miembro.id == ctx.author.id:
        return await ctx.send(embed=embed_err("No puedes", "No puedes robarte a ti mismo."))
    if miembro.bot:
        return await ctx.send(embed=embed_err("No puedes", "No puedes robar a un bot."))
    eco_user   = await obtener_economia(ctx.author.id)
    eco_target = await obtener_economia(miembro.id)
    last_rob   = eco_user.get("last_rob")
    ahora      = datetime.now(timezone.utc)
    if last_rob:
        last = datetime.fromisoformat(last_rob) if isinstance(last_rob, str) else last_rob
        if (ahora - last).total_seconds() < ROB_COOLDOWN:
            restante = timedelta(seconds=ROB_COOLDOWN - (ahora - last).total_seconds())
            minutos  = int(restante.total_seconds() // 60)
            return await ctx.send(embed=embed_err("Espera", f"Puedes robar de nuevo en **{minutos} minutos**."))
    exito = random.randint(1, 100) <= 40
    if exito and eco_target["coins"] > 0:
        cantidad = min(random.randint(10, 100), eco_target["coins"] // 2)
        eco_user["coins"]    += cantidad
        eco_target["coins"]  -= cantidad
        await ctx.send(embed=embed_ok("🤞 Robo exitoso", f"Le robaste **{cantidad} monedas** a {miembro.mention}!"))
    else:
        perdida = random.randint(5, 50)
        eco_user["coins"] = max(0, eco_user["coins"] - perdida)
        await ctx.send(embed=embed_err("🚨 Robo fallido", f"Te atraparon y perdiste **{perdida} monedas**."))
    eco_user["last_rob"] = ahora.isoformat()
    guardar_datos("economy")

# ============================================================
#         GIVEAWAYS
# ============================================================

@bot.hybrid_command(name="giveaway")
@solo_owners()
async def cmd_giveaway(ctx, tiempo: str, ganadores: int, *, premio: str):
    unidades = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    try:
        cantidad = int(tiempo[:-1])
        unidad   = tiempo[-1].lower()
        segundos = cantidad * unidades.get(unidad, 60)
    except Exception:
        return await ctx.send(embed=embed_err("Formato inválido", "Ej: `10m`, `2h`, `1d`"))
    end_time = datetime.now(timezone.utc) + timedelta(seconds=segundos)
    embed_sorteo = NexusEmbed(
        title="🎉 **SORTEO** 🎉",
        description=(f"**Premio:** {premio}\n**Ganadores:** {ganadores}\n"
                     f"**Termina:** <t:{int(end_time.timestamp())}:R>\n\nReacciona con 🎉 para participar!"),
        color=0xf1c40f
    )
    msg = await ctx.send(embed=embed_sorteo)
    await msg.add_reaction("🎉")
    active_giveaways[msg.channel.id] = {
        "prize": premio, "end_time": end_time, "winners": ganadores,
        "entries": [], "message_id": msg.id
    }

@bot.event
async def on_raw_reaction_add(payload):
    if not getattr(bot,"nexus_initialized",False): return
    if payload.user_id == bot.user.id:
        return
    from nexus_premium_features import reaction as premium_reaction
    await premium_reaction(bot,payload)
    if not mantenimiento_activo:
        from nexus_community_plus import reaction
        try:await reaction(bot,payload)
        except Exception as exc:print(f'[Achievements] guild={payload.guild_id} error={type(exc).__name__}')
    for cid, giveaway in active_giveaways.items():
        if giveaway["message_id"] == payload.message_id:
            if str(payload.emoji) == "🎉":
                if payload.user_id not in giveaway["entries"]:
                    giveaway["entries"].append(payload.user_id)
            return
    if payload.message_id in active_polls:
        poll  = active_polls[payload.message_id]
        letras = ["🇦", "🇧", "🇨", "🇩", "🇪", "🇫", "🇬", "🇭", "🇮", "🇯"]
        emoji  = str(payload.emoji)
        if emoji in letras[:len(poll["options"])]:
            idx = letras.index(emoji)
            if "voters" not in poll:
                poll["voters"] = {}
            if payload.user_id not in poll["voters"]:
                poll["voters"][payload.user_id] = idx
                poll["votes"][idx] += 1

# ============================================================
#         POLLS / VOTACIONES
# ============================================================

@bot.event
async def on_raw_reaction_remove(payload):
    if getattr(bot,"nexus_initialized",False):
        from nexus_premium_features import reaction
        await reaction(bot,payload,remove=True)

@bot.hybrid_command(name="poll")
@solo_owners_o_admins()
async def cmd_poll(ctx, pregunta: str, *, opciones: str):
    opciones = [op.strip() for op in opciones.split("|") if op.strip()]
    if len(opciones) < 2:
        return await ctx.send(embed=embed_err("Error", "Mínimo 2 opciones."))
    if len(opciones) > 10:
        return await ctx.send(embed=embed_err("Error", "Máximo 10 opciones."))
    letras      = ["🇦", "🇧", "🇨", "🇩", "🇪", "🇫", "🇬", "🇭", "🇮", "🇯"]
    descripcion = f"**{pregunta}**\n\n"
    for i, opt in enumerate(opciones):
        descripcion += f"{letras[i]} {opt}\n"
    descripcion += "\nReacciona con la letra correspondiente para votar."
    embed_poll = NexusEmbed(title="📊 VOTACIÓN", description=descripcion, color=0x3498db)
    msg = await ctx.send(embed=embed_poll)
    for i in range(len(opciones)):
        await msg.add_reaction(letras[i])
    active_polls[msg.id] = {
        "question": pregunta, "options": list(opciones),
        "votes": [0] * len(opciones), "voters": {}, "author_id": ctx.author.id
    }

@bot.hybrid_command(name="endpoll")
@solo_owners()
async def cmd_endpoll(ctx, message_id: SnowflakeID):
    if message_id not in active_polls:
        return await ctx.send(embed=embed_err("No encontrada", "No hay votación con ese ID."))
    poll        = active_polls[message_id]
    resultados  = ""
    for i, (opt, votes) in enumerate(zip(poll["options"], poll["votes"])):
        resultados += f"**{opt}:** {votes} votos\n"
    embed = NexusEmbed(title="📊 Resultados de la votación",
                          description=f"**{poll['question']}**\n\n{resultados}", color=0x2ecc71)
    await ctx.send(embed=embed)
    del active_polls[message_id]

# ============================================================
#         AUTO-MENSAJES
# ============================================================

@bot.hybrid_command(name="automessage")
@solo_owners()
async def cmd_automessage(ctx, intervalo: int, *, mensaje: str):
    auto_messages[ctx.channel.id] = {
        "message": mensaje, "interval": intervalo,
        "next_post": datetime.now(timezone.utc) + timedelta(seconds=intervalo),
        "last_message_id": None
    }
    guardar_datos("auto_messages")
    await ctx.send(embed=embed_ok("Auto-mensaje configurado",
                                  f"Mensaje cada **{intervalo} segundos** en {ctx.channel.mention}"))

@bot.hybrid_command(name="stopautomessage")
@solo_owners()
async def cmd_stopautomessage(ctx):
    if ctx.channel.id in auto_messages:
        del auto_messages[ctx.channel.id]
        guardar_datos("auto_messages")
        await ctx.send(embed=embed_ok("Auto-mensaje detenido", f"Ya no hay auto-mensaje en {ctx.channel.mention}"))
    else:
        await ctx.send(embed=embed_err("No hay", "No hay auto-mensaje en este canal."))

# ============================================================
#         FAQs
# ============================================================

from nexus_guild_legacy import rows as local_records, next_id as local_next_id

@bot.hybrid_command(name="faq")
async def cmd_faq(ctx, tag: str = None):
    if not ctx.guild: return await ctx.send(embed=embed_err("Servidor requerido", "Usa este comando en un servidor."))
    records=local_records(get_guild_cfg(ctx.guild.id),'faq')
    if not tag:
        return await ctx.send(embed=embed_info("Preguntas frecuentes", "\n".join(f"**{f['tag']}** — {f['title']}" for f in records)[:3500] or 'Todavía no hay FAQs en este servidor.'))
    for faq in records:
        if faq['tag'].casefold()==tag.casefold():
            return await ctx.send(embed=NexusEmbed(title=faq['title'],description=faq['description'],color=0xD4AF60))
    await ctx.send(embed=embed_err("FAQ no encontrada", f"No hay FAQ con tag `{tag}` en este servidor."))

@bot.hybrid_command(name="faq_add")
@solo_owners_o_admins()
async def cmd_faq_add(ctx, tag: str, titulo: str, *, descripcion: str):
    if not ctx.guild:return
    if not (1<=len(tag)<=50 and 1<=len(titulo)<=200 and 1<=len(descripcion)<=3500):return await ctx.send(embed=embed_err('Datos inválidos','Revisa los límites de texto.'))
    records=local_records(get_guild_cfg(ctx.guild.id),'faq')
    if any(f['tag']==tag.casefold() for f in records) or len(records)>=100:return await ctx.send(embed=embed_err('No se pudo añadir','Etiqueta duplicada o límite de 100 FAQs.'))
    records.append(dict(tag=tag.casefold(),title=titulo,description=descripcion,author_id=ctx.author.id));guardar_guild_configs()
    await ctx.send(embed=embed_ok('FAQ añadida',f'`{tag}` · {titulo}'))

@bot.hybrid_command(name="faq_remove")
@solo_owners_o_admins()
async def cmd_faq_remove(ctx, tag: str):
    if not ctx.guild:return
    records=local_records(get_guild_cfg(ctx.guild.id),'faq')
    for idx,f in enumerate(records):
        if f['tag']==tag.casefold():
            records.pop(idx);guardar_guild_configs();return await ctx.send(embed=embed_ok('FAQ eliminada',f'`{tag}`'))
    await ctx.send(embed=embed_err('FAQ no encontrada','No existe en este servidor.'))

# ============================================================
#         TICKETS
# ============================================================

@bot.hybrid_command(name="ticket")
async def cmd_ticket(ctx, *, motivo: str = "Sin motivo"):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'Tickets')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")

@bot.hybrid_command(name="ticket_close")
async def cmd_ticket_close(ctx):
    from nexus_ticket_archive import is_ticket,close_ticket,owner_id
    if ctx.guild and is_ticket(ctx.channel,ctx.guild):
        cfg=bot.v12_get_cfg(ctx.guild.id)
        if ctx.author.id==owner_id(ctx.channel) and cfg.get('v12_tickets',{}).get('reviews_channel') and getattr(bot,'v12_ticket_rating_view',None):
            prompt='¿Deseas valorar la atención que recibiste? Elige de 1 a 5 estrellas o cierra sin valorar.'
            view=bot.v12_ticket_rating_view(ctx.channel,ctx.author.id)
            if ctx.interaction:return await ctx.interaction.response.send_message(prompt,view=view,ephemeral=True)
            return await ctx.send(prompt,view=view,allowed_mentions=discord.AllowedMentions.none())
        try:await close_ticket(bot,ctx.channel,ctx.author)
        except (ValueError,PermissionError) as exc:return await ctx.send(embed=embed_err('Ticket no cerrado',str(exc)),ephemeral=True)
        except discord.HTTPException:return await ctx.send(embed=embed_err('Ticket no cerrado','Discord no completó el archivo o cierre.'),ephemeral=True)
        return
    if ctx.channel.id not in active_tickets:
        return await ctx.send(embed=embed_err("No es ticket", "Este canal no es un ticket."))
    ticket  = active_tickets[ctx.channel.id]
    user_id = ticket["user_id"]
    if ctx.author.id != user_id and not es_owner(ctx.author.id) and ctx.author.id not in admin_bot_db:
        return await ctx.send(embed=embed_err("Sin permiso", "Solo el autor del ticket o admin pueden cerrarlo."))
    await ctx.send(embed=embed_warn("Ticket cerrado", "Este ticket será eliminado en 5 segundos..."))
    await asyncio.sleep(5)
    await ctx.channel.delete()
    del active_tickets[ctx.channel.id]

# ============================================================
#   SISTEMA DE TICKETS AVANZADO (CON BOTONES Y AUTO-CIERRE)
#   REEMPLAZA TODO el sistema de tickets anterior
# ============================================================

import asyncio
from datetime import datetime, timedelta, timezone

# Configuración de tickets avanzados
ticket_config = {}  # {guild_id: {"category": id, "support_role": id, "transcripts": channel_id, "auto_close_minutes": int}}
active_tickets_advanced = {}  # {ticket_id: {"channel_id": id, "user_id": id, "created_at": datetime, "last_activity": datetime, "transcript": []}}

# Nueva: Configuración de auto-cierre (por defecto 5 minutos de inactividad)
AUTO_CLOSE_MINUTES_DEFAULT = 5
TRANSCRIPTS_FOLDER = "transcripts"
os.makedirs(TRANSCRIPTS_FOLDER, exist_ok=True)

# ──────────────────────────────────────────────────────────
#  PANEL DE TICKETS CON BOTONES (MEJORADO)
# ──────────────────────────────────────────────────────────
class TicketPanelView(discord.ui.View):
    """Vista con botones para crear diferentes tipos de tickets"""
    def __init__(self, guild_id: int):
        super().__init__(timeout=None)  # Sin timeout, permanente
        self.guild_id = guild_id
    
    @discord.ui.button(label="🎫 Soporte General", style=discord.ButtonStyle.primary, custom_id="ticket_general", row=0, emoji="🎫")
    async def ticket_general(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.crear_ticket(interaction, "Soporte General", "🔵")
    
    @discord.ui.button(label="🚨 Reportar Usuario", style=discord.ButtonStyle.danger, custom_id="ticket_report", row=0, emoji="🚨")
    async def ticket_report(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.crear_ticket(interaction, "Reporte de Usuario", "🔴")
    
    @discord.ui.button(label="💡 Sugerencia", style=discord.ButtonStyle.success, custom_id="ticket_suggestion", row=0, emoji="💡")
    async def ticket_suggestion(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.crear_ticket(interaction, "Sugerencia", "🟢")
    
    @discord.ui.button(label="🔒 Cerrar Todos Mis Tickets", style=discord.ButtonStyle.secondary, custom_id="ticket_close_all", row=1, emoji="🔒")
    async def close_all_tickets(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cerrar_tickets_usuario(interaction)
    
    async def crear_ticket(self, interaction: discord.Interaction, tipo: str, emoji: str):
        guild = interaction.guild
        user = interaction.user
        
        # Verificar si ya tiene ticket abierto
        tickets_activos = []
        for ticket_id, data in active_tickets_advanced.items():
            if data["user_id"] == user.id and data["guild_id"] == guild.id and data["status"] == "open":
                tickets_activos.append(f"<#{data['channel_id']}>")
        
        if tickets_activos:
            return await interaction.response.send_message(
                embed=embed_err("❌ Ya tienes tickets abiertos", 
                               f"Tienes {len(tickets_activos)} ticket(s) abierto(s): {', '.join(tickets_activos)}\n\n"
                               f"Cierra tus tickets actuales antes de abrir uno nuevo."),
                ephemeral=True
            )
        
        # Obtener o crear categoría de tickets
        config = ticket_config.get(guild.id, {})
        category_id = config.get("category")
        category = guild.get_channel(category_id) if category_id else None
        
        if not category:
            category = discord.utils.get(guild.categories, name="🎫 TICKETS")
            if not category:
                category = await guild.create_category("🎫 TICKETS")
            if guild.id not in ticket_config:
                ticket_config[guild.id] = {}
            ticket_config[guild.id]["category"] = category.id
        
        # Crear canal de ticket
        ticket_num = len([c for c in category.channels if c.name.startswith("ticket-")]) + 1
        channel_name = f"ticket-{user.name[:15]}-{ticket_num}"
        
        # Permisos
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True, embed_links=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        
        # Añadir rol de soporte si existe
        support_role_id = config.get("support_role")
        if support_role_id:
            support_role = guild.get_role(support_role_id)
            if support_role:
                overwrites[support_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        
        # Owners y admins del bot
        for uid in config.OWNER_IDS:
            owner = guild.get_member(uid)
            if owner:
                overwrites[owner] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        
        ticket_channel = await category.create_text_channel(channel_name, overwrites=overwrites)
        
        # Configuración de auto-cierre
        auto_close_minutes = config.get("auto_close_minutes", AUTO_CLOSE_MINUTES_DEFAULT)
        
        # Embed del ticket con botones de control
        embed_ticket = NexusEmbed(
            title=f"{emoji} {tipo} - Ticket #{ticket_num}",
            description=f"**👤 Usuario:** {user.mention}\n**🆔 ID:** {user.id}\n\n"
                       f"📝 **Describe tu problema/sugerencia con detalle.**\n\n"
                       f"*El equipo de soporte te atenderá pronto.*\n\n"
                       f"⏰ **Este ticket se cerrará automáticamente después de {auto_close_minutes} minutos de inactividad.**",
            color=0x2ecc71,
            timestamp=datetime.now(timezone.utc)
        )
        embed_ticket.set_footer(text=f"Ticket #{ticket_num} | Usa los botones para gestionar")
        
        # Vista con botones de control
        view = TicketControlView(ticket_num, user.id, auto_close_minutes)
        
        await ticket_channel.send(embed=embed_ticket, view=view, **auto_banner(embed_ticket,guild,kind="support",channel=ticket_channel))
        await ticket_channel.send(f"{user.mention} {support_role.mention if support_role_id else ''}", delete_after=1)
        
        # Guardar en memoria
        ticket_id = f"{guild.id}_{ticket_num}"
        active_tickets_advanced[ticket_id] = {
            "channel_id": ticket_channel.id,
            "user_id": user.id,
            "guild_id": guild.id,
            "tipo": tipo,
            "numero": ticket_num,
            "created_at": datetime.now(timezone.utc),
            "last_activity": datetime.now(timezone.utc),
            "status": "open",
            "transcript": []
        }
        
        await interaction.response.send_message(
            embed=embed_ok("✅ Ticket creado", f"Tu ticket: {ticket_channel.mention}\n\n"
                         f"📌 **El ticket se cerrará automáticamente después de {auto_close_minutes} minutos sin actividad.**\n"
                         f"🔒 Usa el botón 🔒 Cerrar Ticket cuando termines."),
            ephemeral=True
        )
        
        # Log
        await log_guild(bot, guild, f"🎫 Nuevo ticket - {tipo}", 
                       f"**{user}** abrió ticket #{ticket_num}\n⏰ Auto-cierre: {auto_close_minutes} min", 
                       color=0x2ecc71)
        
        # Iniciar tarea de auto-cierre
        asyncio.create_task(self.auto_close_task(ticket_id, auto_close_minutes))
    
    async def auto_close_task(self, ticket_id: str, minutos: int):
        """Tarea que cierra el ticket después de X minutos de inactividad"""
        await asyncio.sleep(minutos * 60)
        
        if ticket_id not in active_tickets_advanced:
            return
        
        ticket = active_tickets_advanced[ticket_id]
        if ticket["status"] != "open":
            return
        
        # Verificar inactividad
        last_activity = ticket.get("last_activity", ticket["created_at"])
        now = datetime.now(timezone.utc)
        inactivity_minutes = (now - last_activity).total_seconds() / 60
        
        if inactivity_minutes >= minutos:
            # Cerrar automáticamente
            channel = bot.get_channel(ticket["channel_id"])
            if channel:
                await self.cerrar_ticket_auto(channel, ticket)
    
    async def cerrar_ticket_auto(self, channel, ticket):
        """Cierra el ticket automáticamente por inactividad"""
        try:
            # Generar transcript
            transcript = await self.generar_transcript(channel, ticket)
            transcript_file = discord.File(transcript, filename=f"transcript_auto_{ticket['numero']}_{ticket['user_id']}.txt")
            
            # Enviar al canal de logs
            log_channel_id = getattr(general_log_channel(channel.guild),"id",None)
            if log_channel_id:
                log_channel = channel.guild.get_channel(log_channel_id)
                if log_channel:
                    await log_channel.send(
                        embed=embed_warn(f"📝 Ticket #{ticket['numero']} cerrado automáticamente", 
                                       f"**Usuario:** <@{ticket['user_id']}>\n"
                                       f"**Tipo:** {ticket['tipo']}\n"
                                       f"**Motivo:** Inactividad de {AUTO_CLOSE_MINUTES_DEFAULT} minutos\n"
                                       f"**Creado:** {ticket['created_at'].strftime('%d/%m/%Y %H:%M')}"),
                        file=transcript_file
                    )
            
            # Notificar al usuario
            user = channel.guild.get_member(ticket["user_id"])
            if user:
                try:
                    await user.send(
                        embed=embed_warn(f"Ticket #{ticket['numero']} cerrado automáticamente", 
                                       f"Tu ticket en **{channel.guild.name}** ha sido cerrado por inactividad.\n\n"
                                       f"Si necesitas ayuda, abre un nuevo ticket."),
                        file=transcript_file
                    )
                except:
                    pass
            
            # Mensaje en el canal antes de eliminar
            await channel.send(embed=embed_warn("🔒 Cerrando ticket automáticamente", 
                                               f"Este ticket se cierra por inactividad de {AUTO_CLOSE_MINUTES_DEFAULT} minutos."))
            await asyncio.sleep(3)
            
            # Actualizar estado
            ticket["status"] = "closed_auto"
            
            # Eliminar canal
            await channel.delete()
            
            # Limpiar de memoria
            del active_tickets_advanced[f"{channel.guild.id}_{ticket['numero']}"]
            
        except Exception as e:
            print(f"Error cerrando ticket automáticamente: {e}")
    
    async def cerrar_tickets_usuario(self, interaction: discord.Interaction):
        """Cierra todos los tickets abiertos de un usuario"""
        user = interaction.user
        guild = interaction.guild
        
        tickets_a_cerrar = []
        for ticket_id, data in active_tickets_advanced.items():
            if data["user_id"] == user.id and data["guild_id"] == guild.id and data["status"] == "open":
                tickets_a_cerrar.append(data)
        
        if not tickets_a_cerrar:
            return await interaction.response.send_message(
                embed=embed_info("Sin tickets", "No tienes tickets abiertos."),
                ephemeral=True
            )
        
        await interaction.response.send_message(
            embed=embed_warn("🔄 Cerrando tickets", f"Cerrando {len(tickets_a_cerrar)} ticket(s)..."),
            ephemeral=True
        )
        
        for ticket in tickets_a_cerrar:
            channel = guild.get_channel(ticket["channel_id"])
            if channel:
                # Obtener la vista y cerrar
                ticket_view = TicketControlView(ticket["numero"], user.id, AUTO_CLOSE_MINUTES_DEFAULT)
                await ticket_view.cerrar_ticket_manual(channel, user, "Cierre manual por usuario")
                await asyncio.sleep(1)  # Pequeña pausa entre cierres
    
    async def generar_transcript(self, channel, data):
        """Genera un transcript del ticket mejorado"""
        import io
        
        transcript_lines = [
            "=" * 80,
            f"📋 TRANSCRIPT DE TICKET - {channel.guild.name}",
            "=" * 80,
            f"🎫 Ticket #: {data['numero']}",
            f"👤 Usuario: {data['user_id']}",
            f"📌 Tipo: {data['tipo']}",
            f"📅 Creado: {data['created_at'].strftime('%d/%m/%Y %H:%M:%S')}",
            f"🕐 Cerrado: {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M:%S')}",
            f"📊 Estado: {data['status'].upper()}",
            "=" * 80,
            "",
            "💬 HISTORIAL DE MENSAJES:",
            "-" * 40
        ]
        
        async for msg in channel.history(limit=200, oldest_first=True):  
            if not msg.author.bot or msg.author.id == bot.user.id:
                timestamp = msg.created_at.strftime("%H:%M:%S")
                author_name = msg.author.name
                if msg.author.bot:
                    author_name = f"🤖 {author_name}"
                
                transcript_lines.append(f"[{timestamp}] {author_name}: {msg.content[:500] if msg.content else '[Sin texto]'}")
                
                if msg.attachments:
                    for att in msg.attachments:
                        transcript_lines.append(f"  📎 Archivo adjunto: {att.url}")
                
                if msg.embeds:
                    transcript_lines.append(f"  🖼️ Embed enviado (no se puede transcriptar completamente)")
        
        transcript_lines.extend([
            "",
            "=" * 80,
            f"✅ Fin del transcript - Ticket #{data['numero']}",
            f"📌 Generado por NEXUS GUARD",
            "=" * 80
        ])
        
        transcript_buffer = io.BytesIO("\n".join(transcript_lines).encode('utf-8'))
        return transcript_buffer

class TicketControlView(discord.ui.View):
    """Vista con botones de control dentro del ticket"""
    def __init__(self, ticket_num: int, user_id: int, auto_close_minutes: int):
        super().__init__(timeout=None)
        self.ticket_num = ticket_num
        self.user_id = user_id
        self.auto_close_minutes = auto_close_minutes
    
    @discord.ui.button(label="🔒 Cerrar Ticket", style=discord.ButtonStyle.danger, custom_id="close_ticket", emoji="🔒", row=0)
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Cierra el ticket manualmente"""
        if interaction.user.id != self.user_id and not await slash_es_owner_o_admin(interaction):
            # Verificar si es miembro del equipo de soporte
            guild = interaction.guild
            config = ticket_config.get(guild.id, {})
            support_role_id = config.get("support_role")
            
            if not (support_role_id and guild.get_role(support_role_id) in interaction.user.roles):
                return await interaction.response.send_message(
                    embed=embed_err("❌ Sin permiso", "Solo el creador del ticket o el equipo de soporte pueden cerrarlo."),
                    ephemeral=True
                )
        
        await self.cerrar_ticket_manual(interaction.channel, interaction.user, f"Cierre manual por {interaction.user.name}")
        await interaction.response.send_message(embed=embed_ok("✅ Ticket cerrado", "El ticket se cerrará en breve."), ephemeral=True)
    
    @discord.ui.button(label="📝 Renombrar Ticket", style=discord.ButtonStyle.secondary, custom_id="rename_ticket", emoji="✏️", row=0)
    async def rename_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Permite renombrar el ticket (solo staff)"""
        if not await slash_es_owner_o_admin(interaction):
            return await interaction.response.send_message(
                embed=embed_err("❌ Sin permiso", "Solo el equipo de soporte puede renombrar tickets."),
                ephemeral=True
            )
        
        # Modal para renombrar
        modal = TicketRenameModal(self.ticket_num)
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="📋 Transcript", style=discord.ButtonStyle.secondary, custom_id="transcript_ticket", emoji="📋", row=1)
    async def transcript_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Genera y envía el transcript del ticket"""
        if not await slash_es_owner_o_admin(interaction):
            # También permitir al creador
            if interaction.user.id != self.user_id:
                return await interaction.response.send_message(
                    embed=embed_err("❌ Sin permiso", "Solo el creador o el equipo de soporte pueden solicitar el transcript."),
                    ephemeral=True
                )
        
        await interaction.response.defer(ephemeral=True)
        
        # Buscar el ticket
        ticket_id = f"{interaction.guild.id}_{self.ticket_num}"
        if ticket_id not in active_tickets_advanced:
            return await interaction.followup.send(embed=embed_err("Error", "Ticket no encontrado."), ephemeral=True)
        
        ticket = active_tickets_advanced[ticket_id]
        
        # Generar transcript
        panel = TicketPanelView(interaction.guild.id)
        transcript = await panel.generar_transcript(interaction.channel, ticket)
        transcript_file = discord.File(transcript, filename=f"transcript_ticket_{self.ticket_num}.txt")
        
        await interaction.followup.send(embed=embed_ok("📋 Transcript generado", "Aquí está el transcript de este ticket."), 
                                       file=transcript_file, ephemeral=True)
    
    @discord.ui.button(label="⏰ Extender Tiempo", style=discord.ButtonStyle.primary, custom_id="extend_ticket", emoji="⏰", row=1)
    async def extend_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Extiende el tiempo de auto-cierre (solo staff)"""
        if not await slash_es_owner_o_admin(interaction):
            return await interaction.response.send_message(
                embed=embed_err("❌ Sin permiso", "Solo el equipo de soporte puede extender el tiempo."),
                ephemeral=True
            )
        
        # Actualizar última actividad para resetear el contador
        ticket_id = f"{interaction.guild.id}_{self.ticket_num}"
        if ticket_id in active_tickets_advanced:
            active_tickets_advanced[ticket_id]["last_activity"] = datetime.now(timezone.utc)
            await interaction.response.send_message(
                embed=embed_ok("⏰ Tiempo extendido", f"El contador de inactividad se ha reiniciado. El ticket se cerrará después de {self.auto_close_minutes} minutos sin actividad."),
                ephemeral=True
            )
            
            # Notificar en el canal
            await interaction.channel.send(embed=embed_info("⏰ Tiempo extendido", 
                                                          f"El equipo de soporte ha reiniciado el contador de inactividad. El ticket se cerrará después de {self.auto_close_minutes} minutos sin actividad."))
    
    async def cerrar_ticket_manual(self, channel, user, motivo):
        """Cierra el ticket manualmente"""
        ticket_id = f"{channel.guild.id}_{self.ticket_num}"
        if ticket_id not in active_tickets_advanced:
            return
        
        ticket = active_tickets_advanced[ticket_id]
        ticket["status"] = "closed_manual"
        
        # Generar transcript
        panel = TicketPanelView(channel.guild.id)
        transcript = await panel.generar_transcript(channel, ticket)
        transcript_file = discord.File(transcript, filename=f"transcript_manual_{self.ticket_num}_{ticket['user_id']}.txt")
        
        # Enviar al canal de logs
        log_channel_id = getattr(general_log_channel(channel.guild),"id",None)
        if log_channel_id:
            log_channel = channel.guild.get_channel(log_channel_id)
            if log_channel:
                await log_channel.send(
                    embed=embed_info(f"📝 Ticket #{self.ticket_num} cerrado manualmente", 
                                   f"**Usuario:** <@{ticket['user_id']}>\n"
                                   f"**Tipo:** {ticket['tipo']}\n"
                                   f"**Cerrado por:** {user.mention}\n"
                                   f"**Motivo:** {motivo}\n"
                                   f"**Creado:** {ticket['created_at'].strftime('%d/%m/%Y %H:%M')}"),
                    file=transcript_file
                )
        
        # Notificar al usuario
        owner = channel.guild.get_member(ticket["user_id"])
        if owner and owner.id != user.id:
            try:
                await owner.send(
                    embed=embed_info(f"Ticket #{self.ticket_num} cerrado", 
                                   f"Tu ticket en **{channel.guild.name}** ha sido cerrado por {user.mention}.\n\n"
                                   f"**Motivo:** {motivo}\n"
                                   f"Gracias por contactarnos."),
                    file=transcript_file
                )
            except:
                pass
        
        # Mensaje en el canal antes de eliminar
        await channel.send(embed=embed_warn("🔒 Cerrando ticket", f"Este ticket será eliminado en 5 segundos.\n**Motivo:** {motivo}"))
        await asyncio.sleep(5)
        await channel.delete()
        
        # Limpiar de memoria
        del active_tickets_advanced[ticket_id]

class TicketRenameModal(discord.ui.Modal, title="Renombrar Ticket"):
    """Modal para renombrar el ticket"""
    def __init__(self, ticket_num: int):
        super().__init__(timeout=60)
        self.ticket_num = ticket_num
        
        self.new_name = discord.ui.TextInput(
            label="Nuevo nombre del ticket",
            placeholder="Ej: ticket-soporte-urgente",
            required=True,
            max_length=50
        )
        self.add_item(self.new_name)
    
    async def on_submit(self, interaction: discord.Interaction):
        new_name = self.new_name.value.lower().replace(" ", "-")
        # Limpiar caracteres no permitidos
        new_name = re.sub(r'[^a-z0-9\-]', '', new_name)
        
        try:
            await interaction.channel.edit(name=f"ticket-{new_name[:30]}")
            await interaction.response.send_message(
                embed=embed_ok("✏️ Ticket renombrado", f"Nuevo nombre: `{interaction.channel.name}`"),
                ephemeral=True
            )
        except Exception as e:
            await interaction.response.send_message(
                embed=embed_err("Error", f"No se pudo renombrar: {str(e)[:100]}"),
                ephemeral=True
            )

# ──────────────────────────────────────────────────────────
#  COMANDOS DE CONFIGURACIÓN DE TICKETS
# ──────────────────────────────────────────────────────────

@bot.hybrid_command(name="setticket")
@solo_owners()
async def cmd_setticket(ctx, opcion: str, valor: str = None):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'Tickets')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")

# Actualizar la última actividad cuando alguien escribe en el ticket
@bot.event
async def on_message_ticket_activity(message):
    """Actualiza la última actividad del ticket cuando alguien escribe"""
    if not message.guild:
        return
    
    # Buscar si el canal es un ticket activo
    for ticket_id, ticket in active_tickets_advanced.items():
        if ticket["channel_id"] == message.channel.id and ticket["status"] == "open":
            ticket["last_activity"] = datetime.now(timezone.utc)
            break

# ============================================================
#         REPORTES
# ============================================================

@bot.hybrid_command(name="report")
async def cmd_report(ctx, usuario: discord.Member, *, razon: str):
    if not ctx.guild:return
    records=local_records(get_guild_cfg(ctx.guild.id),"reports")
    if len(records)>=1000:return await ctx.send(embed=embed_err("Límite de reportes", "Contacta al staff."))
    evidence  = []
    async for msg in ctx.channel.history(limit=20):
        if msg.author.id == usuario.id:
            evidence.append(f"{msg.author.name}: {msg.content[:100]}")
    if len(records)>=1000:return await ctx.send(embed=embed_err("Límite de reportes", "Contacta al staff."))
    report_id=local_next_id(records)
    records.append({
        "id": report_id, "user_id": ctx.author.id, "target_id": usuario.id,
        "reason": razon, "evidence": "\n".join(evidence[-5:]),
        "status": "pending", "timestamp": datetime.now(timezone.utc).isoformat()
    })
    guardar_guild_configs()
    from nexus_audit_logs import staff_channel
    canal_log = general_log_channel(ctx.guild)
    if not staff_channel(ctx.guild,canal_log):canal_log=None
    if canal_log:
        await canal_log.send(embed=embed_warn(
            "📢 Nuevo reporte",
            f"**Reporte #{report_id}**\n**Reportado:** {usuario.mention}\n"
            f"**Razón:** {razon}\n**Por:** {ctx.author.mention}"
        ))
    await ctx.send(embed=embed_ok("Reporte enviado", f"Reporte #{report_id} enviado."))

@bot.hybrid_command(name="reportes")
@solo_owners_o_admins()
async def cmd_reportes(ctx):
    if not ctx.guild:return
    pendientes = [r for r in local_records(get_guild_cfg(ctx.guild.id),"reports") if r["status"] == "pending"]
    if not pendientes:
        return await ctx.send(embed=embed_info("Sin reportes", "No hay reportes pendientes."))
    lineas = []
    for r in pendientes[:10]:
        usuario   = ctx.guild.get_member(r["target_id"])
        reportero = ctx.guild.get_member(r["user_id"])
        lineas.append(f"**#{r['id']}** | {usuario.mention if usuario else r['target_id']}\n"
                      f"↳ {r['reason'][:50]} | Por: {reportero.mention if reportero else r['user_id']}")
    e = NexusEmbed(title=f"📋 Reportes pendientes ({len(pendientes)})", description="\n".join(lineas), color=0xf39c12)
    e.set_footer(text=f"Usa /comunidad resolver <id>")
    await ctx.send(embed=e)

@bot.hybrid_command(name="resolver")
@solo_owners_o_admins()
async def cmd_resolver(ctx, reporte_id: int):
    if not ctx.guild:return
    for r in local_records(get_guild_cfg(ctx.guild.id),"reports"):
        if r["id"] == reporte_id:
            r["status"] = "resolved"
            guardar_guild_configs()
            await ctx.send(embed=embed_ok("Reporte resuelto", f"Reporte #{reporte_id} marcado como resuelto."))
            return
    await ctx.send(embed=embed_err("No encontrado", f"No hay reporte con ID {reporte_id}."))

# ============================================================
#         APELACIONES (MEJORADO CON EMBEDS PROFESIONALES)
# ============================================================

apelaciones_cooldown = {}  # {user_id: datetime}
APELACION_COOLDOWN_HORAS = 32

@bot.command(name="apelar")
async def cmd_apelar(ctx, guild_id: SnowflakeID = None, *, texto: str = None):
    # Si se usa en un servidor, redirigir al DM
    if ctx.guild:
        try:
            await ctx.message.delete()
        except Exception:
            pass
        
        embed_redirect = NexusEmbed(
            title="📨 **SISTEMA DE APELACIONES**",
            description="```yaml\nPara apelar un ban, debes hacerlo por mensaje privado.\n```",
            color=0x3498db,
            timestamp=datetime.now(timezone.utc)
        )
        embed_redirect.add_field(
            name="📝 **Instrucciones**",
            value=f"```\n!apelar <ID del servidor> <tu razón>\n```\n"
                  f"**Ejemplo:** `/apelar 123456789 Fui baneado injustamente`\n\n"
                  f"💡 **No compartas información sensible** en la apelación.",
            inline=False
        )
        embed_redirect.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
        await ctx.author.send(embed=embed_redirect)
        return

    if not guild_id or not texto:
        embed_error = NexusEmbed(
            title="❌ **USO INCORRECTO**",
            description="```yaml\nFormato del comando de apelación\n```",
            color=0xe74c3c,
            timestamp=datetime.now(timezone.utc)
        )
        embed_error.add_field(
            name="📝 **Sintaxis correcta**",
            value=f"```\n!apelar <ID del servidor> <tu razón>\n```\n"
                  f"**Ejemplo:** `/apelar 123456789 Fui baneado injustamente`\n\n"
                  f"🔍 **¿Cómo encontrar el ID del servidor?**\n"
                  f"Activa el modo desarrollador en Discord →\n"
                  f"Botón derecho en el servidor → Copiar ID",
            inline=False
        )
        embed_error.set_footer(text="NEXUS GUARD • Ayuda", icon_url=bot.user.display_avatar.url)
        return await ctx.send(embed=embed_error)

    # ── VERIFICAR COOLDOWN ────────────────────────────────
    ahora = datetime.now(timezone.utc)
    ultima = apelaciones_cooldown.get(ctx.author.id)
    if ultima:
        transcurrido = (ahora - ultima).total_seconds() / 3600
        if transcurrido < APELACION_COOLDOWN_HORAS:
            restante = APELACION_COOLDOWN_HORAS - transcurrido
            horas    = int(restante)
            minutos  = int((restante - horas) * 60)
            
            embed_cooldown = NexusEmbed(
                title="⏳ **COOLDOWN ACTIVO**",
                description="```yaml\nDebes esperar antes de enviar otra apelación.\n```",
                color=0xf39c12,
                timestamp=datetime.now(timezone.utc)
            )
            embed_cooldown.add_field(
                name="🕐 **Tiempo restante**",
                value=f"```\n{horas} horas y {minutos} minutos\n```",
                inline=False
            )
            embed_cooldown.add_field(
                name="💡 **Consejo**",
                value="Puedes preparar tu apelación mientras esperas.\n"
                      "Sé claro, respetuoso y proporciona toda la información necesaria.",
                inline=False
            )
            embed_cooldown.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
            return await ctx.send(embed=embed_cooldown)

    guild = bot.get_guild(guild_id)
    if not guild:
        embed_error = NexusEmbed(
            title="❌ **SERVIDOR NO ENCONTRADO**",
            description="```yaml\nNo se encontró el servidor con ese ID.\n```",
            color=0xe74c3c,
            timestamp=datetime.now(timezone.utc)
        )
        embed_error.add_field(
            name="🔍 **Posibles causas**",
            value="• El ID del servidor es incorrecto\n"
                  "• El bot no está en ese servidor\n"
                  "• El servidor ya no existe",
            inline=False
        )
        embed_error.add_field(
            name="💡 **Solución**",
            value="Verifica el ID del servidor y vuelve a intentarlo.\n"
                  "Si el problema persiste, contacta a un administrador.",
            inline=False
        )
        embed_error.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
        return await ctx.send(embed=embed_error)

    global appeal_counter
    appeal_counter += 1
    
    # Guardar apelación con más detalles
    appeals_db.append({
        "id": appeal_counter,
        "user_id": ctx.author.id,
        "user_name": str(ctx.author),
        "user_discriminator": ctx.author.discriminator,
        "guild_id": guild_id,
        "guild_name": guild.name,
        "appeal_text": texto,
        "status": "pending",
        "timestamp": ahora.isoformat(),
        "user_avatar": str(ctx.author.display_avatar.url)
    })
    guardar_datos("appeals")

    # ── REGISTRAR COOLDOWN ────────────────────────────────
    apelaciones_cooldown[ctx.author.id] = ahora

    # ── EMBED DE CONFIRMACIÓN PARA EL USUARIO ─────────────
    embed_confirmacion = NexusEmbed(
        title="✅ **APELACIÓN ENVIADA**",
        description="```yaml\nTu apelación ha sido registrada correctamente.\n```",
        color=0x2ecc71,
        timestamp=datetime.now(timezone.utc)
    )
    embed_confirmacion.set_thumbnail(url=ctx.author.display_avatar.url)
    embed_confirmacion.add_field(
        name="📋 **Detalles de la apelación**",
        value=f"┌─────────────────────────────────────┐\n"
              f"│ 🆔 **ID:** #{appeal_counter}\n"
              f"│ 🌐 **Servidor:** {guild.name}\n"
              f"│ 📅 **Fecha:** {ahora.strftime('%d/%m/%Y %H:%M:%S')}\n"
              f"│ 👤 **Usuario:** {ctx.author}\n"
              f"└─────────────────────────────────────┘",
        inline=False
    )
    embed_confirmacion.add_field(
        name="📝 **Tu mensaje**",
        value=f"```\n{texto[:300]}{'...' if len(texto) > 300 else ''}\n```",
        inline=False
    )
    embed_confirmacion.add_field(
        name="⏰ **Próxima apelación**",
        value=f"Podrás enviar otra apelación en **{APELACION_COOLDOWN_HORAS} horas**.",
        inline=True
    )
    embed_confirmacion.add_field(
        name="📌 **Estado actual**",
        value="🟡 **Pendiente de revisión**",
        inline=True
    )
    embed_confirmacion.set_footer(
        text="NEXUS GUARD • Sistema de Apelaciones | Recibirás una respuesta cuando sea revisada",
        icon_url=bot.user.display_avatar.url
    )
    await ctx.send(embed=embed_confirmacion)

    # ── NOTIFICAR A LOS OWNERS (EMBED MEJORADO) ────────────
    for owner_id in config.OWNER_IDS:
        try:
            owner = await bot.fetch_user(owner_id)
            embed_notificacion = NexusEmbed(
                title="📢 **NUEVA APELACIÓN**",
                description=f"```yaml\nSe ha recibido una nueva apelación en {guild.name}\n```",
                color=0xf39c12,
                timestamp=datetime.now(timezone.utc)
            )
            embed_notificacion.set_thumbnail(url=ctx.author.display_avatar.url)
            embed_notificacion.add_field(
                name="👤 **Usuario**",
                value=f"┌─────────────────────────────────────┐\n"
                      f"│ 📛 **Nombre:** {ctx.author}\n"
                      f"│ 🆔 **ID:** `{ctx.author.id}`\n"
                      f"│ 📅 **Creación:** {ctx.author.created_at.strftime('%d/%m/%Y')}\n"
                      f"└─────────────────────────────────────┘",
                inline=False
            )
            embed_notificacion.add_field(
                name="🌐 **Servidor**",
                value=f"┌─────────────────────────────────────┐\n"
                      f"│ 📛 **Nombre:** {guild.name}\n"
                      f"│ 🆔 **ID:** `{guild.id}`\n"
                      f"│ 👑 **Owner:** {guild.owner}\n"
                      f"└─────────────────────────────────────┘",
                inline=False
            )
            embed_notificacion.add_field(
                name="📝 **Mensaje de apelación**",
                value=f"```\n{texto[:500]}{'...' if len(texto) > 500 else ''}\n```",
                inline=False
            )
            embed_notificacion.add_field(
                name="🎫 **Comandos rápidos**",
                value=f"┌─────────────────────────────────────┐\n"
                      f"│ ✅ `/comunidad aprobar {appeal_counter}` - Aprobar\n"
                      f"│ ❌ `/comunidad denegar {appeal_counter}` - Denegar\n"
                      f"│ 👁️ `/comunidad verapelacion {appeal_counter}` - Ver detalles\n"
                      f"└─────────────────────────────────────┘",
                inline=False
            )
            embed_notificacion.set_footer(
                text=f"NEXUS GUARD • Apelación #{appeal_counter}",
                icon_url=guild.icon.url if guild.icon else None
            )
            await owner.send(embed=embed_notificacion)
        except Exception:
            pass

    # ── CANAL DE LOGS DEL SERVIDOR ─────────────────────────
    canal_id = getattr(general_log_channel(guild),"id",None)
    if canal_id:
        canal = guild.get_channel(canal_id)
        if canal:
            embed_log = NexusEmbed(
                title="📢 **NUEVA APELACIÓN**",
                description=f"```yaml\nSe ha recibido una nueva apelación\n```",
                color=0xf39c12,
                timestamp=datetime.now(timezone.utc)
            )
            embed_log.set_thumbnail(url=ctx.author.display_avatar.url)
            embed_log.add_field(
                name="👤 **Usuario**",
                value=f"**{ctx.author}** (`{ctx.author.id}`)",
                inline=True
            )
            embed_log.add_field(
                name="🎫 **ID Apelación**",
                value=f"`#{appeal_counter}`",
                inline=True
            )
            embed_log.add_field(
                name="📝 **Mensaje**",
                value=f"```\n{texto[:300]}{'...' if len(texto) > 300 else ''}\n```",
                inline=False
            )
            embed_log.set_footer(text=f"NEXUS GUARD • {guild.name}", icon_url=guild.icon.url if guild.icon else None)
            await canal.send(embed=embed_log)


@bot.hybrid_command(name="apelaciones")
@solo_owners()
async def cmd_apelaciones(ctx):
    pendientes = [a for a in appeals_db if a["status"] == "pending"]
    
    if not pendientes:
        embed = NexusEmbed(
            title="📋 **APELACIONES PENDIENTES**",
            description="```yaml\nNo hay apelaciones pendientes de revisión.\n```",
            color=0x2ecc71,
            timestamp=datetime.now(timezone.utc)
        )
        embed.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
        return await ctx.send(embed=embed)
    
    embed = NexusEmbed(
        title="📋 **APELACIONES PENDIENTES**",
        description=f"```yaml\nTotal: {len(pendientes)} apelación(es) esperando revisión\n```",
        color=0xf39c12,
        timestamp=datetime.now(timezone.utc)
    )
    
    for i, a in enumerate(pendientes[:10], 1):
        fecha = datetime.fromisoformat(a["timestamp"]).strftime("%d/%m/%Y %H:%M")
        embed.add_field(
            name=f"┌─────────────────────────────────────┐\n│ 🎫 **Apelación #{a['id']}**",
            value=f"│\n"
                  f"│ 👤 **Usuario:** {a['user_name']}\n"
                  f"│ 🆔 **ID:** `{a['user_id']}`\n"
                  f"│ 🌐 **Servidor:** {a.get('guild_name', a['guild_id'])}\n"
                  f"│ 📅 **Fecha:** {fecha}\n"
                  f"│ 📝 **Mensaje:** {a['appeal_text'][:100]}{'...' if len(a['appeal_text']) > 100 else ''}\n"
                  f"│\n└─────────────────────────────────────┘",
            inline=False
        )
    
    if len(pendientes) > 10:
        embed.set_footer(text=f"Mostrando 10 de {len(pendientes)} apelaciones | Usa /comunidad aprobar <id> o /comunidad denegar <id>")
    else:
        embed.set_footer(text="Usa /comunidad aprobar <id> o /comunidad denegar <id> para gestionar", icon_url=bot.user.display_avatar.url)
    
    await ctx.send(embed=embed)


@bot.hybrid_command(name="aprobar")
@solo_owners()
async def cmd_aprobar(ctx, apelacion_id: int):
    for a in appeals_db:
        if a["id"] == apelacion_id and a["status"] == "pending":
            a["status"] = "approved"
            guardar_datos("appeals")
            guild = bot.get_guild(a.get("guild_id", ctx.guild.id))
            
            # ── EMBED DE APROBACIÓN PARA EL STAFF ──────────────
            embed_confirm = NexusEmbed(
                title="✅ **APELACIÓN APROBADA**",
                description=f"```yaml\nApelación #{apelacion_id} aprobada correctamente\n```",
                color=0x2ecc71,
                timestamp=datetime.now(timezone.utc)
            )
            embed_confirm.add_field(
                name="👤 **Usuario**",
                value=f"{a['user_name']} (`{a['user_id']}`)",
                inline=True
            )
            embed_confirm.add_field(
                name="🌐 **Servidor**",
                value=guild.name if guild else "Desconocido",
                inline=True
            )
            embed_confirm.add_field(
                name="✅ **Acción**",
                value="Usuario desbaneado",
                inline=True
            )
            
            try:
                user = await bot.fetch_user(a["user_id"])
                if guild:
                    await guild.unban(user, reason=f"Apelación #{apelacion_id} aprobada por {ctx.author}")
                
                # ── EMBED PARA EL USUARIO ──────────────────────
                embed_user = NexusEmbed(
                    title="✅ **APELACIÓN APROBADA**",
                    description=f"```yaml\nTu apelación ha sido revisada y APROBADA\n```",
                    color=0x2ecc71,
                    timestamp=datetime.now(timezone.utc)
                )
                embed_user.set_thumbnail(url=bot.user.display_avatar.url)
                embed_user.add_field(
                    name="📋 **Detalles**",
                    value=f"┌─────────────────────────────────────┐\n"
                          f"│ 🆔 **ID Apelación:** #{apelacion_id}\n"
                          f"│ 🌐 **Servidor:** {guild.name if guild else 'el servidor'}\n"
                          f"│ 👑 **Aprobada por:** {ctx.author}\n"
                          f"│ 📅 **Fecha:** {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M:%S')}\n"
                          f"└─────────────────────────────────────┘",
                    inline=False
                )
                embed_user.add_field(
                    name="🎉 **¡Bienvenido de nuevo!**",
                    value="Por favor, lee las reglas del servidor y compórtate adecuadamente.\n"
                          "¡Disfruta tu estancia!",
                    inline=False
                )
                embed_user.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
                await user.send(embed=embed_user)
                
                embed_confirm.add_field(name="📨 **Notificación**", value="✅ Enviada al usuario", inline=True)
                await ctx.send(embed=embed_confirm)
                
            except Exception as ex:
                embed_confirm.add_field(name="⚠️ **Error**", value=f"No se pudo desbanear: {str(ex)[:100]}", inline=False)
                await ctx.send(embed=embed_confirm)
            return
    
    # ── SI NO SE ENCONTRÓ LA APELACIÓN ──────────────────────
    embed_error = NexusEmbed(
        title="❌ **APELACIÓN NO ENCONTRADA**",
        description=f"```yaml\nNo hay apelación pendiente con ID {apelacion_id}\n```",
        color=0xe74c3c,
        timestamp=datetime.now(timezone.utc)
    )
    embed_error.add_field(
        name="💡 **Sugerencia**",
        value="Verifica el ID de la apelación con `/comunidad apelaciones`",
        inline=False
    )
    embed_error.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
    await ctx.send(embed=embed_error)


@bot.hybrid_command(name="denegar")
@solo_owners()
async def cmd_denegar(ctx, apelacion_id: int, *, razon: str = "Sin razón"):
    for a in appeals_db:
        if a["id"] == apelacion_id and a["status"] == "pending":
            a["status"] = "denied"
            a["denied_reason"] = razon
            a["denied_by"] = ctx.author.id
            a["denied_at"] = datetime.now(timezone.utc).isoformat()
            guardar_datos("appeals")
            
            user = await bot.fetch_user(a["user_id"])
            
            # ── EMBED PARA EL USUARIO ──────────────────────────
            embed_user = NexusEmbed(
                title="❌ **APELACIÓN DENEGADA**",
                description=f"```yaml\nTu apelación ha sido revisada y DENEGADA\n```",
                color=0xe74c3c,
                timestamp=datetime.now(timezone.utc)
            )
            embed_user.set_thumbnail(url=bot.user.display_avatar.url)
            embed_user.add_field(
                name="📋 **Detalles**",
                value=f"┌─────────────────────────────────────┐\n"
                      f"│ 🆔 **ID Apelación:** #{apelacion_id}\n"
                      f"│ 🌐 **Servidor:** {a.get('guild_name', a['guild_id'])}\n"
                      f"│ 👑 **Revisada por:** {ctx.author}\n"
                      f"│ 📅 **Fecha:** {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M:%S')}\n"
                      f"└─────────────────────────────────────┘",
                inline=False
            )
            embed_user.add_field(
                name="📝 **Razón de la denegación**",
                value=f"```\n{razon}\n```",
                inline=False
            )
            embed_user.add_field(
                name="💡 **Recomendación**",
                value="Puedes volver a apelar después de **32 horas**.\n"
                      "Asegúrate de leer y respetar las reglas del servidor.\n\n"
                      "⚠️ Apelaciones repetidas sin fundamento pueden resultar\n"
                      "en la imposibilidad de volver a apelar.",
                inline=False
            )
            embed_user.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
            
            if user:
                try:
                    await user.send(embed=embed_user)
                except Exception:
                    pass
            
            # ── EMBED DE CONFIRMACIÓN PARA EL STAFF ────────────
            embed_confirm = NexusEmbed(
                title="❌ **APELACIÓN DENEGADA**",
                description=f"```yaml\nApelación #{apelacion_id} denegada correctamente\n```",
                color=0xe74c3c,
                timestamp=datetime.now(timezone.utc)
            )
            embed_confirm.add_field(
                name="👤 **Usuario**",
                value=f"{a['user_name']} (`{a['user_id']}`)",
                inline=True
            )
            embed_confirm.add_field(
                name="📝 **Razón**",
                value=f"```{razon[:100]}```",
                inline=True
            )
            embed_confirm.add_field(
                name="📨 **Notificación**",
                value="✅ Enviada al usuario" if user else "⚠️ No se pudo notificar",
                inline=True
            )
            await ctx.send(embed=embed_confirm)
            return
    
    # ── SI NO SE ENCONTRÓ LA APELACIÓN ──────────────────────
    embed_error = NexusEmbed(
        title="❌ **APELACIÓN NO ENCONTRADA**",
        description=f"```yaml\nNo hay apelación pendiente con ID {apelacion_id}\n```",
        color=0xe74c3c,
        timestamp=datetime.now(timezone.utc)
    )
    embed_error.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
    await ctx.send(embed=embed_error)


# ── COMANDO ADICIONAL: VER DETALLES DE APELACIÓN ───────────
@bot.hybrid_command(name="verapelacion")
@solo_owners()
async def cmd_ver_apelacion(ctx, apelacion_id: int):
    """Ver detalles completos de una apelación específica"""
    
    for a in appeals_db:
        if a["id"] == apelacion_id:
            fecha = datetime.fromisoformat(a["timestamp"]).strftime("%d/%m/%Y %H:%M:%S")
            
            # Estados con emojis
            estados = {
                "pending": "🟡 **Pendiente**",
                "approved": "✅ **Aprobada**",
                "denied": "❌ **Denegada**"
            }
            estado = estados.get(a["status"], "❓ Desconocido")
            
            embed = NexusEmbed(
                title=f"🎫 **APELACIÓN #{apelacion_id}**",
                description=f"```yaml\nDetalles completos de la apelación\n```",
                color=0x3498db,
                timestamp=datetime.now(timezone.utc)
            )
            
            embed.add_field(
                name="👤 **Usuario**",
                value=f"┌─────────────────────────────────────┐\n"
                      f"│ 📛 **Nombre:** {a['user_name']}\n"
                      f"│ 🆔 **ID:** `{a['user_id']}`\n"
                      f"│ 🌐 **Servidor:** {a.get('guild_name', a['guild_id'])}\n"
                      f"│ 📅 **Enviada:** {fecha}\n"
                      f"└─────────────────────────────────────┘",
                inline=False
            )
            
            embed.add_field(
                name="📝 **Mensaje de apelación**",
                value=f"```\n{a['appeal_text']}\n```",
                inline=False
            )
            
            embed.add_field(
                name="📌 **Estado actual**",
                value=estado,
                inline=True
            )
            
            if a["status"] == "denied":
                embed.add_field(
                    name="📝 **Razón de denegación**",
                    value=f"```\n{a.get('denied_reason', 'No especificada')}\n```",
                    inline=True
                )
                if a.get("denied_by"):
                    embed.add_field(
                        name="👑 **Denegada por**",
                        value=f"ID: `{a['denied_by']}`",
                        inline=True
                    )
            
            embed.set_footer(text="NEXUS GUARD • Sistema de Apelaciones", icon_url=bot.user.display_avatar.url)
            await ctx.send(embed=embed)
            return
    
    embed_error = NexusEmbed(
        title="❌ **APELACIÓN NO ENCONTRADA**",
        description=f"```yaml\nNo existe una apelación con ID {apelacion_id}\n```",
        color=0xe74c3c
    )
    await ctx.send(embed=embed_error)
# ============================================================
#         DIVERSIÓN
# ============================================================

@bot.hybrid_command(name="8ball", aliases=["8b"])
async def cmd_8ball(ctx, *, pregunta: str):
    respuestas = [
        "Sí", "No", "Tal vez", "Definitivamente sí", "Claro que no",
        "Pregunta más tarde", "No puedo decirte ahora", "Sí, sin duda",
        "Las probabilidades son buenas", "Muy dudoso", "Mi respuesta es no",
        "Lo veo posible", "Concéntrate y pregunta de nuevo"
    ]
    embed = NexusEmbed(
        title="🎱 8Ball",
        description=f"Pregunta: {pregunta}\n\nRespuesta: **{random.choice(respuestas)}**",
        color=0x2ecc71
    )
    await ctx.send(embed=embed)

@bot.hybrid_command(name="memes", description="Recibe un meme o descubre páginas de memes")
async def cmd_memes(ctx, categoria: str = ''):
    from nexus_memes import send_meme, CATEGORIES, recommend
    if categoria.casefold().strip() in ('paginas','páginas','web','webs'):
        return await recommend(ctx,(get_guild_cfg(ctx.guild.id) if ctx.guild else {}).get('memes_mode','embed'))
    cfg=get_guild_cfg(ctx.guild.id) if ctx.guild else {}
    category=categoria.casefold().strip() or cfg.get('memes_category') or 'mix'
    if category not in CATEGORIES:return await ctx.send('Categorías: mix, wholesome, animals, gaming o paginas.',ephemeral=True)
    if ctx.interaction and not ctx.interaction.response.is_done():await ctx.defer()
    if not await send_meme(ctx,ctx.author,category,cfg.get('memes_mode','embed')):
        await ctx.send('No se pudo enviar el meme. Intenta nuevamente en unos segundos.',ephemeral=True)

# ============================================================
#         SETLOG / UNSETLOG / LOGSTATUS
# ============================================================

@bot.hybrid_command(name="setlog")
@solo_owners()
async def cmd_setlog(ctx, canal: discord.TextChannel = None):
    destino = canal or ctx.channel
    from nexus_audit_logs import staff_channel, configured_notice
    if not staff_channel(ctx.guild, destino, ctx.author):
        return await ctx.send(embed=embed_err("Canal privado requerido", "Selecciona un canal solo para administradores, con permisos de mensajes, embeds y archivos."), ephemeral=True)
    perms = destino.permissions_for(ctx.guild.me)
    if not perms.send_messages or not perms.embed_links:
        return await ctx.send(embed=embed_err("❌ Sin permisos",
                                              f"No tengo permisos en {destino.mention}."))
    
    # Guardar en memoria
    log_channel_by_guild[ctx.guild.id] = destino.id
    get_guild_cfg(ctx.guild.id)["audit_log_general"] = destino.id
    guardar_guild_configs()
    
    # Guardar según el modo actual
    if use_supabase:
        await guardar_logs_config_supabase()  # Guardar en Supabase
    else:
        guardar_logs_config()  # Guardar en archivo local
    
    await configured_notice(ctx.guild, ctx.author, {"audit_log_general": destino.id})
    await ctx.send(embed=embed_ok("📋 Canal de logs configurado",
                                  f"Logs de **{ctx.guild.name}** → {destino.mention}"), ephemeral=True)
    
@bot.hybrid_command(name="unsetlog")
@solo_owners()
async def cmd_unsetlog(ctx):
    from nexus_audit_logs import effective
    cfg = get_guild_cfg(ctx.guild.id)
    canal_anterior = effective(cfg,"general",log_channel_by_guild.get(ctx.guild.id))
    log_channel_by_guild.pop(ctx.guild.id,None)
    cfg["audit_log_general"] = None
    guardar_guild_configs()
    
    # Guardar cambios según el modo actual
    if use_supabase:
        # Eliminar de Supabase
        supabase = get_supabase()
        if supabase:
            supabase.table('log_channels').delete().eq('guild_id', ctx.guild.id).execute()
        await guardar_logs_config_supabase()  # Guardar cambios
    else:
        guardar_logs_config()  # Guardar en archivo local
    
    await ctx.send(embed=embed_ok("📋 Canal de logs eliminado", f"Canal anterior: <#{canal_anterior}>" if canal_anterior else "Sin canal anterior."))

@bot.hybrid_command(name="logstatus")
@solo_owners()
async def cmd_logstatus(ctx):
    from nexus_audit_logs import effective
    canal_id = effective(get_guild_cfg(ctx.guild.id),"general",log_channel_by_guild.get(ctx.guild.id) or config.LOG_CHANNEL_ID)
    if canal_id:
        canal = ctx.guild.get_channel(canal_id)
        desc  = (f"Canal configurado: {canal.mention} ✅" if canal
                 else f"Canal ID `{canal_id}` — ⚠️ Ya no existe. Usa `/ajustes setlog #canal`.")
        color = 0x2ecc71 if canal else 0xe74c3c
    else:
        desc  = "❌ No hay ningún canal de logs configurado."
        color = 0xe74c3c
    e = NexusEmbed(title="📋 Estado del canal de logs", description=desc, color=color)
    e.set_footer(text=f"Servidor: {ctx.guild.name} ({ctx.guild.id})")
    e.timestamp = datetime.now(timezone.utc)
    await ctx.send(embed=e)

# ============================================================
#         MUTE / UNMUTE
# ============================================================

@bot.hybrid_command(name="mute", aliases=["silenciar"])
async def cmd_mute(ctx, miembro: discord.Member, duracion: int = 10, *, razon: str = "Sin razón"):
    await moderation_context(ctx,'mute',miembro.id,razon,duracion)

@bot.hybrid_command(name="unmute", aliases=["desmute"])
async def cmd_unmute(ctx, miembro: discord.Member):
    await moderation_context(ctx,'unmute',miembro.id,'Retirada manual',10)

# ============================================================
#         PURGE / SAY / ROLE
# ============================================================

@bot.hybrid_command(name="purge", aliases=["clear", "limpiar"])
@solo_owners_o_admins()
async def cmd_purge(ctx, cantidad: int):
    if cantidad < 1 or cantidad > 100:
        return await ctx.send(embed=embed_err("Error", "Cantidad entre 1 y 100."))
    try:
        eliminados = await ctx.channel.purge(limit=cantidad + (0 if ctx.interaction else 1))
        msg = await ctx.send(embed=embed_ok("🧹 Mensajes eliminados", f"Se eliminaron **{max(0, len(eliminados)-(0 if ctx.interaction else 1))}** mensajes."))
        await asyncio.sleep(3)
        await msg.delete()
    except Exception as e:
        await ctx.send(embed=embed_err("Error", f"No se pudo purgar: {e}"))

@bot.hybrid_command(name="say", aliases=["decir"], description="Publica un mensaje independiente como NexusGuard")
@solo_owners_o_admins()
async def cmd_say(ctx, *, mensaje: str):
    # A slash response has Discord's invocation header; a channel message does not.
    if ctx.interaction and not ctx.interaction.response.is_done():
        await ctx.defer(ephemeral=True)
    if not mensaje.strip() or len(mensaje)>2000:
        return await ctx.send(embed=embed_err("Mensaje inválido", "Escribe entre 1 y 2000 caracteres."), ephemeral=True)
    try:
        await ctx.channel.send(mensaje, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        return await ctx.send(embed=embed_err("No publicado", "Comprueba los permisos del bot en este canal."), ephemeral=True)
    if ctx.interaction:
        try:
            await ctx.interaction.edit_original_response(content="✅ Mensaje publicado.")
        except discord.HTTPException as error:
            if not stale_interaction(error):
                print(f"⚠️ /say publicado, confirmación no disponible: HTTP {error.status}")
    else:
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

@bot.hybrid_command(name="role")
@solo_owners_o_admins()
async def cmd_role(ctx, accion: str, miembro: discord.Member, *, rol_nombre: str):
    rol = discord.utils.get(ctx.guild.roles, name=rol_nombre)
    if not rol:
        return await ctx.send(embed=embed_err("Rol no encontrado", f"No hay rol `{rol_nombre}`."))
    if accion.lower() == "add":
        if rol in miembro.roles:
            return await ctx.send(embed=embed_warn("Ya tiene", f"{miembro.mention} ya tiene {rol.mention}."))
        await miembro.add_roles(rol, reason=f"Por {ctx.author}")
        await ctx.send(embed=embed_ok("Rol asignado", f"{miembro.mention} → {rol.mention}"))
    elif accion.lower() == "remove":
        if rol not in miembro.roles:
            return await ctx.send(embed=embed_err("No tiene", f"{miembro.mention} no tiene {rol.mention}."))
        await miembro.remove_roles(rol, reason=f"Por {ctx.author}")
        await ctx.send(embed=embed_ok("Rol removido", f"{miembro.mention} perdió {rol.mention}"))
    else:
        await ctx.send(embed=embed_err("Acción inválida", "Usá `add` o `remove`."))

# ============================================================
#   ANTIRAID / ANTIINVITE / ANTIEVERYONE / ANTINICK (POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="antiraid")
async def cmd_antiraid(ctx, estado: str = "status"):
    from nexus_defense import notice,kind_for,deliver,URL
    from nexus_ui import send_access_denied
    if not staff_allowed(ctx.author,ctx.guild):
        if ctx.interaction: return await send_access_denied(ctx.interaction)
        return await ctx.send("Acceso restringido.")
    if ctx.interaction and not ctx.interaction.response.is_done(): await ctx.defer(ephemeral=True)
    try:
        action=(estado or "status").lower()
        if action not in {"on","off","status"}:raise ValueError("Usa on, off o status.")
        state=await bot.defense.wait(bot.defense.start(ctx.guild,ctx.author,action=="on"),ctx.guild) if action!="status" else bot.defense.snapshot(ctx.guild)
        premium=state['premium'] and state['settings']['raid_premium']
        e=notice(ctx.guild,ctx.author,'AntiRaid',state['raid_active'],premium,state)
        v=discord.ui.View();v.add_item(discord.ui.Button(label='Abrir dashboard',url=URL+'/dashboard'))
        await deliver(ctx,e,kind_for('AntiRaid',premium,state['raid_active']),view=v,ephemeral=bool(ctx.interaction))
    except (ValueError,PermissionError,RuntimeError) as exc:
        e=discord.Embed(title='✦ AntiRaid · Acción no completada',description=str(exc) or 'Acceso restringido.',color=0xC74759)
        await deliver(ctx,e,'security',ephemeral=bool(ctx.interaction))

@bot.hybrid_command(name="antiinvite")
@solo_owners()
async def cmd_antiinvite(ctx, estado: str = None):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'AntiInvite')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")

@bot.hybrid_command(name="antieveryone")
@solo_owners()
async def cmd_antieveryone(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_everyone"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-@everyone", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_everyone"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-@everyone activado", "Se bloquearán @everyone/@here sin permiso."))
    elif estado.lower() == "off":
        cfg["anti_everyone"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-@everyone desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

@bot.hybrid_command(name="antinick")
@solo_owners()
async def cmd_antinick(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_nick_spam"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-Nick Spam", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_nick_spam"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Nick Spam activado", f"Máx {NICK_CAMBIOS_MAX} cambios en {NICK_SEGUNDOS}s."))
    elif estado.lower() == "off":
        cfg["anti_nick_spam"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Nick Spam desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

@bot.hybrid_command(name="antizalgo")
@solo_owners()
async def cmd_antizalgo(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_zalgo"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-Zalgo", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_zalgo"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Zalgo activado"))
    elif estado.lower() == "off":
        cfg["anti_zalgo"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Zalgo desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

@bot.hybrid_command(name="antimayusculas")
@solo_owners()
async def cmd_antimayusculas(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_mayusculas"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-Mayúsculas", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_mayusculas"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Mayúsculas activado"))
    elif estado.lower() == "off":
        cfg["anti_mayusculas"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Mayúsculas desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

@bot.hybrid_command(name="antirepeticion")
@solo_owners()
async def cmd_antirepeticion(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_repeticion"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-Repetición", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_repeticion"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Repetición activado"))
    elif estado.lower() == "off":
        cfg["anti_repeticion"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Repetición desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

@bot.hybrid_command(name="antimassdm")
@solo_owners()
async def cmd_antimassdm(ctx, estado: str = None):
    cfg = get_guild_cfg(ctx.guild.id)
    if estado is None:
        st = "🟢 Activo" if cfg["anti_massdm"] else "🔴 Inactivo"
        return await ctx.send(embed=embed_info("Anti-Mass DM", f"Estado: **{st}**"))
    if estado.lower() == "on":
        cfg["anti_massdm"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Mass DM activado"))
    elif estado.lower() == "off":
        cfg["anti_massdm"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-Mass DM desactivado"))
    else:
        await ctx.send(embed=embed_err("Estado inválido", "Usá `on` o `off`."))

# ============================================================
#         LOCKALL / UNLOCKALL  (POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="lockall")
@solo_owners()
async def cmd_lockall(ctx):
    cfg = get_guild_cfg(ctx.guild.id)
    cfg["lockdown_mode"] = True
    guardar_guild_configs()
    contador = 0
    for channel in ctx.guild.text_channels:
        try:
            if not canal_es_privado(channel):
                await channel.set_permissions(ctx.guild.default_role, send_messages=False)
                contador += 1
        except Exception:
            pass
    await ctx.send(embed=embed_warn("🔒 Servidor bloqueado",
                                    f"Se bloquearon **{contador}** canales públicos. Usá `/unlockall` para desbloquear."))
    await log_guild(bot, ctx.guild, "🔒 Lockall activado",
                    f"Por **{ctx.author}** — {contador} canales bloqueados.", color=0xe74c3c)

@bot.hybrid_command(name="unlockall")
@solo_owners()
async def cmd_unlockall(ctx):
    cfg = get_guild_cfg(ctx.guild.id)
    cfg["lockdown_mode"] = False
    guardar_guild_configs()
    contador = 0
    for channel in ctx.guild.text_channels:
        try:
            if not canal_es_privado(channel):
                await channel.set_permissions(ctx.guild.default_role, send_messages=None)
                contador += 1
        except Exception:
            pass
    await ctx.send(embed=embed_ok("🔓 Servidor desbloqueado", f"Se desbloquearon **{contador}** canales."))
    await log_guild(bot, ctx.guild, "🔓 Unlockall activado", f"Por **{ctx.author}**", color=0x2ecc71)

# ============================================================
#         BACKUP  (POR SERVIDOR)
# ============================================================

@bot.hybrid_command(name="backup")
@solo_owners()
async def cmd_backup(ctx, accion: str):
    guild_id = ctx.guild.id
    if accion.lower() == "crear":
        canales = []
        for ch in ctx.guild.channels:
            canales.append({
                "id": ch.id, "name": ch.name, "type": str(ch.type),
                "position": ch.position,
                "category_id": ch.category_id if hasattr(ch, 'category_id') else None,
                "topic": ch.topic if hasattr(ch, 'topic') else None
            })
        roles = []
        for rol in ctx.guild.roles:
            if rol.name == "@everyone":
                continue
            roles.append({
                "id": rol.id, "name": rol.name, "color": rol.color.value,
                "permissions": rol.permissions.value, "position": rol.position,
                "hoist": rol.hoist, "mentionable": rol.mentionable
            })
        timestamp = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M:%S")
        backup_data[guild_id] = {"canales": canales, "roles": roles, "timestamp": timestamp}
        with open(f"backup_{guild_id}.json", "w") as f:
            json.dump(backup_data[guild_id], f, indent=2, default=str)
        await ctx.send(embed=embed_ok("Backup creado",
                                      f"**{len(canales)}** canales y **{len(roles)}** roles guardados.\n"
                                      f"Timestamp: {timestamp}"))
    elif accion.lower() == "ver":
        if guild_id not in backup_data:
            fname = f"backup_{guild_id}.json"
            if os.path.exists(fname):
                with open(fname, "r") as f:
                    backup_data[guild_id] = json.load(f)
            else:
                return await ctx.send(embed=embed_err("Sin backup", f"Usá `/ajustes backup crear` primero."))
        bd = backup_data[guild_id]
        e = NexusEmbed(title="💾 Info del backup", color=0x3498db)
        e.add_field(name="📅 Fecha", value=bd.get("timestamp", "Desconocida"), inline=False)
        e.add_field(name="📁 Canales", value=len(bd.get("canales", [])), inline=True)
        e.add_field(name="🎭 Roles", value=len(bd.get("roles", [])), inline=True)
        await ctx.send(embed=e)
    elif accion.lower() == "restaurar":
        if guild_id not in backup_data:
            fname = f"backup_{guild_id}.json"
            if os.path.exists(fname):
                with open(fname, "r") as f:
                    backup_data[guild_id] = json.load(f)
            else:
                return await ctx.send(embed=embed_err("Sin backup", "No hay backup para restaurar."))
        await ctx.send(embed=embed_warn("⚠️ Restaurando backup", "Puede tardar unos segundos..."))
        roles_existentes = {r.name: r for r in ctx.guild.roles}
        for rol_data in backup_data[guild_id].get("roles", []):
            if rol_data["name"] not in roles_existentes:
                try:
                    await ctx.guild.create_role(
                        name=rol_data["name"],
                        color=discord.Color(rol_data["color"]),
                        permissions=discord.Permissions(rol_data["permissions"]),
                        hoist=rol_data["hoist"],
                        mentionable=rol_data["mentionable"]
                    )
                except Exception:
                    pass
        await ctx.send(embed=embed_ok("Backup restaurado", "Roles y canales restaurados."))
        await log_guild(bot, ctx.guild, "💾 Backup restaurado", f"Por **{ctx.author}**", color=0x2ecc71)
    else:
        await ctx.send(embed=embed_err("Acción inválida", "Usá `crear`, `ver` o `restaurar`."))

# ============================================================
#         WHITELIST
# ============================================================

@bot.hybrid_command(name="whitelist", description="Gestiona la whitelist de usuarios exentos de protecciones.")
@solo_owners()
async def cmd_whitelist(ctx, accion: str, miembro: discord.Member = None):
    if accion.lower() == "add":
        if miembro is None:
            return await ctx.send(embed=embed_err("Error", "Mencioná al usuario para agregar."))
        if miembro.id in whitelist_db:
            return await ctx.send(embed=embed_warn("Ya está", f"{miembro.mention} ya está en la whitelist."))
        whitelist_db.add(miembro.id)
        with open("whitelist.json", "w") as f:
            json.dump(list(whitelist_db), f)
        await ctx.send(embed=embed_ok("Whitelist", f"{miembro.mention} exento de todas las protecciones."))
    elif accion.lower() == "remove":
        if miembro is None:
            return await ctx.send(embed=embed_err("Error", "Mencioná al usuario para remover."))
        if miembro.id not in whitelist_db:
            return await ctx.send(embed=embed_err("No está", f"{miembro.mention} no está en la whitelist."))
        whitelist_db.discard(miembro.id)
        with open("whitelist.json", "w") as f:
            json.dump(list(whitelist_db), f)
        await ctx.send(embed=embed_ok("Whitelist", f"{miembro.mention} ya no está exento."))
    elif accion.lower() == "list":
        if not whitelist_db:
            return await ctx.send(embed=embed_info("Whitelist vacía", "No hay usuarios exentos."))
        usuarios = []
        for uid in whitelist_db:
            m = ctx.guild.get_member(uid)
            usuarios.append(f"{m.mention if m else f'ID: {uid}'}")
        await ctx.send(embed=embed_info(f"Whitelist ({len(usuarios)})", "\n".join(usuarios)))
    else:
        await ctx.send(embed=embed_err("Acción inválida", "Usá `add`, `remove` o `list`."))

# ============================================================
#         LIST / LISTBAN
# ============================================================

@bot.hybrid_command(name="list", aliases=["members"], description="Muestra la lista de miembros del servidor.")
@solo_owners()
async def cmd_list(ctx):
    miembros = [m for m in ctx.guild.members if not m.bot]
    if not miembros:
        return await ctx.send(embed=embed_info("Sin humanos", "No hay miembros humanos."))
    paginas = []
    chunk   = []
    for i, m in enumerate(miembros, 1):
        chunk.append(f"`{i}.` {m.mention}")
        if len(chunk) == 20:
            paginas.append("\n".join(chunk))
            chunk = []
    if chunk:
        paginas.append("\n".join(chunk))
    for idx, pagina in enumerate(paginas[:3], 1):
        e = NexusEmbed(title=f"👥 Miembros humanos ({len(miembros)})", description=pagina, color=0x2ecc71)
        e.set_footer(text=f"Página {idx}/{min(len(paginas), 3)}")
        await ctx.send(embed=e)
    if len(paginas) > 3:
        await ctx.send(embed=embed_info("Más miembros", f"Hay {len(miembros)} miembros en total."))

@bot.hybrid_command(name="listban", aliases=["listbans"], description="Muestra la lista de usuarios baneados del servidor.")
@solo_owners()
async def cmd_listban(ctx):
    banned = [e async for e in ctx.guild.bans()]
    if not banned:
        return await ctx.send(embed=embed_info("Sin bans", "No hay usuarios baneados."))
    lineas = [f"`{entry.user}` (`{entry.user.id}`) — {entry.reason or 'Sin razón'}" for entry in banned[:25]]
    e = NexusEmbed(title=f"🔨 Baneados ({len(banned)})", description="\n".join(lineas), color=0xe74c3c)
    if len(banned) > 25:
        e.set_footer(text=f"Mostrando 25 de {len(banned)}.")
    await ctx.send(embed=e)

# ============================================================
#         ADMINS
# ============================================================

@bot.hybrid_command(name="addadmin", aliases=["adminadd"], description="Agrega un admin del bot (puede usar comandos de moderación como mute, purge, say, role).")
@solo_owners()
async def cmd_addadmin(ctx, miembro: discord.Member):
    if miembro.id in admin_bot_db:
        return await ctx.send(embed=embed_warn("Ya admin", f"{miembro.mention} ya es admin del bot."))
    if miembro.id in config.OWNER_IDS:
        return await ctx.send(embed=embed_err("Es owner", "Los owners ya tienen todos los permisos."))
    admin_bot_db.add(miembro.id)
    with open("admins.json", "w") as f:
        json.dump({"admins": list(admin_bot_db)}, f)
    await ctx.send(embed=embed_ok("Admin agregado",
                                  f"{miembro.mention} puede usar: `mute`, `unmute`, `purge`, `say`, `role`."))
    await log_guild(bot, ctx.guild, "👑 Admin agregado",
                    f"**{miembro}** por **{ctx.author}**", color=0x3498db)

@bot.hybrid_command(name="deladmin", aliases=["adminremove"], description="Elimina un admin del bot.")
@solo_owners()
async def cmd_deladmin(ctx, miembro: discord.Member):
    if miembro.id not in admin_bot_db:
        return await ctx.send(embed=embed_err("No es admin", f"{miembro.mention} no es admin del bot."))
    admin_bot_db.discard(miembro.id)
    with open("admins.json", "w") as f:
        json.dump({"admins": list(admin_bot_db)}, f)
    await ctx.send(embed=embed_ok("Admin removido", f"{miembro.mention} perdió permisos de admin."))

@bot.hybrid_command(name="admins", description="Muestra la lista de admins del bot.")

@solo_owners()
async def cmd_admins(ctx):
    if not admin_bot_db:
        return await ctx.send(embed=embed_info("Sin admins", f"Usá `/ajustes addadmin @user`."))
    lineas = []
    for uid in admin_bot_db:
        m = ctx.guild.get_member(uid)
        lineas.append(f"• {m.mention if m else f'ID: {uid}'}")
    e = NexusEmbed(title=f"👑 Admins del bot ({len(admin_bot_db)})", description="\n".join(lineas), color=0x3498db)
    e.set_footer(text="Pueden usar: mute, unmute, purge, say, role")
    await ctx.send(embed=e)

@bot.hybrid_command(name="sync", description="Fuerza la sincronización de los slash commands (aparecerán en la biografía)")
@solo_owners()
async def cmd_sync(ctx, servidor: bool = False):
    """Sincroniza globalmente; servidor=True actualiza también el servidor actual."""
    if ctx.interaction and not ctx.interaction.response.is_done():
        await ctx.defer(ephemeral=True)
    results, errors = await sync_nexus_commands(ctx.guild if servidor else None)
    text = "\n".join(f"> {line}" for line in results + errors)
    text += "\n\nUsa `/ia estado` y `/ia proveedor`. Si no aparecen, recarga Discord."
    await ctx.send(embed=(embed_warn if errors else embed_ok)("Sincronización de comandos", text), ephemeral=True)

# ============================================================
#         CARGAR ADMINS / WHITELIST
# ============================================================

def cargar_admins():
    global admin_bot_db
    if os.path.exists("admins.json"):
        try:
            with open("admins.json", "r") as f:
                data = json.load(f)
                admin_bot_db = set(data.get("admins", []))
                print(f"  ✅ Cargados {len(admin_bot_db)} admins")
        except Exception as e:
            print(f"  ⚠️ Error cargando admins: {e}")
    else:
        print("  📝 No hay archivo de admins")

def cargar_whitelist():
    global whitelist_db
    if os.path.exists("whitelist.json"):
        try:
            with open("whitelist.json", "r") as f:
                data = json.load(f)
                whitelist_db = set(data)
                print(f"  ✅ Cargados {len(whitelist_db)} usuarios en whitelist")
        except Exception as e:
            print(f"  ⚠️ Error cargando whitelist: {e}")
    else:
        print("  📝 No hay archivo de whitelist")

# ============================================================
#         MANEJO DE ERRORES
# ============================================================

@bot.event
async def on_command_error(ctx, error):
    if stale_interaction(error):
        print("⚠️ Interacción expirada o ya confirmada; no se reintenta el comando.")
        return
    try:
        await report_command_error(ctx,error)
    except discord.HTTPException as exc:
        if not stale_interaction(exc):
            print(f"⚠️ No se pudo informar del error de comando: HTTP {exc.status}")

async def report_command_error(ctx, error):
    if isinstance(error, commands.MemberNotFound):
        await ctx.send(
            embed=embed_err(
                "👤 Usuario no encontrado",
                "No pude localizar al usuario indicado.\nVerifica la mención, ID o nombre e inténtalo nuevamente."
            )
        )

    elif isinstance(error, commands.RoleNotFound):
        await ctx.send(
            embed=embed_err(
                "🎭 Rol no encontrado",
                "No pude encontrar ese rol en este servidor.\nVerifica el nombre, ID o mención."
            )
        )

    elif isinstance(error, commands.ChannelNotFound):
        await ctx.send(
            embed=embed_err(
                "📢 Canal no encontrado",
                "No pude localizar ese canal.\nVerifica la mención, ID o nombre del canal."
            )
        )

    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            embed=embed_err(
                "⚠️ Datos incompletos",
                f"Faltan argumentos para ejecutar este comando.\n\n"
                f"📘 Usa `/ayuda` para ver la sintaxis correcta."
            )
        )

    elif isinstance(error, commands.BadArgument):
        await ctx.send(
            embed=embed_err(
                "❌ Formato inválido",
                f"Uno o más argumentos no son válidos.\n\n"
                f"📘 Usa `/ayuda` para ver ejemplos de uso."
            )
        )

    elif isinstance(error, commands.CheckFailure):
        text=str(error) if type(error) is commands.CheckFailure else 'Este comando está reservado para usuarios autorizados.'
        await ctx.send(embed=access_denied(text or 'No tienes permiso.'),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())

    else:
        print(f"[ERROR] {type(error).__name__}: {error}")

# ============================================================
#   REEMPLAZA el comando /ayuda/!cms y /estado en main.py
#   Pega esto donde estaba el comando anterior
# ============================================================

# ── TUS EMOJIS PERSONALIZADOS ─────────────────────────────
CRIMSON_EMOJI = "🛡️"
CRIMSON_DOC = "<:aaa:1508806735203270676>"
CRIMSON_ID = "🆔"
CRIMSON_CAL = "📅"
CRIMSON_USER = "<:289503:1504236589906133103>"
CRIMSON_ON = "🟢"
CRIMSON_OFF = "🔴"  # Usa el mismo o crea uno OFF

# ── PÁGINAS PARA OWNERS (todos los comandos) ─────────────
PAGINAS_OWNER = [
    {
        "title": f"{CRIMSON_EMOJI} Protecciones críticas",
        "color": 0x8B0000,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_EMOJI} PROTECCIONES CRITICAS",
             f"│\n"
             f"│ `/seguridad antiraid on/off`       → Anti-Raid\n"
             f"│ `/ajustes mantenimiento on/off`  → Modo Mantenimiento\n"
             f"│ `/emergency on/off`      → Modo Emergencia\n"
             f"│ `/lockall/unlockall`     → Bloquear servidor\n"
             f"│ `/seguridad antiinvite on/off`     → Bloquear invites\n"
             f"│ `/seguridad antieveryone on/off`   → Bloquear @everyone\n"
             f"│ `/seguridad antinick on/off`       → Anti-cambios de nick\n"
             f"│ `/filtros captcha on/off`        → Verificación Captcha\n"
             f"│ `/seguridad antivpn on/off`        → Anti-VPN/Proxy\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_DOC} Filtros y seguridad",
        "color": 0xf39c12,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_DOC} FILTROS Y SEGURIDAD",
             f"│\n"
             f"│ `/seguridad antizalgo on/off`       → Anti-caracteres raros\n"
             f"│ `/seguridad antimayusculas on/off`  → Anti-gritos\n"
             f"│ `/seguridad antirepeticion on/off`  → Anti-spam\n"
             f"│ `/filtros antipalabras on/off`    → Filtro de palabras\n"
             f"│ `/seguridad antimassdm on/off`      → Anti-Mensajes masivos\n"
             f"│ `/seguridad antialts on/off`        → Anti-cuentas alternas\n"
             f"│ `/seguridad antiscam on/off`        → Anti-estafas\n"
             f"│ `{prefix}unignoreia`              → Desbloquear usuario IA\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_ID} Moderación",
        "color": 0x3498db,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_ID} MODERACIÓN",
             f"│\n"
             f"│ `/ban` / `/unban`        → Baneos\n"
             f"│ `/kick`                         → Expulsar\n"
             f"│ `/mute` / `/unmute`      → Silenciar\n"
             f"│ `/timeout` / `/untimeout`→ Timeout\n"
             f"│ `/warn` / `/unwarn`      → Advertencias\n"
             f"│ `/warns` / `/clearwarns` → Ver/Borrar warns\n"
             f"│ `/purge <n>`                    → Limpiar mensajes\n"
             f"│ `/say <msg>`                    → Decir\n"
             f"│ `/nick @u <nick>`               → Cambiar nick\n"
             f"│ `/role add/remove`              → Roles\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_CAL} Configuración",
        "color": 0x9b59b6,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_CAL} CONFIGURACIÓN",
             f"│\n"
             f"│ `/filtros whitelist add/remove`        → Exentos\n"
             f"│ `/ajustes addadmin` / `/ajustes deladmin`→ Admins del bot\n"
             f"│ `/ajustes setwelcome #canal`           → Bienvenida\n"
             f"│ `/ajustes setgoodbye #canal`           → Despedida\n"
             f"│ `/ajustes setlog #canal`               → Canal de logs\n"
             f"│ `/filtros setrolverificacion`          → Rol Captcha\n"
             f"│ `/ajustes backup crear/ver/restaurar`  → Backup\n"
             f"│ `/ajustes snapshots`                   → Snapshots\n"
             f"│ `/ajustes sync`                        → Sincronizar slash\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_USER} Anti-Links & Blacklist",
        "color": 0xe74c3c,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_USER} ANTI-LINKS & BLACKLIST",
             f"│\n"
             f"│ `/filtros antilinks on/off`            → Activar/Desactivar\n"
             f"│ `/filtros antilinks_add <dominio>`     → Agregar dominio\n"
             f"│ `/filtros antilinks_remove <dom>`      → Quitar dominio\n"
             f"│ `/filtros antilinks_list`              → Ver lista\n"
             f"│ `/filtros blacklist add/remove/list`   → Blacklist Global\n"
             f"│ `/seguridad blacklist_toggle on/off`     → Activar Blacklist\n"
             f"│ `/seguridad antibots on/off`             → Anti-bots externos\n"
             f"│ `/seguridad allowbot <id>` → permitir bots\n"
             f"│ `/seguridad antibots_list`               → Ver bots bloqueados\n"
             f"│ `/seguridad denybot <id>` → Bloquear bot (servidor)\n"
             f"│ `/seguridad antibots_allow <id>`         → Permitir bot\n"
             f"│ `/seguridad allowbot <id>`               → Bot permitido (servidor)\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_EMOJI} Info, Scan y Utilidades",
        "color": 0x1abc9c,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_EMOJI} INFORMACIÓN Y SCAN",
             f"│\n"
             f"│ `/scan [@u]`                  → Escanear alts\n"
             f"│ `/scanalt`                    → Alts por nombre\n"
             f"│ `/userinfo [@u]`              → Info de usuario\n"
             f"│ `/serverinfo`                 → Info del servidor\n"
             f"│ `/estado`                     → Estado del bot\n"
             f"│ `/bans` / `/informacion list`      → Listas\n"
             f"│ `/informacion channelinfo`                → Info del canal\n"
             f"│ `/exportarsanciones`          → Exportar warns\n"
             f"│ `/ajustes check_logs`                 → Diagnosticar logs\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_DOC} Economía y Comunidad",
        "color": 0x2ecc71,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_DOC} ECONOMÍA",
             f"│\n"
             f"│ `/coins` / `{prefix}bal`    → Ver monedas\n"
             f"│ `/daily`                    → Recompensa diaria\n"
             f"│ `/work`                     → Trabajar\n"
             f"│ `/rob @u`                   → Robar\n"
             f"│ `/nivel` / `{prefix}rank`   → Ver nivel\n"
             f"│ `/top`                      → Ranking\n"
             f"│ `/informacion trust [@u]`               → Confianza\n"
             f"│ `/comunidad addtrust @u <pts>`        → Dar confianza\n"
             f"│\n└─────────────────────────────────────┘"),
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_ID} REPUTACIÓN",
             f"│\n"
             f"│ `/upvote @u`                → +1 reputación\n"
             f"│ `/downvote @u`              → -1 reputación\n"
             f"│ `/informacion votostatus [@u]`          → Ver reputación\n"
             f"│ `/comunidad resetvotos @u`            → Resetear votos\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_CAL} Tickets, Reportes y Apelaciones",
        "color": 0xe67e22,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_CAL} TICKETS Y REPORTES",
             f"│\n"
             f"│ `/ticket [motivo]`          → Tickets básicos\n"
             f"│ `/ajustes setticket`                → Configurar tickets\n"
             f"│ `/report @u <razón>`        → Reportar usuario\n"
             f"│ `/comunidad reportes` / `/comunidad resolver` → Gestionar reportes\n"
             f"│ `/apelar <texto>`           → Apelar ban\n"
             f"│ `/comunidad apelaciones`              → Ver apelaciones\n"
             f"│ `/comunidad aprobar` / `/comunidad denegar` → Gestionar apelaciones\n"
             f"│ `/comunidad verapelacion <id>`        → Detalle apelación\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_USER} Música y Diversión",
        "color": 0x9b59b6,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_USER} MÚSICA",
             f"│\n"
             f"│ `/join` / `/leave`   → Conectar/Desconectar\n"
             f"│ `/play <canción/url>`       → Reproducir\n"
             f"│ `/skip` / `/stop`    → Saltar/Detener\n"
             f"│ `/pause` / `/resume` → Pausar/Reanudar\n"
             f"│ `/queue` / `/volume` → Cola / Volumen\n"
             f"│ `/loop` / `/shuffle` → Repetir/Mezclar\n"
             f"│\n└─────────────────────────────────────┘"),
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_EMOJI} COMUNIDAD Y DIVERSIÓN",
             f"│\n"
             f"│ `/giveaway <t> <n> <premio>`→ Sorteos\n"
             f"│ `/poll <preg> op1 op2`      → Votaciones\n"
             f"│ `/sugerir <texto>`          → Sugerencias\n"
             f"│ `/faq [tag]`                → Preguntas frecuentes\n"
             f"│ `/8ball <pregunta>`         → 8Ball\n"
             f"│ `/memes`                    → Meme aleatorio\n"
             f"│ `/weather <ciudad>`         → Clima\n"
             f"│ `/calc <expresión>`         → Calculadora\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
    {
        "title": f"{CRIMSON_DOC} Slash Commands y Menús",
        "color": 0x5865F2,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_DOC} SLASH COMMANDS",
             f"│\n"
             f"│ `/ban` `/kick` `/warn` `/timeout` `/untimeout`\n"
             f"│ `/estado` `/scan` `/userinfo` `/warns` `/clearwarns`\n"
             f"│ `/nick` `/unban` `/informacion channelinfo` `/informacion votostatus`\n"
             f"│ `/apelar` `/exportarsanciones` `/vercomandosusers`\n"
             f"│ `/alianzas` `/profile` `/setalianza` `/removealianza`\n"
             f"│ `/ia` `/avatar` `/servericon` `/membercount` `/time`\n"
             f"│\n└─────────────────────────────────────┘"),
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_ID} MENÚS INTERACTIVOS",
             f"│\n"
             f"│ `/informacion comandos_menu`    → Menú desplegable\n"
             f"│ `/informacion comandos_embed`   → Panel de botones\n"
             f"│ `/vercomandosusers` → Comandos para usuarios\n"
             f"│ `/invite`           → Invitar al bot\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    },
]

# ── PÁGINAS PARA ADMINS DEL BOT (comandos limitados) ─────
PAGINAS_ADMIN = [
    {
        "title": f"{CRIMSON_ID} Moderación (Admin del bot)",
        "color": 0x3498db,
        "fields": lambda prefix: [
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_ID} TUS COMANDOS DISPONIBLES",
             f"│\n"
             f"│ `/mute @u <min> [razón]`  → Silenciar usuario\n"
             f"│ `/unmute @u`               → Quitar silencio\n"
             f"│ `/purge <n>`               → Limpiar mensajes (1-100)\n"
             f"│ `/say <mensaje>`           → Enviar mensaje\n"
             f"│ `/role add/remove @u <rol>`→ Gestionar roles\n"
             f"│ `/poll <preg> op1 op2`     → Crear votación\n"
             f"│\n└─────────────────────────────────────┘"),
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_CAL} INFORMACIÓN",
             f"│\n"
             f"│ `/warns @u`                → Ver advertencias\n"
             f"│ `/userinfo @u`             → Info de usuario\n"
             f"│ `/informacion channelinfo`             → Info del canal\n"
             f"│ `/serverinfo`              → Info del servidor\n"
             f"│ `/comunidad reportes`                → Ver reportes\n"
             f"│ `/comunidad resolver <id>`           → Resolver reporte\n"
             f"│\n└─────────────────────────────────────┘"),
            (f"┌─────────────────────────────────────┐\n│ {CRIMSON_USER} LÍMITES DE TU ROL",
             f"│\n"
             f"│ Solo puedes usar los comandos listados.\n"
             f"│ Los comandos de owner (ban, kick, warn,\n"
             f"│ antiraid, etc.) están restringidos.\n"
             f"│\n"
             f"│ Contacta a un owner para más permisos.\n"
             f"│\n└─────────────────────────────────────┘")
        ]
    }
]


# ── VIEW CON BOTONES DE PAGINACIÓN ────────────────────────
class AyudaView(discord.ui.View):
    def __init__(self, paginas: list, prefix: str, autor_id: int, titulo_base: str):
        super().__init__(timeout=120)
        self.paginas = paginas
        self.prefix = prefix
        self.autor_id = autor_id
        self.titulo_base = titulo_base
        self.pagina_actual = 0
        self._actualizar_botones()

    def _actualizar_botones(self):
        total = len(self.paginas)
        self.btn_anterior.disabled = self.pagina_actual == 0
        self.btn_siguiente.disabled = self.pagina_actual == total - 1
        self.btn_pagina.label = f"{self.pagina_actual + 1} / {total}"

    def construir_embed(self, guild, bot_user) -> discord.Embed:
        pag = self.paginas[self.pagina_actual]
        total = len(self.paginas)

        embed = NexusEmbed(
            title=f"{CRIMSON_EMOJI} NEXUS GUARD  •  {pag['title']}",
            description=f"```yaml\nPágina {self.pagina_actual + 1} de {total}\n```",
            color=pag["color"],
            timestamp=datetime.now(timezone.utc)
        )
        embed.set_author(
            name="NEXUS GUARD • Panel de Control",
            icon_url=bot_user.display_avatar.url
        )
        if guild and guild.icon:
            embed.set_thumbnail(url=guild.icon.url)

        for nombre, valor in pag["fields"](self.prefix):
            embed.add_field(name=nombre, value=valor, inline=False)

        embed.set_footer(
            text=f"{CRIMSON_EMOJI} NEXUS GUARD  •  Usa los botones para navegar",
            icon_url=bot_user.display_avatar.url
        )
        return embed

    @discord.ui.button(label="◀ Anterior", style=discord.ButtonStyle.secondary, custom_id="ayuda_prev")
    async def btn_anterior(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.autor_id:
            return await interaction.response.send_message(
                "Solo quien usó el comando puede navegar.", ephemeral=True
            )
        self.pagina_actual -= 1
        self._actualizar_botones()
        embed = self.construir_embed(interaction.guild, interaction.client.user)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="1 / 1", style=discord.ButtonStyle.primary, disabled=True, custom_id="ayuda_num")
    async def btn_pagina(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()

    @discord.ui.button(label="Siguiente ▶", style=discord.ButtonStyle.secondary, custom_id="ayuda_next")
    async def btn_siguiente(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.autor_id:
            return await interaction.response.send_message(
                "Solo quien usó el comando puede navegar.", ephemeral=True
            )
        self.pagina_actual += 1
        self._actualizar_botones()
        embed = self.construir_embed(interaction.guild, interaction.client.user)
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True


# ── COMANDO PRINCIPAL ─────────────────────────────────────
@bot.hybrid_command(
    name="ayuda",
    aliases=["cms"],
    description="Muestra los comandos disponibles en NEXUS GUARD"
)
async def cmd_ayuda(ctx):
    view = CatalogView(bot, ctx.author.id, staff=bool(ctx.interaction and staff_allowed(ctx.author,ctx.guild)))
    view.path="ayuda"
    e = view.make()
    await ctx.send(embed=e, view=view, ephemeral=True)


# ─────────────────────────────────────────────────────────────
# ESTADO CON PAGINACIÓN
# FUNCIONA CON /estado Y /estado
# ─────────────────────────────────────────────────────────────

@bot.hybrid_command(name="estado",aliases=["status","stats"],description="Panel privado de protección del servidor")
@app_commands.default_permissions(administrator=True)
async def cmd_estado(ctx):
    if not staff_allowed(ctx.author,ctx.guild) or not ctx.interaction:
        return await ctx.send('🔒 Solo administradores y propietarios mediante /estado.',ephemeral=True,delete_after=10)
    cfg=get_guild_cfg(ctx.guild.id)
    set_style_context(bot,ctx.guild)
    groups=[('Defensa activa',[('Anti-Bots','anti_bots_externos'),('Anti-Alts','anti_alts'),('Anti-Scam','anti_scam'),('Anti-Invite','anti_invite'),('Anti-Raid','raid_mode'),('Anti-Nuke','nuke_enabled'),('CAPTCHA','captcha')]),('Automoderación',[('Menciones','anti_everyone'),('Mayúsculas','anti_mayusculas'),('Repetición','anti_repeticion'),('Palabras','filtrar_palabras'),('Zalgo','anti_zalgo'),('Nombres spam','anti_nick_spam')]),('Control operativo',[('Lockdown','lockdown_mode'),('Emergencia','emergency_mode'),('IA','ai_enabled')])]
    active=sum(bool(cfg.get(k, k=='ai_enabled')) for _,items in groups for _,k in items)
    total=sum(len(items) for _,items in groups)
    e=NexusEmbed(title='✦ Centro de seguridad',description=f'### {discord.utils.escape_markdown(ctx.guild.name)}\n> Acceso privado · Administradores y propietarios\n\n**{active}/{total}** controles y modos activados · **{ctx.guild.member_count or 0}** miembros',color=0xD4AF60)
    e.set_author(name='NEXUSGUARD / CONTROL CENTER',icon_url=bot.user.display_avatar.url if bot.user else None)
    for label,items in groups:
        e.add_field(name=label,value='\n'.join(f'{emoji("success") if cfg.get(k,k=="ai_enabled") else "○"} **{n}** · {"Activo" if cfg.get(k,k=="ai_enabled") else "Inactivo"}' for n,k in items),inline=True)
    log_id=getattr(general_log_channel(ctx.guild),"id",None)
    e.add_field(name='Registros del servidor',value=f'<#{log_id}>' if log_id else 'Sin canal personalizado',inline=False)
    if ctx.guild.icon: e.set_thumbnail(url=ctx.guild.icon.url)
    e.set_footer(text='NexusGuard • Consulta privada · se elimina en 10 segundos')
    await ctx.send(embed=e,ephemeral=True,delete_after=10,allowed_mentions=discord.AllowedMentions.none())


# ============================================================
#         BACKUP DE PERMISOS PARA PRESERVAR CANALES PRIVADOS
# ============================================================

permisos_backup = {}
PERMISOS_BACKUP_FILE = "permisos_backup.json"

def guardar_permisos_canal(channel, target=None):
    guild_id = channel.guild.id
    target = target or channel.guild.default_role
    if guild_id not in permisos_backup:
        permisos_backup[guild_id] = {}
    if channel.id not in permisos_backup[guild_id]:
        overwrites = channel.overwrites_for(target)
        permisos_backup[guild_id][channel.id] = {
            "target_id": target.id,
            "permissions": {
                "send_messages": overwrites.send_messages,
                "read_messages": overwrites.read_messages,
                "add_reactions": overwrites.add_reactions,
                "attach_files": overwrites.attach_files,
                "embed_links": overwrites.embed_links,
                "read_message_history": overwrites.read_message_history,
                "use_external_emojis": overwrites.use_external_emojis,
                "connect": overwrites.connect,
                "speak": overwrites.speak,
                "stream": overwrites.stream,
                "use_voice_activation": overwrites.use_voice_activation,
                "priority_speaker": overwrites.priority_speaker,
                "request_to_speak": overwrites.request_to_speak
            }
        }

def guardar_permisos_servidor(guild):
    for channel in guild.text_channels:
        if not canal_es_privado(channel):
            guardar_permisos_canal(channel)
    for channel in guild.voice_channels:
        guardar_permisos_canal(channel)
    for channel in guild.categories:
        guardar_permisos_canal(channel)

async def restaurar_permisos_canal(channel, target=None):
    guild_id = channel.guild.id
    target = target or channel.guild.default_role
    if guild_id in permisos_backup and channel.id in permisos_backup[guild_id]:
        backup = permisos_backup[guild_id][channel.id]
        perms_dict = backup["permissions"]
        overwrites = discord.PermissionOverwrite()
        for perm, value in perms_dict.items():
            if value is not None:
                setattr(overwrites, perm, value)
        try:
            await channel.set_permissions(target, overwrite=overwrites)
        except Exception:
            pass
        del permisos_backup[guild_id][channel.id]
        if not permisos_backup[guild_id]:
            del permisos_backup[guild_id]

async def restaurar_permisos_servidor(guild):
    for channel in guild.text_channels:
        await restaurar_permisos_canal(channel)
    for channel in guild.voice_channels:
        await restaurar_permisos_canal(channel)
    for channel in guild.categories:
        await restaurar_permisos_canal(channel)

def guardar_permisos_backup():
    try:
        data = {}
        for guild_id, channels in permisos_backup.items():
            data[str(guild_id)] = {}
            for channel_id, backup in channels.items():
                data[str(guild_id)][str(channel_id)] = {
                    "target_id": backup["target_id"],
                    "permissions": backup["permissions"]
                }
        with open(PERMISOS_BACKUP_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"⚠️ Error guardando backup de permisos: {e}")

def cargar_permisos_backup():
    global permisos_backup
    if os.path.exists(PERMISOS_BACKUP_FILE):
        try:
            with open(PERMISOS_BACKUP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                permisos_backup = {}
                for guild_id, channels in data.items():
                    permisos_backup[int(guild_id)] = {}
                    for channel_id, backup in channels.items():
                        permisos_backup[int(guild_id)][int(channel_id)] = backup
                print(f"  ✅ Cargados backups de permisos de {len(permisos_backup)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando backup de permisos: {e}")

# ============================================================
# COMANDOS DE CONFIGURACIÓN DE BIENVENIDA
# ============================================================

@bot.hybrid_command(name="setwelcome")
@solo_owners()
async def cmd_setwelcome(ctx, canal: discord.TextChannel = None, *, mensaje: str = None):
    """Configura el canal y mensaje de bienvenida. /ajustes setwelcome #canal [mensaje]"""
    cfg = get_guild_cfg(ctx.guild.id)

    if canal:
        cfg["welcome_channel"] = canal.id
        await ctx.send(embed=embed_ok("📺 Canal de bienvenida configurado", f"Bienvenidas en {canal.mention}"))

    if mensaje:
        cfg["welcome_message"] = mensaje
        await ctx.send(embed=embed_ok("📝 Mensaje de bienvenida actualizado",
                                      f"```\n{mensaje[:200]}\n```\nPlaceholders: `{{mencion}}`, `{{user}}`, `{{server}}`, `{{miembros}}`"))

    if not canal and not mensaje:
        estado = f"Canal: <#{cfg.get('welcome_channel')}>" if cfg.get('welcome_channel') else "Canal: ❌ No configurado"
        await ctx.send(embed=embed_info("📺 Welcome", f"{estado}\nMensaje actual:\n```\n{cfg.get('welcome_message', 'Sin mensaje')[:200]}\n```"))

@bot.hybrid_command(name="setwelcomeimg")
@solo_owners()
async def cmd_setwelcomeimg(ctx, url: str = None):
    """Configura una imagen de fondo para el embed de bienvenida"""
    cfg = get_guild_cfg(ctx.guild.id)
    if url:
        cfg["welcome_image_url"] = url
        await ctx.send(embed=embed_ok("🖼️ Imagen de bienvenida configurada", url))
    else:
        cfg["welcome_image_url"] = None
        await ctx.send(embed=embed_ok("🖼️ Imagen de bienvenida removida", "Se usará el embed simple"))

@bot.hybrid_command(name="setgoodbye")
@solo_owners()
async def cmd_setgoodbye(ctx, canal: discord.TextChannel = None, *, mensaje: str = None):
    """Configura el canal y mensaje de despedida"""
    cfg = get_guild_cfg(ctx.guild.id)

    if canal:
        cfg["goodbye_channel"] = canal.id
        await ctx.send(embed=embed_ok("📺 Canal de despedida configurado", f"Despedidas en {canal.mention}"))

    if mensaje:
        cfg["goodbye_message"] = mensaje
        await ctx.send(embed=embed_ok("📝 Mensaje de despedida actualizado",
                                      f"```\n{mensaje[:200]}\n```\nPlaceholders: `{{user}}`, `{{server}}`"))

    if not canal and not mensaje:
        estado = f"Canal: <#{cfg.get('goodbye_channel')}>" if cfg.get('goodbye_channel') else "Canal: ❌ No configurado"
        await ctx.send(embed=embed_info("📺 Goodbye", f"{estado}\nMensaje actual:\n```\n{cfg.get('goodbye_message', 'Sin mensaje')[:200]}\n```"))

# ============================================================
# MÓDULO: SISTEMA DE REPUTACIÓN ENTRE USUARIOS
# ============================================================

# Estructura: reputacion_db = {user_id: {"positivos": int, "negativos": int, "votos_recibidos": {votante_id: valor}}}

reputacion_db = {}
REPUTACION_FILE = "reputacion_data.json"

# Cooldown en segundos (1 hora = 3600)
VOTO_COOLDOWN_SEGUNDOS = 3600

def cargar_reputacion():
    global reputacion_db
    if os.path.exists(REPUTACION_FILE):
        try:
            with open(REPUTACION_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                reputacion_db = {}
                for k, v in data.items():
                    uid = int(k)
                    reputacion_db[uid] = {
                        "positivos": v.get("positivos", 0),
                        "negativos": v.get("negativos", 0),
                        "votos_recibidos": {}
                    }
                    # Convertir timestamps de vuelta a datetime
                    for votante_id, info in v.get("votos_recibidos", {}).items():
                        if isinstance(info, dict):
                            reputacion_db[uid]["votos_recibidos"][int(votante_id)] = {
                                "valor": info.get("valor", 0),
                                "timestamp": datetime.fromisoformat(info["timestamp"]) if info.get("timestamp") else None
                            }
                        else:
                            # Formato antiguo (solo valor numérico)
                            reputacion_db[uid]["votos_recibidos"][int(votante_id)] = {
                                "valor": info,
                                "timestamp": None
                            }
                print(f"  ✅ Cargados {len(reputacion_db)} usuarios con reputación")
        except Exception as e:
            print(f"  ⚠️ Error cargando reputación: {e}")

def guardar_reputacion():
    try:
        data = {}
        for uid, info in reputacion_db.items():
            votos = {}
            for votante_id, voto_info in info.get("votos_recibidos", {}).items():
                votos[str(votante_id)] = {
                    "valor": voto_info["valor"],
                    "timestamp": voto_info["timestamp"].isoformat() if voto_info.get("timestamp") else None
                }
            data[str(uid)] = {
                "positivos": info["positivos"],
                "negativos": info["negativos"],
                "votos_recibidos": votos
            }
        with open(REPUTACION_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"  ⚠️ Error guardando reputación: {e}")


async def _cambiar_voto(ctx, target: discord.Member, nuevo_valor: int, tipo_texto: str, emoji: str):
    """
    Función interna para manejar cambios de voto con cooldown.
    nuevo_valor: 1 = positivo, -1 = negativo
    """
    from nexus_v14 import vote_allowed
    if not vote_allowed(ctx.author.id,target.id):return await ctx.send(embed=embed_err("Privacidad","La configuración de privacidad no permite este voto."))
    if target.id == ctx.author.id:
        return await ctx.send(embed=embed_err("No puedes", "No puedes votarte a ti mismo."))
    if target.bot:
        return await ctx.send(embed=embed_err("No puedes", "No puedes votar a bots."))

    # Inicializar datos del objetivo si no existen
    if target.id not in reputacion_db:
        reputacion_db[target.id] = {"positivos": 0, "negativos": 0, "votos_recibidos": {}}

    ahora = datetime.now(timezone.utc)
    votos_recibidos = reputacion_db[target.id]["votos_recibidos"]
    voto_actual = votos_recibidos.get(ctx.author.id)

    # ── Verificar cooldown si ya tiene un voto ─────────────
    if voto_actual and voto_actual.get("timestamp"):
        tiempo_transcurrido = (ahora - voto_actual["timestamp"]).total_seconds()
        if tiempo_transcurrido < VOTO_COOLDOWN_SEGUNDOS:
            restante = VOTO_COOLDOWN_SEGUNDOS - tiempo_transcurrido
            horas = int(restante // 3600)
            minutos = int((restante % 3600) // 60)
            segundos = int(restante % 60)
            if horas > 0:
                tiempo_texto = f"{horas}h {minutos}m"
            elif minutos > 0:
                tiempo_texto = f"{minutos}m {segundos}s"
            else:
                tiempo_texto = f"{segundos}s"
            return await ctx.send(embed=embed_err(
                "⏳ Espera",
                f"Ya votaste a **{target.name}**. Puedes cambiar tu voto en **{tiempo_texto}**."
            ))

    # ── Si ya votó antes (cambio de voto) ─────────────────
    if voto_actual:
        valor_anterior = voto_actual["valor"]
        # Restar el voto anterior
        if valor_anterior == 1:
            reputacion_db[target.id]["positivos"] -= 1
        elif valor_anterior == -1:
            reputacion_db[target.id]["negativos"] -= 1

        # Determinar mensaje de cambio
        if valor_anterior == 1 and nuevo_valor == -1:
            mensaje_cambio = "cambiaste tu voto de 👍 a 👎"
        elif valor_anterior == -1 and nuevo_valor == 1:
            mensaje_cambio = "cambiaste tu voto de 👎 a 👍"
        else:
            mensaje_cambio = f"actualizaste tu voto a {tipo_texto}"

    # ── Si es voto nuevo ──────────────────────────────────
    else:
        mensaje_cambio = f"votaste {tipo_texto}"

    # Aplicar nuevo voto
    if nuevo_valor == 1:
        reputacion_db[target.id]["positivos"] += 1
    else:
        reputacion_db[target.id]["negativos"] += 1

    # Guardar el voto con timestamp
    reputacion_db[target.id]["votos_recibidos"][ctx.author.id] = {
        "valor": nuevo_valor,
        "timestamp": ahora
    }

    guardar_reputacion()
    if ctx.guild:
        from nexus_community_live import record_vote, vote_result
        record_vote(ctx.guild.id,ctx.author.id,target.id,nuevo_valor)
        return await vote_result(ctx,target,nuevo_valor,reputacion_db[target.id],get_guild_cfg(ctx.guild.id))

    total = reputacion_db[target.id]["positivos"] + reputacion_db[target.id]["negativos"]
    await ctx.send(embed=embed_ok(
        f"{emoji} {mensaje_cambio}",
        f"**{target.name}** ahora tiene:\n"
        f"👍 **{reputacion_db[target.id]['positivos']}** positivos\n"
        f"👎 **{reputacion_db[target.id]['negativos']}** negativos\n"
        f"📊 Total de votos: **{total}**"
    ))

@bot.hybrid_command(name="upvote", aliases=["+1"])
async def cmd_upvote(ctx, miembro: discord.Member):
    """Dar +1 de reputación a un usuario (puedes cambiar tu voto cada 1 hora)"""
    await _cambiar_voto(ctx, miembro, 1, "positivo", "👍")

@bot.hybrid_command(name="downvote", aliases=["-1"])
async def cmd_downvote(ctx, miembro: discord.Member):
    """Dar -1 de reputación a un usuario (puedes cambiar tu voto cada 1 hora)"""
    await _cambiar_voto(ctx, miembro, -1, "negativo", "👎")

@bot.hybrid_command(name="afk",description="Activa tu estado ausente en este servidor")
@commands.guild_only()
async def cmd_afk(ctx,motivo:str='Ausente'):
    from nexus_v14 import set_afk
    try:await set_afk(bot,ctx.author,motivo)
    except ValueError as exc:return await ctx.send(str(exc),ephemeral=True)
    await ctx.send(f'✦ {ctx.author.mention} está AFK desde <t:{int(datetime.now(timezone.utc).timestamp())}:F>. Hasta que vuelva a hablar.',allowed_mentions=discord.AllowedMentions(everyone=False,roles=False,users=[ctx.author],replied_user=False))

@bot.hybrid_command(name="votesemanal",description="Ranking de votos de los últimos siete días en este servidor")
@commands.guild_only()
async def cmd_votesemanal(ctx):
    from nexus_community_live import weekly_result
    await weekly_result(ctx,get_guild_cfg(ctx.guild.id))

@bot.hybrid_command(name="votostatus")
async def cmd_votostatus(ctx, miembro: discord.Member = None):
    """Ver tu historial de votos hacia otros usuarios"""
    miembro = miembro or ctx.author

    if miembro.id not in reputacion_db:
        return await ctx.send(embed=embed_info("Sin votos", f"**{miembro.name}** no ha votado a nadie."))

    votos_emitidos = []
    for target_id, voto_info in reputacion_db[miembro.id].get("votos_recibidos", {}).items():
        # Esto es confuso: "votos_recibidos" es hacia ÉL, no los que él emitió.
        # Necesitamos una estructura separada para votos emitidos.
        pass

    # Por ahora, mostramos los votos que ha RECIBIDO (eso ya lo hace /informacion votostatus)
    await ctx.send(embed=embed_info(
        "ℹ️ Info",
        f"Usa `/informacion votostatus @{miembro.name if miembro != ctx.author else 'tu'}` para ver los votos que ha recibido.\n"
        f"Este comando mostrará pronto tus votos emitidos."
    ))

@bot.hybrid_command(name="resetvotos")
@solo_owners()
async def cmd_reset_votos(ctx, miembro: discord.Member):
    """Resetea TODOS los votos de un usuario (solo owners)"""
    if miembro.id in reputacion_db:
        reputacion_db[miembro.id] = {"positivos": 0, "negativos": 0, "votos_recibidos": {}}
        guardar_reputacion()
        await ctx.send(embed=embed_ok("🔄 Votos reseteados", f"Todos los votos de **{miembro.name}** han sido eliminados."))
    else:
        await ctx.send(embed=embed_err("Sin votos", f"**{miembro.name}** no tiene ningún voto registrado."))

# ============================================================
# MÓDULO: COMANDO /channelinfo
# ============================================================

@bot.command(name="channelinfo", aliases=["cinfo"])
@solo_owners_o_admins()
async def cmd_channelinfo(ctx, canal: discord.TextChannel = None):
    """Muestra información detallada del canal"""
    canal = canal or ctx.channel

    e = NexusEmbed(title=f"📊 Info del canal: #{canal.name}", color=0x3498db)
    e.add_field(name="🆔 ID", value=f"`{canal.id}`", inline=True)
    e.add_field(name="📁 Categoría", value=canal.category.name if canal.category else "Sin categoría", inline=True)
    e.add_field(name="📅 Creado", value=canal.created_at.strftime("%d/%m/%Y %H:%M"), inline=True)
    e.add_field(name="📝 Tópico", value=canal.topic or "Sin tópico", inline=False)
    e.add_field(name="🔒 Privado", value="✅ Sí" if canal_es_privado(canal) else "❌ No", inline=True)
    e.add_field(name="🔊 NSFW", value="✅ Sí" if canal.is_nsfw() else "❌ No", inline=True)
    e.add_field(name="💬 Posición", value=canal.position, inline=True)
    e.add_field(name="🔗 Mención", value=canal.mention, inline=True)

    # Permisos del rol @everyone
    everyone = ctx.guild.default_role
    overwrite = canal.overwrites_for(everyone)
    permisos = []
    if overwrite.send_messages is False:
        permisos.append("❌ Enviar mensajes")
    elif overwrite.send_messages is True:
        permisos.append("✅ Enviar mensajes")
    if overwrite.read_messages is False:
        permisos.append("❌ Ver canal")
    elif overwrite.read_messages is True:
        permisos.append("✅ Ver canal")

    if permisos:
        e.add_field(name="👥 Permisos @everyone", value="\n".join(permisos), inline=True)

    await ctx.send(embed=e)

@bot.tree.command(name="channelinfo", description="Muestra información del canal")
@app_commands.describe(canal="Canal a consultar (opcional)")
async def slash_channelinfo(interaction: discord.Interaction, canal: discord.TextChannel = None):
    if not await slash_es_owner_o_admin(interaction):
        return
    canal = canal or interaction.channel

    e = NexusEmbed(title=f"📊 Info del canal: #{canal.name}", color=0x3498db)
    e.add_field(name="🆔 ID", value=f"`{canal.id}`", inline=True)
    e.add_field(name="📁 Categoría", value=canal.category.name if canal.category else "Sin categoría", inline=True)
    e.add_field(name="📅 Creado", value=canal.created_at.strftime("%d/%m/%Y %H:%M"), inline=True)
    e.add_field(name="🔒 Privado", value="✅ Sí" if canal_es_privado(canal) else "❌ No", inline=True)
    await themed_interaction_send(interaction, embed=e, ephemeral=True)

# ============================================================
# MÓDULO: HISTORIAL DE SANCIONES EXPORTABLE
# ============================================================

@bot.command(name="exportarsanciones")
@solo_owners()
async def cmd_exportar_sanciones(ctx, miembro: discord.Member = None):
    """Exporta el historial de sanciones a un archivo de texto"""
    if miembro:
        usuarios = [miembro]
    else:
        usuarios = [m for m in ctx.guild.members if not m.bot]

    contenido = f"📋 HISTORIAL DE SANCIONES - {ctx.guild.name}\n"
    contenido += f"Fecha exportación: {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M:%S')}\n"
    contenido += f"Servidor ID: {ctx.guild.id}\n"
    contenido += "=" * 60 + "\n\n"

    for usuario in usuarios:
        warns = guild_warns(ctx.guild,usuario.id)
        contenido += f"\n【 {usuario} ({usuario.id}) 】\n"
        contenido += f"📅 Unión: {usuario.joined_at.strftime('%d/%m/%Y') if usuario.joined_at else 'Desconocida'}\n"
        contenido += f"⚠️ Warns totales: {len(warns)}\n"

        if warns:
            contenido += "Lista de warns:\n"
            for i, w in enumerate(warns, 1):
                contenido += f"  {i}. [{w['fecha']}] {w['razon']}\n"
        else:
            contenido += "  Sin advertencias ✅\n"

        # Verificar si está muteado actualmente
        muted_role = await obtener_o_crear_muted_role(ctx.guild)
        if muted_role in usuario.roles:
            contenido += "🔇 Estado actual: MUTEADO\n"

        contenido += "\n" + "-" * 40 + "\n"

    # Crear archivo
    import io
    archivo = io.StringIO(contenido)
    file = discord.File(io.BytesIO(archivo.getvalue().encode('utf-8')), filename=f"sanciones_{ctx.guild.name}_{datetime.now().strftime('%Y%m%d')}.txt")

    await ctx.send(embed=embed_ok("📄 Exportación completada", f"Archivo generado con {len(usuarios)} usuario(s)"), file=file)

@bot.tree.command(name="exportarsanciones", description="Exporta historial de sanciones a un archivo")
@app_commands.describe(miembro="Usuario específico (opcional)")
async def slash_exportar_sanciones(interaction: discord.Interaction, miembro: discord.Member = None):
    if not await slash_es_owner(interaction):
        return
    await interaction.response.defer(ephemeral=True)

    if miembro:
        usuarios = [miembro]
    else:
        usuarios = [m for m in interaction.guild.members if not m.bot]

    contenido = f"📋 HISTORIAL DE SANCIONES - {interaction.guild.name}\n"
    contenido += f"Fecha: {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M:%S')}\n"
    contenido += "=" * 60 + "\n\n"

    for usuario in usuarios:
        warns = guild_warns(interaction.guild,usuario.id)
        contenido += f"\n【 {usuario} ({usuario.id}) 】\n"
        contenido += f"⚠️ Warns: {len(warns)}\n"
        if warns:
            for i, w in enumerate(warns, 1):
                contenido += f"  {i}. {w['razon']}\n"
        contenido += "\n"

    archivo = io.StringIO(contenido)
    file = discord.File(io.BytesIO(archivo.getvalue().encode('utf-8')), filename=f"sanciones_{interaction.guild.name}.txt")
    await interaction.followup.send(file=file, ephemeral=True)

# ============================================================
# MÓDULO: SISTEMA DE SUGERENCIAS CON VOTACIÓN
# ============================================================

sugerencias_db = []
sugerencias_counter = 0
SUGERENCIAS_FILE = "sugerencias_data.json"
SUGERENCIAS_CANAL_ID = None  # Configurable por servidor

def cargar_sugerencias():
    global sugerencias_db, sugerencias_counter
    if os.path.exists(SUGERENCIAS_FILE):
        try:
            with open(SUGERENCIAS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                sugerencias_db = data.get("sugerencias", [])
                sugerencias_counter = data.get("counter", 0)
                print(f"  ✅ Cargadas {len(sugerencias_db)} sugerencias")
        except Exception as e:
            print(f"  ⚠️ Error cargando sugerencias: {e}")

def guardar_sugerencias():
    try:
        with open(SUGERENCIAS_FILE, "w", encoding="utf-8") as f:
            json.dump({"sugerencias": sugerencias_db, "counter": sugerencias_counter}, f, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando sugerencias: {e}")


class VotacionSugerenciaView(discord.ui.View):
    def __init__(self, sugg_id, author_id):
        super().__init__(timeout=None)
        self.sugg_id = sugg_id
        self.author_id = author_id

    @discord.ui.button(label="👍 Upvote", style=discord.ButtonStyle.success, custom_id="sugerencia_upvote")
    async def upvote_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._votar(interaction, "upvote")

    @discord.ui.button(label="👎 Downvote", style=discord.ButtonStyle.danger, custom_id="sugerencia_downvote")
    async def downvote_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._votar(interaction, "downvote")

    async def _votar(self, interaction, tipo):
        if not interaction.guild:return await interaction.response.send_message('Servidor requerido.',ephemeral=True)
        for sug in local_records(get_guild_cfg(interaction.guild.id),'suggestions'):
            if (self.sugg_id is None or sug["id"] == self.sugg_id) and str(sug.get('message_id'))==str(getattr(interaction.message,'id',None)) and str(sug.get('channel_id'))==str(interaction.channel_id):
                if str(interaction.user.id) in sug["votantes"]:
                    await interaction.response.send_message(embed=embed_warn("Ya votaste", "No puedes votar dos veces la misma sugerencia."), ephemeral=True)
                    return
                if tipo == "upvote":
                    sug["upvotes"] += 1
                else:
                    sug["downvotes"] += 1
                sug["votantes"][str(interaction.user.id)] = tipo
                guardar_guild_configs()
                await interaction.response.send_message(embed=embed_ok("✅ Voto registrado", f"Tu {tipo} ha sido contado."), ephemeral=True)
                # Actualizar embed original
                channel = interaction.guild.get_channel(int(sug["channel_id"]))
                if channel:
                    try:
                        msg = await channel.fetch_message(sug["message_id"])
                        embed = msg.embeds[0] if msg.embeds else None
                        if embed:
                            for i, field in enumerate(embed.fields):
                                if field.name == "📊 Votos":
                                    embed.set_field_at(i, name="📊 Votos", value=f"👍 {sug['upvotes']} | 👎 {sug['downvotes']}")
                                    await msg.edit(embed=embed)
                    except Exception:
                        pass
                return
        await interaction.response.send_message(embed=embed_err("Error", "No se encontró la sugerencia."), ephemeral=True)

@bot.listen('on_ready')
async def register_v121_suggestion_view():
    if not getattr(bot,'v121_suggestion_view_registered',False):
        bot.add_view(VotacionSugerenciaView(None,None));bot.v121_suggestion_view_registered=True

@bot.hybrid_command(name="sugerir")
async def cmd_sugerir(ctx, *, texto: str):
    """Envía una sugerencia al canal de sugerencias"""
    if not ctx.guild:return
    records=local_records(get_guild_cfg(ctx.guild.id),"suggestions")
    if len(records)>=1000:return await ctx.send(embed=embed_err("Límite de sugerencias","Contacta al staff."))

    # Buscar canal de sugerencias
    canal_sugerencias = discord.utils.get(ctx.guild.text_channels, name="sugerencias")
    if not canal_sugerencias:
        canal_sugerencias = next((c for c in ctx.guild.text_channels if c.name.rsplit("・",1)[-1] in {"sugerencias","suggestions"}),None)
    if not canal_sugerencias:
        return await ctx.send(embed=embed_err("Canal no configurado", "El administrador debe crear un canal llamado `#sugerencias` o `#suggestions`."))

    sugerencias_counter = local_next_id(records)

    embed_sug = NexusEmbed(
        title=f"💡 Sugerencia #{sugerencias_counter}",
        description=texto,
        color=0x3498db,
        timestamp=datetime.now(timezone.utc)
    )
    embed_sug.set_author(name=str(ctx.author), icon_url=ctx.author.display_avatar.url)
    embed_sug.add_field(name="📊 Votos", value="👍 0 | 👎 0", inline=True)
    embed_sug.add_field(name="📌 Estado", value="⏳ Pendiente", inline=True)
    embed_sug.set_footer(text=f"Nexus Studios © · Sugerencia #{sugerencias_counter}")

    view = VotacionSugerenciaView(sugerencias_counter, ctx.author.id)
    record = {
        "id": sugerencias_counter,
        "author_id": ctx.author.id,
        "author_name": str(ctx.author),
        "texto": texto,
        "upvotes": 0,
        "downvotes": 0,
        "votantes": {},
        "status": "pending",
        "message_id": None,
        "channel_id": canal_sugerencias.id,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    records.append(record);guardar_guild_configs()
    try:
        msg=await canal_sugerencias.send(embed=embed_sug,view=view,allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        records.remove(record);guardar_guild_configs();raise
    record["message_id"]=msg.id;guardar_guild_configs()
    await ctx.send(embed=embed_ok("✅ Sugerencia enviada", f"Tu sugerencia #{sugerencias_counter} fue publicada en {canal_sugerencias.mention}"))

@bot.hybrid_command(name="sugerencias")
@solo_owners_o_admins()
async def cmd_ver_sugerencias(ctx, estado: str = "pending"):
    """Ver sugerencias por estado: pending, approved, denied"""
    if not ctx.guild:return
    filtradas = [s for s in local_records(get_guild_cfg(ctx.guild.id),"suggestions") if s["status"] == estado]
    if not filtradas:
        return await ctx.send(embed=embed_info(f"Sugerencias {estado}", "No hay sugerencias en este estado."))

    lineas = []
    for s in filtradas[:15]:
        lineas.append(f"**#{s['id']}** — {s['texto'][:50]}... | 👍 {s['upvotes']} 👎 {s['downvotes']} | Por: {s['author_name']}")

    e = NexusEmbed(title=f"📋 Sugerencias — {estado.upper()} ({len(filtradas)})", description="\n".join(lineas), color=0x3498db)
    e.set_footer(text=f"Usa /comunidad aprobar_sug <id> o /comunidad denegar_sug <id>")
    await ctx.send(embed=e)

@bot.hybrid_command(name="aprobar_sug")
@solo_owners_o_admins()
async def cmd_aprobar_sugerencia(ctx, sugerencia_id: int):
    """Aprobar una sugerencia"""
    if not ctx.guild:return
    for s in local_records(get_guild_cfg(ctx.guild.id),"suggestions"):
        if s["id"] == sugerencia_id and s["status"] == "pending":
            s["status"] = "approved"
            guardar_guild_configs()
            # Actualizar embed original
            canal = ctx.guild.get_channel(int(s["channel_id"]))
            if canal:
                try:
                    msg = await canal.fetch_message(s["message_id"])
                    embed = msg.embeds[0]
                    for i, field in enumerate(embed.fields):
                        if field.name == "📌 Estado":
                            embed.set_field_at(i, name="📌 Estado", value="✅ Aprobada")
                            await msg.edit(embed=embed)
                            break
                except Exception:
                    pass
            await ctx.send(embed=embed_ok("Sugerencia aprobada", f"Sugerencia #{sugerencia_id} ha sido aprobada."))
            return
    await ctx.send(embed=embed_err("No encontrada", f"No hay sugerencia pendiente con ID {sugerencia_id}."))

@bot.hybrid_command(name="denegar_sug")
@solo_owners_o_admins()
async def cmd_denegar_sugerencia(ctx, sugerencia_id: int, *, razon: str = "Sin razón"):
    """Denegar una sugerencia"""
    if not ctx.guild:return
    for s in local_records(get_guild_cfg(ctx.guild.id),"suggestions"):
        if s["id"] == sugerencia_id and s["status"] == "pending":
            s["status"] = "denied"
            guardar_guild_configs()
            canal = ctx.guild.get_channel(int(s["channel_id"]))
            if canal:
                try:
                    msg = await canal.fetch_message(s["message_id"])
                    embed = msg.embeds[0]
                    for i, field in enumerate(embed.fields):
                        if field.name == "📌 Estado":
                            embed.set_field_at(i, name="📌 Estado", value=f"❌ Denegada\nRazón: {razon}")
                            await msg.edit(embed=embed)
                            break
                except Exception:
                    pass
            await ctx.send(embed=embed_ok("Sugerencia denegada", f"Sugerencia #{sugerencia_id} denegada.\nRazón: {razon}"))
            return
    await ctx.send(embed=embed_err("No encontrada", f"No hay sugerencia pendiente con ID {sugerencia_id}."))

@bot.hybrid_command(name="setrolverificacion")
@solo_owners()
async def cmd_setrolverificacion(ctx, *, nombre_rol: str = None):
    """
    Configura el rol que se asigna al pasar el captcha.
    /filtros setrolverificacion Miembro Verificado
    /filtros setrolverificacion         → ver el rol actual
    """
    cfg = get_guild_cfg(ctx.guild.id)

    if nombre_rol is None:
        actual = cfg.get("rol_verificacion", CAPTCHA_ROL_NOMBRE)
        rol_obj = discord.utils.get(ctx.guild.roles, name=actual)
        if rol_obj:
            estado = f"{rol_obj.mention} ✅ (existe en el servidor)"
        else:
            estado = f"`{actual}` ⚠️ (no existe aún, se creará al verificar)"
        return await ctx.send(embed=embed_info(
            "🎭 Rol de verificación actual",
            f"Rol configurado: {estado}\n\n"
            f"Cámbialo con `/filtros setrolverificacion <nombre del rol>`"
        ))

    cfg["rol_verificacion"] = nombre_rol
    guardar_guild_configs()

    rol_obj = discord.utils.get(ctx.guild.roles, name=nombre_rol)
    if rol_obj:
        descripcion = f"Al pasar el captcha se asignará: {rol_obj.mention}"
    else:
        descripcion = (
            f"Rol guardado: `{nombre_rol}`\n"
            f"⚠️ El rol **no existe** aún en el servidor. "
            f"Se creará automáticamente cuando alguien pase el captcha."
        )

    await ctx.send(embed=embed_ok("✅ Rol de verificación actualizado", descripcion))
    await log_guild(bot, ctx.guild, "🎭 Rol verificación cambiado",
                    f"**{ctx.author}** configuró el rol: `{nombre_rol}`",
                    color=0x3498db)
    
# ============================================================
#         COMANDOS ANTI-LINKS (CORREGIDOS)
# ============================================================

@bot.hybrid_command(name="antilinks")
@solo_owners()
async def cmd_antilinks(ctx, modo: str = None):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'AntiLinks')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")


# ✅ AÑADE PERSISTENCIA REAL
@bot.hybrid_command(name="antilinks_add")
@solo_owners()
async def cmd_antilinks_add(ctx, dominio: str):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'AntiLinks')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")


@bot.hybrid_command(name="antilinks_remove")
@solo_owners()
async def cmd_antilinks_remove(ctx, dominio: str):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'AntiLinks')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")


@bot.hybrid_command(name="antilinks_list")
@solo_owners()
async def cmd_antilinks_list(ctx):
    from nexus_v12 import dashboard_only
    if ctx.interaction: return await dashboard_only(ctx.interaction,'AntiLinks')
    await ctx.send("Configura esta función en https://www.nexusforms.lat/dashboard")

@bot.hybrid_command(name="test_welcome")
@solo_owners()
async def cmd_test_welcome(ctx):
    """Prueba manualmente el sistema de bienvenida"""
    cfg = get_guild_cfg(ctx.guild.id)
    channel_id = cfg.get("welcome_channel")
    
    if not channel_id:
        return await ctx.send(embed=embed_err("Error", "No has configurado el canal de bienvenida.\nUsa: `/ajustes setwelcome #canal`"))
    
    channel = ctx.guild.get_channel(channel_id)
    if not channel:
        return await ctx.send(embed=embed_err("Error", f"El canal con ID {channel_id} ya no existe."))
    
    # Probar permisos
    perms = channel.permissions_for(ctx.guild.me)
    if not perms.send_messages:
        return await ctx.send(embed=embed_err("Sin permisos", f"No tengo permiso para enviar mensajes en {channel.mention}"))
    if cfg.get("welcome_mode")!="text" and not perms.embed_links and cfg.get("welcome_card_template","original")=="original":
        return await ctx.send(embed=embed_warn("Sin permisos de embed", f"No puedo enviar embeds en {channel.mention}. Cambia el formato a texto o concede el permiso."))
    
    # Enviar prueba - CORREGIDO: usar ctx.author en lugar de member
    mensaje_template = cfg.get("welcome_message", "🎉 ¡Bienvenido(a) {mencion} a **{server}**! Somos {miembros} miembros")
    try:
        welcome_msg = mensaje_template.format(
            mencion=ctx.author.mention,
            user=str(ctx.author),
            server=ctx.guild.name,
            miembros=ctx.guild.member_count
        )
    except KeyError as e:
        # Si hay error con los placeholders, usar mensaje simple
        welcome_msg = f"🎉 ¡Bienvenido(a) {ctx.author.mention} a **{ctx.guild.name}**!"
        await ctx.send(embed=embed_warn("Placeholder inválido", f"El placeholder `{e}` no es válido. Usa: {{mencion}}, {{user}}, {{server}}, {{miembros}}"))
    
    embed = NexusEmbed(
        title="🎉 ¡PRUEBA DE BIENVENIDA!",
        description=welcome_msg,
        color=0x2ecc71,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_thumbnail(url=ctx.author.display_avatar.url)
    embed.set_footer(text="Esto es una prueba | ID: " + str(ctx.author.id))
    
    img_url = cfg.get("welcome_image_url")
    if img_url:
        embed.set_image(url=img_url)
    
    from nexus_welcome_links import button_options
    link_opts=button_options(ctx.guild,cfg,"welcome")
    from nexus_member_cards import send_member_card
    from nexus_embed_studio import policy
    if not policy().get('evento bienvenida',{}).get('locked') and cfg.get('welcome_card_template','original')!='original':
        if ctx.interaction and not ctx.interaction.response.is_done():await ctx.defer()
        if await send_member_card(channel,ctx.author,cfg,'welcome',embed,welcome_msg,link_opts,preview=True):
            return await ctx.send(embed=embed_ok('Prueba enviada',f'Tarjeta enviada a {channel.mention}'))
    from nexus_embed_studio import uploaded_banner
    opts=uploaded_banner(embed,cfg['welcome_upload']) if cfg.get('welcome_upload') and perms.attach_files else auto_banner(embed,ctx.guild,kind='welcome',channel=channel)
    if cfg.get("welcome_mode")=="text":
        content=welcome_msg
        banner_url=getattr(embed.image,'url',None)
        if banner_url and not str(banner_url).startswith('attachment://'):
            content=(content+'\n'+str(banner_url))[:1990]
        await channel.send(content,**opts,**link_opts,allowed_mentions=discord.AllowedMentions.none())
    else:
        await channel.send(embed=embed,**opts,**link_opts,allowed_mentions=discord.AllowedMentions.none())
    await ctx.send(embed=embed_ok("✅ Prueba enviada", f"Mensaje enviado a {channel.mention}"))

# ============================================================
# ════════════════════════════════════════════════════════════
#         NUEVAS FUNCIONALIDADES AGREGADAS
# ════════════════════════════════════════════════════════════
# ============================================================

# ──────────────────────────────────────────────────────────
# 1. BACKUP AUTOMÁTICO CADA 12 HORAS + SNAPSHOTS
# ──────────────────────────────────────────────────────────

AUTO_BACKUP_INTERVALO_HORAS = 12
SNAPSHOTS_MAX_POR_SERVIDOR = 5
snapshots_db = {}

@tasks.loop(hours=AUTO_BACKUP_INTERVALO_HORAS)
async def auto_backup_loop():
    from nexus_v12 import rank
    for guild in bot.guilds:
        if rank(bot,guild)>=3: await realizar_backup_automatico(guild)

async def realizar_backup_automatico(guild):
    try:
        canales = [{"id": ch.id, "name": ch.name, "type": str(ch.type), "position": ch.position} for ch in guild.channels]
        roles = []
        for rol in guild.roles:
            if rol.name != "@everyone":
                roles.append({"id": rol.id, "name": rol.name, "color": rol.color.value, "permissions": rol.permissions.value})
        snapshot = {"timestamp": datetime.now(timezone.utc).isoformat(), "canales": canales, "roles": roles}
        if guild.id not in snapshots_db:
            snapshots_db[guild.id] = []
        snapshots_db[guild.id].insert(0, snapshot)
        if len(snapshots_db[guild.id]) > SNAPSHOTS_MAX_POR_SERVIDOR:
            snapshots_db[guild.id] = snapshots_db[guild.id][:SNAPSHOTS_MAX_POR_SERVIDOR]
        with open(f"snapshot_{guild.id}.json", "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
        backup_data[guild.id] = snapshot
    except Exception:
        pass

@bot.hybrid_command(name="snapshots")
@solo_owners()
async def cmd_snapshots(ctx):
    if ctx.guild.id not in snapshots_db or not snapshots_db[ctx.guild.id]:
        return await ctx.send(embed=embed_info("Sin snapshots", "No hay snapshots guardados."))
    snapshots = snapshots_db[ctx.guild.id][:5]
    lineas = [f"**{i}.** `{datetime.fromisoformat(s['timestamp']).strftime('%d/%m/%Y %H:%M:%S')}`" for i, s in enumerate(snapshots, 1)]
    e = NexusEmbed(title=f"📸 Snapshots", description="\n".join(lineas), color=0x3498db)
    await ctx.send(embed=e)

@bot.hybrid_command(name="restaurar_snapshot")
@solo_owners()
async def cmd_restaurar_snapshot(ctx, numero: int):
    if ctx.guild.id not in snapshots_db or numero < 1 or numero > len(snapshots_db[ctx.guild.id]):
        return await ctx.send(embed=embed_err("Error", "Snapshot no encontrado."))
    snapshot = snapshots_db[ctx.guild.id][numero - 1]
    roles_actuales = {r.name: r for r in ctx.guild.roles if r.name != "@everyone"}
    for nombre, rol in roles_actuales.items():
        if nombre not in [r["name"] for r in snapshot.get("roles", [])]:
            try:
                await rol.delete()
            except:
                pass
    await ctx.send(embed=embed_ok("✅ Instant Rollback", f"Restaurado snapshot del {snapshot['timestamp'][:19]}"))

# ──────────────────────────────────────────────────────────
# 2. ANTI-WEBHOOK MALICIOSO
# ──────────────────────────────────────────────────────────

webhook_tracker = defaultdict(list)

@bot.event
async def on_webhook_update(channel):
    try:
        async for entry in channel.guild.audit_logs(limit=1, action=discord.AuditLogAction.webhook_create):
            if es_owner(entry.user.id):
                return
            ahora = datetime.now(timezone.utc)
            webhook_tracker[channel.guild.id] = [t for t in webhook_tracker[channel.guild.id] if (ahora - t).total_seconds() < 10]
            webhook_tracker[channel.guild.id].append(ahora)
            if len(webhook_tracker[channel.guild.id]) >= 2:
                webhook_tracker[channel.guild.id] = []
                member = channel.guild.get_member(entry.user.id)
                for wh in await channel.guild.webhooks():
                    if wh.user and wh.user.id == entry.user.id:
                        try:
                            await wh.delete()
                        except:
                            pass
                if member:
                    try:
                        await channel.guild.ban(member, reason="Anti-Webhook: creación masiva")
                    except:
                        pass
            break
    except:
        pass

# ──────────────────────────────────────────────────────────
# 3. ANTI-BOT ACCOUNTS + DETECCIÓN VPN/PROXY (MEJORADA)
# ──────────────────────────────────────────────────────────

BOT_ACCOUNT_PATRONES = [
    r'^[A-Za-z]{3,6}\d{4,}$',      # Letras + 4+ números
    r'^[a-z]+\d+$',                  # Solo letras minúsculas + números
    r'^[A-Za-z0-9]{8,}$',           # Solo alfanumérico largo
    r'^user\d{5,}$',                 # user123456
    r'^member\d{4,}$',               # member1234
    r'^\w{10,}$',                    # Más de 10 caracteres alfanuméricos
]

# Patrones que sugieren VPN/Proxy en el nombre
VPN_NAME_PATRONES = [
    r'vpn', r'proxy', r'cloud', r'datacenter', r'host', r'vps',
    r'nord', r'express', r'surf', r'wind', r'mullvad', r'pia',
    r'cyber', r'ghost', r'hide', r'private', r'secure'
]

def es_cuenta_sospechosa(member: discord.Member) -> dict:
    """Detecta si una cuenta tiene características de bot o VPN/proxy"""
    puntos = 0
    razones = []
    
    # ── Patrón de nombre de bot ───────────────────────────
    for patron in BOT_ACCOUNT_PATRONES:
        if re.match(patron, member.name, re.IGNORECASE):
            puntos += 25
            razones.append(f"Nombre con patrón de bot: `{member.name}`")
            break
    
    # ── Patrón de nombre de VPN/Proxy ─────────────────────
    for patron in VPN_NAME_PATRONES:
        if re.search(patron, member.name.lower()):
            puntos += 15
            razones.append(f"Nombre sugiere VPN/Proxy: contiene '{patron}'")
            break
    
    # ── Sin avatar (común en cuentas desechables) ─────────
    if member.avatar is None:
        puntos += 15
        razones.append("Sin avatar personalizado")
    
    # ── Sin badges (cuenta sin actividad real) ────────────
    if not member.public_flags.value:
        puntos += 10
        razones.append("Sin badges (cuenta sin actividad)")
    
    # ── Cuenta extremadamente nueva ───────────────────────
    edad_dias = edad_cuenta(member)
    if edad_dias < 3:
        puntos += 30
        razones.append(f"Cuenta extremadamente nueva ({edad_dias} días) - POSIBLE VPN")
    elif edad_dias < 7:
        puntos += 20
        razones.append(f"Cuenta muy nueva ({edad_dias} días)")
    elif edad_dias < 14:
        puntos += 10
        razones.append(f"Cuenta reciente ({edad_dias} días)")
    
    # ── Nombre genérico + sin avatar + cuenta nueva ───────
    if edad_dias < 7 and member.avatar is None:
        puntos += 10
        razones.append("Perfil vacío + cuenta nueva (comportamiento VPN/proxy)")
    
    # ── Nombre con números desproporcionados ──────────────
    numeros = sum(c.isdigit() for c in member.name)
    if numeros >= 4 and len(member.name) - numeros <= 4:
        puntos += 10
        razones.append("Nombre con estructura de cuenta desechable")
    
    # ── Caracteres especiales inusuales ───────────────────
    if re.search(r'[āēīōūčšžß]', member.name, re.IGNORECASE):
        puntos += 5
        razones.append("Nombre con caracteres especiales inusuales")
    
    # ── Nombre muy corto o muy largo ──────────────────────
    if len(member.name) <= 3:
        puntos += 5
        razones.append("Nombre extremadamente corto")
    elif len(member.name) >= 20:
        puntos += 5
        razones.append("Nombre extremadamente largo")
    
    return {
        "puntos": min(puntos, 100),
        "razones": razones,
        "es_sospechoso": puntos >= 40,
        "nivel": "🔴 Alto" if puntos >= 60 else "🟡 Medio" if puntos >= 30 else "🟢 Bajo"
    }

# ──────────────────────────────────────────────────────────
# 4. RATE LIMITING PROGRESIVO
# ──────────────────────────────────────────────────────────

rate_limit_tracker = defaultdict(list)
RATE_ESCALAMIENTO = [5, 15, 30, 60, 120, 300]

async def verificar_rate_limit(message):
    uid = message.author.id
    
    # ⚠️ CRÍTICO: NO aplicar rate limit a bots
    if message.author.bot:
        return True
    
    if es_exento(uid,message.author):
        return True
        
    ahora = datetime.now(timezone.utc)
    
    # Limpiar entradas viejas
    rate_limit_tracker[(message.guild.id,uid)] = [r for r in rate_limit_tracker[(message.guild.id,uid)] if (ahora - r["ts"]).total_seconds() < 10]
    
    # Contar mensajes recientes
    mensajes_recientes = len(rate_limit_tracker[(message.guild.id,uid)])
    rate_limit_tracker[(message.guild.id,uid)].append({"ts": ahora})
    
    # Solo actuar si es EXCESIVO (>12 mensajes en 10 segundos para humanos)
    if mensajes_recientes > 12:
        infracciones = sum(1 for r in rate_limit_tracker[(message.guild.id,uid)] if (ahora - r["ts"]).total_seconds() < 86400 and r.get("tipo") == "infraccion")
        idx = min(infracciones, len(RATE_ESCALAMIENTO) - 1)
        minutos = RATE_ESCALAMIENTO[idx]
        
        # Marcar infracción
        rate_limit_tracker[(message.guild.id,uid)].append({"ts": ahora, "tipo": "infraccion"})
        
        # Enviar ADVERTENCIA antes de mutear (NO mutear directamente)
        try:
            await message.channel.send(
                embed=embed_warn(
                    "⚠️ Rate Limit",
                    f"{message.author.mention} estás enviando demasiados mensajes. Reduce la velocidad."
                ),
                delete_after=5
            )
        except:
            pass
        
        # Solo mutear si es MUY grave (>20 mensajes)
        if mensajes_recientes > 20:
            await aplicar_mute(message.author, minutos, f"Rate limit excesivo (infracción #{infracciones+1})")
            return False
        
        return True  # Permitir el mensaje pero con advertencia
    
    return True
# ──────────────────────────────────────────────────────────
# 5. ANTI-MASS DM
# ──────────────────────────────────────────────────────────

mass_dm_tracker = defaultdict(list)

async def on_private_message(message):
    # Discord exposes only DMs sent to this bot, not DMs between server members.
    if message.author.bot:return
    import time
    now=time.monotonic();key=message.author.id
    if len(mass_dm_tracker)>5000:mass_dm_tracker.clear()
    times=mass_dm_tracker[key];times[:]=[t for t in times if now-t<60];times.append(now)
    if len(times)==5:
        try:
            e=discord.Embed(title='✦ Anti-DM · Aviso',description='Estás enviando muchos mensajes a NexusGuard. Reduce la frecuencia. Este aviso no supervisa conversaciones privadas entre otros usuarios.',color=0xB93346);e.set_image(url='https://www.nexusforms.lat/studio/banner/dm_v142');await message.channel.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:pass

# ──────────────────────────────────────────────────────────
# 6. TRUST LEVELS
# ──────────────────────────────────────────────────────────

trust_db = {}
TRUST_FILE = "trust_data.json"

def cargar_trust():
    global trust_db
    if os.path.exists(TRUST_FILE):
        try:
            with open(TRUST_FILE, "r") as f:
                trust_db = {int(k): v for k, v in json.load(f).items()}
        except:
            pass

def guardar_trust():
    try:
        with open(TRUST_FILE, "w") as f:
            json.dump({str(k): v for k, v in trust_db.items()}, f)
    except:
        pass


def get_trust_level(member):
    if es_owner(member.id):
        return 4
    if member.id in whitelist_db:
        return 3
    return trust_db.get(member.id, {"level": 0}).get("level", 0)

def actualizar_trust(member, delta):
    uid = member.id
    if uid not in trust_db:
        trust_db[uid] = {"level": 0, "points": 0}
    trust_db[uid]["points"] = max(0, trust_db[uid]["points"] + delta)
    points = trust_db[uid]["points"]
    nivel = 0
    if points >= 5000:
        nivel = 4
    elif points >= 2000:
        nivel = 3
    elif points >= 500:
        nivel = 2
    elif points >= 100:
        nivel = 1
    if nivel != trust_db[uid]["level"]:
        trust_db[uid]["level"] = nivel
        guardar_trust()

def puede_enviar_link(member): return get_trust_level(member) >= 2
def puede_crear_invite(member): return get_trust_level(member) >= 1
def puede_mencionar_everyone(member): return get_trust_level(member) >= 3

@bot.hybrid_command(name="trust")
async def cmd_trust(ctx, miembro: discord.Member = None):
    miembro = miembro or ctx.author
    level = get_trust_level(miembro)
    niveles = {0: "🔴 Nuevo", 1: "🟡 Básico", 2: "🟢 Confiable", 3: "🔵 Muy confiable", 4: "🟣 Elite"}
    e = NexusEmbed(title=f"🔐 Trust Level", color=0x3498db)
    e.add_field(name="Nivel", value=niveles.get(level, "Desconocido"))
    await ctx.send(embed=e)

@bot.hybrid_command(name="addtrust")
@solo_owners()
async def cmd_addtrust(ctx, miembro: discord.Member, puntos: int):
    actualizar_trust(miembro, puntos)
    await ctx.send(embed=embed_ok("✅ Trust actualizado", f"+{puntos} puntos a {miembro.mention}"))

# ──────────────────────────────────────────────────────────
# 7. APPEAL AUTOMÁTICO (MEJORADO)
# ──────────────────────────────────────────────────────────

from discord.ui import Modal, TextInput

class AppealModal(Modal, title="Apelación"):
    user_id = TextInput(label="Tu ID de Discord", required=True)
    razon = TextInput(label="¿Por qué te banearon?", style=discord.TextStyle.paragraph, required=True)
    compromiso = TextInput(label="Compromiso", style=discord.TextStyle.paragraph, required=True)
    
    async def on_submit(self, interaction):
        global appeal_counter
        appeal_counter += 1
        appeals_db.append({
            "id": appeal_counter, "user_id": int(self.user_id.value), "user_name": str(interaction.user),
            "appeal_text": self.razon.value, "commitment": self.compromiso.value,
            "status": "pending", "timestamp": datetime.now(timezone.utc).isoformat()
        })
        guardar_datos("appeals")
        await interaction.response.send_message(embed=embed_ok("✅ Apelación enviada"), ephemeral=True)

@bot.tree.command(name="apelar", description="Abre formulario de apelación")
async def slash_apelar(interaction: discord.Interaction):
    modal = AppealModal()
    await interaction.response.send_modal(modal)

# ──────────────────────────────────────────────────────────
# 8. MULTI-IDIOMA
# ──────────────────────────────────────────────────────────

idiomas_usuarios = {}
IDIOMAS_FILE = "idiomas.json"

def cargar_idiomas():
    global idiomas_usuarios
    if os.path.exists(IDIOMAS_FILE):
        try:
            with open(IDIOMAS_FILE, "r") as f:
                idiomas_usuarios = {int(k): v for k, v in json.load(f).items()}
        except:
            pass

def guardar_idiomas():
    try:
        with open(IDIOMAS_FILE, "w") as f:
            json.dump({str(k): v for k, v in idiomas_usuarios.items()}, f)
    except:
        pass


@bot.hybrid_command(name="idioma")
async def cmd_idioma(ctx, idioma: str = None):
    from nexus_v14 import personal,save_personal,LANGS
    names={'es':'Español','en':'English','pt':'Português','de':'Deutsch','fr':'Français'}
    row=personal(ctx.author.id)
    if idioma is None:
        actual=row.get('lang',idiomas_usuarios.get(ctx.author.id,'es'))
        return await ctx.send(embed=embed_info('🌐 Language / Idioma',names.get(actual,actual)))
    lang=idioma.lower()
    if lang not in LANGS:return await ctx.send(embed=embed_err('Language / Idioma','es · en · pt · de · fr'))
    row['lang']=lang;save_personal(ctx.author.id,row)
    idiomas_usuarios[ctx.author.id]=lang;guardar_idiomas()
    title={'es':'Idioma guardado','en':'Language saved','pt':'Idioma salvo','de':'Sprache gespeichert','fr':'Langue enregistrée'}[lang]
    await ctx.send(embed=embed_ok(title,names[lang]))

# ──────────────────────────────────────────────────────────
# 9. COMANDOS EXTRA
# ──────────────────────────────────────────────────────────

import aiohttp

@bot.hybrid_command(name="weather", aliases=["clima"])
async def cmd_weather(ctx, *, ciudad: str):
    async with aiohttp.ClientSession() as session:
        try:
            url = f"https://wttr.in/{ciudad}?format=%C+%t+%w"
            async with session.get(url) as resp:
                if resp.status == 200:
                    data = await resp.text()
                    e = NexusEmbed(title=f"🌤️ Clima: {ciudad.title()}", description=data.strip(), color=0x3498db)
                    await ctx.send(embed=e)
        except:
            await ctx.send(embed=embed_err("Error", "No se pudo obtener el clima."))

@bot.hybrid_command(name="calc")
async def cmd_calc(ctx, *, expresion: str):
    expresion = expresion.replace(" ", "")
    if not re.match(r'^[\d\+\-\*\/\(\)\.]+$', expresion):
        return await ctx.send(embed=embed_err("Error", "Expresión inválida"))
    try:
        from nexus_ui import safe_calc
        resultado = safe_calc(expresion)
        e = NexusEmbed(title="🧮 Calculadora", color=0x2ecc71)
        e.add_field(name="Expresión", value=f"```{expresion}```")
        e.add_field(name="Resultado", value=f"```{resultado}```")
        await ctx.send(embed=e)
    except:
        await ctx.send(embed=embed_err("Error", "No se pudo calcular"))

@bot.hybrid_command(name="remindme", aliases=["recordar"])
async def cmd_remindme(ctx, tiempo: str, *, mensaje: str):
    from nexus_v14 import add_reminder
    m=re.fullmatch(r"([0-9]{1,9})([smhd])",tiempo.lower())
    if not m:return await ctx.send(embed=embed_err("Error","Usa: 10m, 2h, 1d"))
    try:add_reminder(ctx.author.id,int(m[1])*{"s":1,"m":60,"h":3600,"d":86400}[m[2]],mensaje)
    except ValueError as e:return await ctx.send(embed=embed_err("Recordatorio",str(e)))
    await ctx.send(embed=embed_ok("⏰ Recordatorio",f"Guardado: {tiempo}. Se entregará por MD; puedes editarlo en tus ajustes web."))

@bot.hybrid_command(name="antivpn")
@solo_owners()
async def cmd_antivpn(ctx, estado: str = "status"):
    """Controla la detección de VPN/Proxy. Uso: /seguridad antivpn on/off/status"""
    cfg = get_guild_cfg(ctx.guild.id)
    
    if estado.lower() == "on":
        cfg["anti_vpn_proxy"] = True
        guardar_guild_configs()
        await ctx.send(embed=embed_ok(
            "🛡️ Anti-VPN/Proxy activado",
            "Las cuentas con comportamiento sospechoso de VPN/proxy serán expulsadas automáticamente."
        ))
    elif estado.lower() == "off":
        cfg["anti_vpn_proxy"] = False
        guardar_guild_configs()
        await ctx.send(embed=embed_ok("Anti-VPN/Proxy desactivado"))
    else:
        st = "🟢 Activo" if cfg["anti_vpn_proxy"] else "🔴 Inactivo"
        await ctx.send(embed=embed_info(
            "🛡️ Anti-VPN/Proxy",
            f"Estado: **{st}**\n\n"
            f"**Cómo funciona:**\n"
            f"• Detecta cuentas con patrón de nombre de VPN/proxy\n"
            f"• Analiza edad de cuenta y presencia de avatar\n"
            f"• Detecta patrones de cuentas desechables\n"
            f"• Puntaje >70 → expulsión automática\n"
            f"• Puntaje >40 → solo logueo\n\n"
            f"⚠️ No detecta IP reales (limitación de Discord)"
        ))

# Agregá este comando TEMPORAL para ver cuántas instancias hay
@bot.hybrid_command(name="pid")
async def cmd_pid(ctx):
    import os
    await ctx.send(f"🆔 ID de esta instancia: `{os.getpid()}`")

# ============================================================
#         COMANDOS PARA USUARIOS NORMALES
# ============================================================

def build_user_catalog():
    available={c.qualified_name:c for c in bot.tree.walk_commands() if isinstance(c,app_commands.Command) and public_command(c.qualified_name)}
    groups=[('Comunidad y perfil',['nivel','top','profile','setdesc','informacion settitle','avatar','servericon','membercount','informacion banner','informacion serverbanner','upvote','downvote','informacion votostatus']),('Diversión y economía',['coins','daily','work','rob','8ball','memes','calc','time','weather','remindme','ping']),('Música y entretenimiento',['join','play','nowplaying','queue','skip','pause','resume','stop','leave','volume','loop','loopqueue','shuffle','remove','clearqueue']),('Asistente y conexiones',['ia preguntar','ia limpiar','webs ver','integraciones roblox','integraciones github','integraciones minecraft','integraciones youtube','integraciones tiktok','integraciones discord','integraciones spotify','integraciones instagram']),('Ayuda y comunidad',['ticket','report','apelar','sugerir','faq','alianzas','invite','ayuda','centro','vercomandosusers'])]
    e=NexusEmbed(title='✦ Tu centro de comandos',description=f'### Descubre NexusGuard\n> Herramientas disponibles para miembros de la comunidad.\n\n**{len(available)} comandos públicos en el catálogo.** Escribe `/` para consultar las opciones. Algunas funciones necesitan configuración o permisos del canal. ✦ = Premium.',color=0xD4AF60)
    e.set_author(name='NEXUSGUARD / COMMUNITY GUIDE',icon_url=bot.user.display_avatar.url if bot.user else None)
    extra=sorted(set(available)-{p for _,paths in groups for p in paths})
    if extra: groups.append(('Más herramientas',extra))
    from nexus_premium import plan_for
    for label,paths in groups:
        entries=[f'`/{p}`'+(' ✦' if plan_for(p) else '') for p in paths if p in available]
        if entries: e.add_field(name=label,value=' · '.join(entries),inline=False)
    e.set_footer(text='Nexus Studios • Explora, escucha y conecta')
    if bot.user: e.set_thumbnail(url=bot.user.display_avatar.url)
    return e

@bot.command(name="vercomandosusers",aliases=["comandosuser","usercommands","ucmds"])
async def cmd_vercomandosusers(ctx):
    await ctx.send(embed=build_user_catalog(),ephemeral=True)

@bot.tree.command(name="vercomandosusers",description="Explora el catálogo público de NexusGuard")
async def slash_vercomandosusers(interaction: discord.Interaction):
    await bot.v12_user_catalog(interaction)

@bot.hybrid_command(name="invite", aliases=["invitar", "addbot"])
async def cmd_invite(ctx):
    """Muestra el enlace para invitar a NEXUS GUARD, con formato configurable por servidor."""
    client_id = 1502774231178674267
    permissions = 8
    invite_url = f"https://discord.com/oauth2/authorize?client_id={client_id}&permissions={permissions}&integration_type=0&scope=bot+applications.commands"
    support_url = "https://discord.gg/PqTxgtysx6"
    dashboard_url = "https://www.nexusforms.lat/"
    custom_url = ''
    mode = 'embed'
    media = 'default'
    if ctx.guild:
        cfg = get_guild_cfg(ctx.guild.id)
        mode = str(cfg.get('invite_command_mode') or 'embed').strip().lower()
        media = str(cfg.get('invite_command_media') or 'default').strip().lower()
        custom_url = str(cfg.get('invite_command_custom_url') or '').strip()
    if mode not in ('embed', 'text'):
        mode = 'embed'
    if media not in ('default', 'custom', 'none'):
        media = 'default'
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label='Invitar a NexusGuard', url=invite_url, emoji='🛡️'))
    view.add_item(discord.ui.Button(label='Dashboard', url=dashboard_url, emoji='🌐'))
    view.add_item(discord.ui.Button(label='Soporte', url=support_url, emoji='💬'))
    if mode == 'text':
        lines = [
            '🛡️ **INVITAR A NEXUSGUARD**',
            '',
            'Protección, automoderación, backups, tickets y más para tu servidor.',
            f'Enlace: {invite_url}',
            f'Dashboard: {dashboard_url}',
            f'Soporte: {support_url}',
            '',
            'Permisos recomendados: Administrador para activar todas las protecciones automáticamente.',
        ]
        if media == 'custom' and custom_url.startswith('https://'):
            lines.append(custom_url)
        elif media == 'default':
            lines.append('https://www.nexusforms.lat/studio/banner/dashboard')
        await ctx.send('\n'.join(lines), view=view, allowed_mentions=discord.AllowedMentions.none())
        return
    e = studio_embed(
        'Invitar a NexusGuard',
        '### Protección lista para tu comunidad\n'
        '> Activa AntiRaid, AntiNuke, AntiScam, niveles, tickets, backups, avisos y herramientas de moderación en pocos pasos.',
        kind='shield',
        color=0xD4AF37,
    )
    e.set_author(name='NEXUSGUARD / INVITE CENTER', icon_url=bot.user.display_avatar.url if bot.user else None)
    if bot.user:
        e.set_thumbnail(url=bot.user.display_avatar.url)
    e.add_field(name='Enlace seguro', value=f'[Añadir NexusGuard]({invite_url})', inline=False)
    e.add_field(name='Incluye', value='• AntiRaid / AntiNuke\n• AntiScam / AntiInvite\n• Logs y restauración\n• Moderación y tickets\n• Dashboard y comunidad', inline=True)
    e.add_field(name='Recomendado', value='• Permiso Administrador\n• Configurar logs\n• Revisar dashboard\n• Vincular Premium si aplica', inline=True)
    e.add_field(name='Acceso rápido', value=f'[Dashboard]({dashboard_url})\n[Soporte]({support_url})', inline=False)
    opts = {}
    if media == 'default':
        opts = auto_banner(e, ctx.guild, kind='dashboard', channel=ctx.channel)
    elif media == 'custom' and custom_url.startswith('https://'):
        e.set_image(url=custom_url)
    e.set_footer(text='Los administradores pueden cambiar el estilo con /setinvite', icon_url=ctx.author.display_avatar.url)
    try:
        await ctx.send(embed=e, view=view, allowed_mentions=discord.AllowedMentions.none(), **opts)
    finally:
        if 'file' in opts:
            opts['file'].close()


@bot.hybrid_command(name="setinvite", description="Configura el estilo del comando /invite en este servidor")
async def cmd_setinvite(ctx, estilo: str = 'embed', banner: str = 'predeterminado', url: str = ''):
    if ctx.guild is None:
        return await ctx.send(embed=embed_err('Servidor requerido', 'Este ajuste solo puede cambiarse dentro de un servidor.'), ephemeral=True)
    perms = getattr(ctx.author, 'guild_permissions', None)
    allowed = ctx.author.id in config.OWNER_IDS or ctx.author.id == ctx.guild.owner_id or getattr(perms, 'administrator', False) or getattr(perms, 'manage_guild', False)
    if not allowed:
        return await ctx.send(embed=embed_err('Sin permiso', 'Solo el owner del servidor o un administrador pueden cambiar /invite.'), ephemeral=True)
    style_map = {'embed': 'embed', 'texto': 'text', 'text': 'text'}
    banner_map = {'predeterminado': 'default', 'default': 'default', 'personalizado': 'custom', 'custom': 'custom', 'png': 'custom', 'gif': 'custom', 'ninguno': 'none', 'none': 'none'}
    mode = style_map.get(str(estilo).strip().lower())
    media = banner_map.get(str(banner).strip().lower())
    if mode is None:
        return await ctx.send(embed=embed_err('Estilo inválido', 'Usa `embed` o `texto`.'), ephemeral=True)
    if media is None:
        return await ctx.send(embed=embed_err('Banner inválido', 'Usa `predeterminado`, `personalizado` o `ninguno`.'), ephemeral=True)
    url = str(url or '').strip()
    if media == 'custom' and not re.fullmatch(r'https://[^\s]+', url, re.I):
        return await ctx.send(embed=embed_err('URL inválida', 'Para `personalizado` debes indicar una URL `https://` de un GIF o PNG.'), ephemeral=True)
    cfg = get_guild_cfg(ctx.guild.id)
    cfg['invite_command_mode'] = mode
    cfg['invite_command_media'] = media
    cfg['invite_command_custom_url'] = url if media == 'custom' else ''
    guardar_guild_configs()
    preview = url if media == 'custom' else ('Banner predeterminado de NexusGuard' if media == 'default' else 'Sin imagen')
    e = embed_ok('Invite actualizado', f'Formato: `{mode}`\nBanner: `{media}`\nVista previa: {preview}')
    e.set_footer(text='Usa /invite para comprobar el resultado.')
    await ctx.send(embed=e, ephemeral=True)

# ============================================================
#         COMANDO YIMMENUS - retirado del catálogo público
# ============================================================

@bot.command(name="_legacy_yimmenus", hidden=True)
@solo_owners()
async def cmd_yimmenus(ctx):
    await ctx.send(embed=embed_info('Comando retirado', 'YimMenus fue retirado del catálogo público y ya no se registra como slash command.'))

# ════════════════════════════════════════════════════════════
#  SECCIÓN 2 — SISTEMA DE ALIANZAS
#  Pega esto como nueva sección en main.py
# ════════════════════════════════════════════════════════════

alianzas_db  = {}
ALIANZAS_FILE = "alianzas_data.json"
 
def cargar_alianzas():
    global alianzas_db
    if os.path.exists(ALIANZAS_FILE):
        try:
            with open(ALIANZAS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                alianzas_db = {int(k): v for k, v in data.items()}
                print(f"  ✅ Alianzas cargadas: {sum(len(v) for v in alianzas_db.values())} entrada(s)")
        except Exception as e:
            print(f"  ⚠️ Error cargando alianzas: {e}")
    else:
        print("  📝 Sin alianzas_data.json")
 
def guardar_alianzas():
    atomic_json(ALIANZAS_FILE,{str(k):v for k,v in alianzas_db.items()})

# Llama cargar_alianzas() dentro de on_ready, DESPUÉS de cargar_guild_configs()
 
 
# ── COMANDO: /setalianza ───────────────────────────────────
@bot.command(name="setalianza")
@solo_owners()
async def cmd_setalianza(ctx,
                          server_id: int,
                          nombre: str,
                          *,
                          descripcion: str = "Sin descripción"):
    """
    Agrega una alianza.
    Uso: /setalianza <ID_servidor> <NombreServidor> [descripción]
    """
    guild_id = ctx.guild.id
    if guild_id not in alianzas_db:
        alianzas_db[guild_id] = []
 
    # Verificar duplicado
    for a in alianzas_db[guild_id]:
        if a["servidor_id"] == server_id:
            return await ctx.send(embed=embed_warn(
                "Ya existe",
                f"Ya hay una alianza con el servidor ID `{server_id}` (`{a['nombre']}`)."
            ))
 
    alianzas_db[guild_id].append({
        "nombre":       nombre,
        "servidor_id":  server_id,
        "descripcion":  descripcion,
        "fecha":        datetime.now(timezone.utc).strftime("%d/%m/%Y"),
        "agregado_por": ctx.author.id
    })
    guardar_alianzas()
 
    # Intentar notificar al servidor aliado (si el bot está en él)
    servidor_aliado = bot.get_guild(server_id)
    notificado      = False
    if servidor_aliado:
        try:
            canal_destino = (
                servidor_aliado.system_channel
                or next((c for c in servidor_aliado.text_channels
                         if c.permissions_for(servidor_aliado.me).send_messages), None)
            )
            if canal_destino:
                await canal_destino.send(embed=NexusEmbed(
                    title="🤝 Nueva alianza establecida",
                    description=(
                        f"¡El servidor **{ctx.guild.name}** ha establecido una alianza con **{servidor_aliado.name}**!\n\n"
                        f"📝 {descripcion}"
                    ),
                    color=0x2ecc71,
                    timestamp=datetime.now(timezone.utc)
                ).set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None))
                notificado = True
        except Exception:
            pass
 
    await ctx.send(embed=embed_ok(
        "🤝 Alianza establecida",
        f"Alianza con **{nombre}** (`{server_id}`) agregada.\n"
        f"📝 {descripcion}\n"
        f"{'✅ Servidor notificado.' if notificado else '⚠️ No se pudo notificar (bot no está en ese servidor).'}"
    ))
    await log_guild(bot, ctx.guild, "🤝 Nueva alianza",
                    f"**{ctx.author}** añadió alianza con **{nombre}** (`{server_id}`)",
                    color=0x2ecc71)
 
 
# ── COMANDO: /removealianza ────────────────────────────────
@bot.command(name="removealianza", aliases=["quitaralianza", "delalianza"])
@solo_owners()
async def cmd_removealianza(ctx, *, nombre_o_id: str):
    """
    Elimina una alianza por nombre o ID de servidor.
    Uso: /removealianza <nombre_o_id>
    """
    guild_id = ctx.guild.id
    lista    = alianzas_db.get(guild_id, [])
 
    objetivo = None
    for a in lista:
        if a["nombre"].lower() == nombre_o_id.lower() or str(a["servidor_id"]) == nombre_o_id:
            objetivo = a
            break
 
    if not objetivo:
        return await ctx.send(embed=embed_err(
            "No encontrada",
            f"No hay alianza con nombre o ID `{nombre_o_id}`."
        ))
 
    alianzas_db[guild_id].remove(objetivo)
    guardar_alianzas()
 
    # Notificar al servidor aliado si el bot está en él
    servidor_aliado = bot.get_guild(objetivo["servidor_id"])
    notificado      = False
    if servidor_aliado:
        try:
            canal_destino = (
                servidor_aliado.system_channel
                or next((c for c in servidor_aliado.text_channels
                         if c.permissions_for(servidor_aliado.me).send_messages), None)
            )
            if canal_destino:
                await canal_destino.send(embed=NexusEmbed(
                    title="💔 Alianza terminada",
                    description=(
                        f"El servidor **{ctx.guild.name}** ha removido su alianza con **{servidor_aliado.name}**."
                    ),
                    color=0xe74c3c,
                    timestamp=datetime.now(timezone.utc)
                ).set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None))
                notificado = True
        except Exception:
            pass
 
    # Intentar DM al owner del servidor aliado
    if servidor_aliado and servidor_aliado.owner:
        try:
            await servidor_aliado.owner.send(embed=NexusEmbed(
                title="⚠️ Alianza removida",
                description=(
                    f"El servidor **{ctx.guild.name}** ha eliminado la alianza con **{servidor_aliado.name}**.\n"
                    f"Si tienes dudas, contacta a los administradores de ese servidor."
                ),
                color=0xe74c3c
            ))
        except Exception:
            pass
 
    await ctx.send(embed=embed_ok(
        "💔 Alianza removida",
        f"Alianza con **{objetivo['nombre']}** eliminada.\n"
        f"{'✅ Servidor notificado.' if notificado else '⚠️ No se pudo notificar.'}"
    ))
    await log_guild(bot, ctx.guild, "💔 Alianza removida",
                    f"**{ctx.author}** eliminó alianza con **{objetivo['nombre']}** (`{objetivo['servidor_id']}`)",
                    color=0xe74c3c)
 
 
# ── COMANDO: /alianzas ─────────────────────────────────────
@bot.command(name="alianzas")
async def cmd_alianzas(ctx):
    """Muestra todas las alianzas activas del servidor."""
    guild_id = ctx.guild.id
    lista    = alianzas_db.get(guild_id, [])
 
    if not lista:
        return await ctx.send(embed=embed_info(
            "🤝 Sin alianzas",
            f"Este servidor no tiene alianzas activas.\n"
            f"Agrega una con `/setalianza <id_servidor> <nombre> [descripción]`"
        ))
 
    embed = NexusEmbed(
        title=f"🤝 Alianzas de {ctx.guild.name}",
        description=f"Total: **{len(lista)}** alianza(s) activa(s)",
        color=0x2ecc71,
        timestamp=datetime.now(timezone.utc)
    )
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
 
    for i, a in enumerate(lista, 1):
        servidor = bot.get_guild(a["servidor_id"])
        nombre_srv = servidor.name if servidor else f"ID: {a['servidor_id']}"
        estado_bot = "🟢 Bot presente" if servidor else "🔴 Bot no presente"
 
        embed.add_field(
            name=f"{i}. 🤝 {a['nombre']}",
            value=(
                f"🌐 **Servidor:** {nombre_srv}\n"
                f"🆔 **ID:** `{a['servidor_id']}`\n"
                f"📝 {a['descripcion']}\n"
                f"📅 Desde: {a['fecha']} | {estado_bot}"
            ),
            inline=False
        )
 
    embed.set_footer(text=f"Agrega con /setalianza | Quita con /removealianza")
    await ctx.send(embed=embed)
 
 
# ── SLASH COMMAND: /alianzas ───────────────────────────────
@bot.tree.command(name="alianzas", description="Muestra las alianzas activas del servidor")
async def slash_alianzas(interaction: discord.Interaction):
    guild_id = interaction.guild.id
    lista    = alianzas_db.get(guild_id, [])
 
    if not lista:
        return await themed_interaction_send(interaction, embed=embed_info(
            "🤝 Sin alianzas",
            "Este servidor no tiene alianzas activas."
        ), ephemeral=False)
 
    embed = NexusEmbed(
        title=f"🤝 Alianzas de {interaction.guild.name}",
        description=f"Total: **{len(lista)}** alianza(s)",
        color=0x2ecc71,
        timestamp=datetime.now(timezone.utc)
    )
    if interaction.guild.icon:
        embed.set_thumbnail(url=interaction.guild.icon.url)
 
    for i, a in enumerate(lista, 1):
        servidor    = bot.get_guild(a["servidor_id"])
        nombre_srv  = servidor.name if servidor else f"ID: {a['servidor_id']}"
        estado_bot  = "🟢" if servidor else "🔴"
        embed.add_field(
            name=f"{i}. {estado_bot} {a['nombre']}",
            value=(
                f"🌐 {nombre_srv} | 🆔 `{a['servidor_id']}`\n"
                f"📝 {a['descripcion']}\n"
                f"📅 {a['fecha']}"
            ),
            inline=False
        )
 
    await themed_interaction_send(interaction, embed=embed)
 
 
# ════════════════════════════════════════════════════════════
#  SECCIÓN 3 — SISTEMA DE PERFIL
#  Pega esto como nueva sección en main.py
# ════════════════════════════════════════════════════════════
 
# ── Persistencia de descripciones de perfil ───────────────
perfiles_db = {}  # { (guild_id, user_id): {"descripcion": str, "custom_title": str} }
PERFILES_FILE = "perfiles_data.json"
 
def cargar_perfiles():
    global perfiles_db
    if os.path.exists(PERFILES_FILE):
        try:
            with open(PERFILES_FILE, "r", encoding="utf-8") as f:
                perfiles_db = {int(k): v for k, v in json.load(f).items()}
                print(f"  ✅ Perfiles cargados: {len(perfiles_db)}")
        except Exception as e:
            print(f"  ⚠️ Error cargando perfiles: {e}")
 
def guardar_perfiles():
    try:
        with open(PERFILES_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in perfiles_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando perfiles: {e}")
 
# Llama cargar_perfiles() dentro de on_ready
 
 
# ── HELPER: construir embed de perfil ─────────────────────
async def _construir_perfil(miembro: discord.Member, guild: discord.Guild) -> discord.Embed:
    uid = miembro.id
 
    # XP / Nivel
    datos_xp  = xp_db.get(uid, {"xp": 0, "level": 0})
    xp_actual = datos_xp["xp"]
    nivel     = nivel_desde_xp(xp_actual)
 
    xp_nivel_actual  = xp_para_nivel(nivel)
    xp_nivel_sig     = xp_para_nivel(nivel + 1)
    from nexus_v14 import cfg as profile_cfg, xp_data, level_for
    if guild and "levels" in profile_cfg(bot,guild):
        xp_actual=max(0,int(xp_data(guild.id).get(str(uid),{}).get('xp',0)))
        nivel=level_for(xp_actual)
        xp_nivel_actual=nivel*nivel*100;xp_nivel_sig=(nivel+1)*(nivel+1)*100
    from nexus_rank_card import progress_values
    progress,span,porcentaje=progress_values(xp_actual,xp_nivel_actual,xp_nivel_sig)
    bloques=int(porcentaje*16)
    barra="█"*bloques+"░"*(16-bloques)
 
    # Economía
    eco    = economy_db.get(uid, {"coins": 0, "bank": 0})
    coins  = eco.get("coins", 0)
 
    # Reputación
    rep    = reputacion_db.get(uid, {"positivos": 0, "negativos": 0})
    rep_positivos = rep.get("positivos", 0)
    rep_negativos = rep.get("negativos", 0)
    rep_total = rep_positivos - rep_negativos
    rep_emoji = "⭐" if rep_total >= 0 else "💀"
 
 
 
    # Descripción personalizada
    perfil_data = perfiles_db.get(uid, {})
    descripcion = perfil_data.get("descripcion", "_Sin descripción. Usa `/setdesc <texto>` para agregar una._")
    titulo_custom = perfil_data.get("custom_title", "")
 
    # Rol más alto (sin @everyone)
    roles_validos = [r for r in miembro.roles if r.name != "@everyone"]
    rol_top       = roles_validos[-1].mention if roles_validos else "Sin roles"
 
    # Edad de cuenta
    edad_dias = edad_cuenta(miembro)
    edad_str  = f"{edad_dias} días"
 
 
    # ── Construir embed ────────────────────────────────────
    color = miembro.color if miembro.color.value != 0 else discord.Color(0xD4AF37)
 
    embed = NexusEmbed(
        title=f"✦ {titulo_custom or 'Perfil de comunidad'} — {miembro.display_name}"[:256],
        description=descripcion,
        color=color,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_thumbnail(url=miembro.display_avatar.url)
 
    embed.set_author(name="NEXUSGUARD / MEMBER IDENTITY")
    # Información básica
    embed.add_field(
        name="01 · Identidad",
        value=(
            f"**🆔 ID:** `{miembro.id}`\n"
            f"**👤 Usuario:** {miembro.name}\n"
            f"**🏷️ Nick:** {miembro.display_name}\n"
            f"**🤖 Bot:** {'Sí' if miembro.bot else 'No'}\n"
            f"**🎭 Rol top:** {rol_top}"
        ),
        inline=False
    )
 
    # Fechas
    embed.add_field(
        name="02 · Trayectoria",
        value=(
            f"**🗓️ Cuenta:** {miembro.created_at.strftime('%d/%m/%Y')}\n"
            f"**📅 Edad:** {edad_str}\n"
            f"**📥 Se unió:** {miembro.joined_at.strftime('%d/%m/%Y') if miembro.joined_at else '?'}"
        ),
        inline=False
    )
 
    # Niveles y economía
    embed.add_field(
        name="03 · Nivel y experiencia",
        value=(
            f"**✨ Nivel:** {nivel}\n"
            f"**📊 XP:** {xp_actual:,}\n"
            f"**Experiencia:** `{barra}` **{porcentaje:.1%}**\n"
            f"{progress:,} / {span:,} XP al siguiente nivel\n"
            f"**💰 Monedas:** {coins:,}"
        ),
        inline=False
    )
 
    # Reputación y warns
    from nexus_v14 import personal as personal_v14
    if not personal_v14(uid).get("hide_votes"):embed.add_field(
        name="04 · Reputación",
        value=(
            f"{rep_emoji} **Total:** {rep_total:+}\n"
            f"👍 Positivos: {rep_positivos}\n"
            f"👎 Negativos: {rep_negativos}"
        ),
        inline=False
    )
 
    embed.set_footer(
        text="Nexus Studios © · Perfil de comunidad · /setdesc",
        icon_url=miembro.display_avatar.url
    )
    return embed
 
 
# ── COMANDO: /profile ──────────────────────────────────────
@bot.command(name="profile", aliases=["perfil", "prof"])
async def cmd_profile(ctx, miembro: discord.Member = None):
    """Muestra el perfil completo de un usuario."""
    miembro = miembro or ctx.author
    embed   = await _construir_perfil(miembro, ctx.guild)
    await ctx.send(embed=embed)
 
 
# ── SLASH COMMAND: /profile ────────────────────────────────
@bot.tree.command(name="profile", description="Muestra el perfil completo de un usuario")
@app_commands.describe(miembro="Usuario a ver (opcional, por defecto tú)")
async def slash_profile(interaction: discord.Interaction, miembro: discord.Member = None):
    miembro = miembro or interaction.user
    await interaction.response.defer()
    embed = await _construir_perfil(miembro, interaction.guild)
    await themed_interaction_send(interaction, followup=True, embed=embed)
 
 
# ── COMANDO: /setdesc ──────────────────────────────────────
@bot.hybrid_command(name="setdesc", aliases=["setdescripcion"])
async def cmd_setdesc(ctx, *, descripcion: str):
    """
    Establece tu descripción de perfil.
    Uso: /setdesc Soy un moderador dedicado.
    """
    uid = ctx.author.id
    if len(descripcion) > 200:
        return await ctx.send(embed=embed_err("Muy larga", "La descripción no puede superar 200 caracteres."))
    if uid not in perfiles_db:
        perfiles_db[uid] = {}
    perfiles_db[uid]["descripcion"] = descripcion
    guardar_perfiles()
    await ctx.send(embed=embed_ok("✅ Descripción actualizada", f"Tu perfil mostrará:\n> {descripcion}"))
 
 
# ── COMANDO: /informacion settitle ─────────────────────────────────────
@bot.hybrid_command(name="settitle", aliases=["settitulo"])
@solo_owners()
async def cmd_settitle(ctx, miembro: discord.Member, *, titulo: str):
    """
    (Solo owners) Asigna un título personalizado a un usuario.
    Uso: /informacion settitle @usuario El Gran Moderador
    """
    uid = miembro.id
    if len(titulo) > 50:
        return await ctx.send(embed=embed_err("Muy largo", "El título no puede superar 50 caracteres."))
    if uid not in perfiles_db:
        perfiles_db[uid] = {}
    perfiles_db[uid]["custom_title"] = titulo
    guardar_perfiles()
    await ctx.send(embed=embed_ok("✅ Título asignado", f"**{miembro.display_name}** ahora tiene el título: `{titulo}`"))
 
 
# ── SLASH: /profile ────────────────────────────────────────
# Ya definido arriba como slash_profile
 
 
# ════════════════════════════════════════════════════════════
#  SECCIÓN 4 — CAMBIOS EN on_ready
#  Agrega estas 2 líneas dentro de on_ready, después de
#  cargar_bots_permitidos()
# ════════════════════════════════════════════════════════════
#
#   cargar_alianzas()
#   cargar_perfiles()
#
# ════════════════════════════════════════════════════════════
 
 
# ════════════════════════════════════════════════════════════
#  SECCIÓN 5 — SLASH COMMANDS QUE FALTABAN (sync)
#  Agrega al árbol: setalianza / removealianza para owners
# ════════════════════════════════════════════════════════════
 
@bot.tree.command(name="setalianza", description="Agrega una alianza con otro servidor")
@app_commands.describe(
    server_id="ID del servidor aliado",
    nombre="Nombre del servidor aliado",
    descripcion="Descripción de la alianza (opcional)"
)
async def slash_setalianza(interaction: discord.Interaction,
                            server_id: str,
                            nombre: str,
                            descripcion: str = "Sin descripción", invitacion: str = ""):
    from nexus_v12 import manage,send,premium_denied,rank
    if not staff_allowed(interaction.user,interaction.guild): return await send_access_denied(interaction)
    if rank(bot,interaction.guild)<3: return await premium_denied(interaction)
    await interaction.response.defer(ephemeral=True)
    try:
        result=await manage(bot,interaction.guild,interaction.user,{'action':'alliance_add','server_id':server_id,'name':nombre,'description':descripcion,'invite':invitacion})
        await send(interaction,'✦ Alianza registrada','Registro local de alianza guardado. '+result.get('warning',''),'alliance_v12')
    except (ValueError,PermissionError) as e: await interaction.followup.send(str(e),ephemeral=True)
 
 
@bot.tree.command(name="removealianza", description="Elimina una alianza")
@app_commands.describe(nombre_o_id="Nombre o ID del servidor aliado")
async def slash_removealianza(interaction: discord.Interaction, nombre_o_id: str):
    from nexus_v12 import manage,send,premium_denied,rank
    if not staff_allowed(interaction.user,interaction.guild): return await send_access_denied(interaction)
    if rank(bot,interaction.guild)<3: return await premium_denied(interaction)
    await interaction.response.defer(ephemeral=True)
    rows=alianzas_db.get(interaction.guild.id,[])
    row=next((r for r in rows if str(r['servidor_id'])==nombre_o_id or r['nombre'].casefold()==nombre_o_id.casefold()),None)
    if not row: return await interaction.followup.send('Alianza no encontrada.',ephemeral=True)
    try:
        await manage(bot,interaction.guild,interaction.user,{'action':'alliance_remove','server_id':str(row['servidor_id'])})
        await send(interaction,'✦ Alianza retirada','El registro se eliminó de este servidor.','alliance_v12')
    except (ValueError,PermissionError) as e: await interaction.followup.send(str(e),ephemeral=True)

# ============================================================
#   SISTEMA DE MÚSICA (CON LAVALINK O YT-DLP)
#   AGREGAR COMO NUEVO ARCHIVO: music_cog.py
# ============================================================

# IMPORTANTE: Necesitas instalar: pip install yt-dlp pynacl

# Ejecuta este comando en el servidor para verificar
@bot.hybrid_command(name="check_logs")
@solo_owners()
async def cmd_check_logs(ctx):
    import os
    guild_id = ctx.guild.id
    
    # Verificar en memoria
    from nexus_audit_logs import effective
    memoria = effective(get_guild_cfg(guild_id),"general",log_channel_by_guild.get(guild_id) or config.LOG_CHANNEL_ID)
    
    # Verificar en archivo
    archivo = None
    if os.path.exists(LOG_CHANNELS_FILE):
        with open(LOG_CHANNELS_FILE, "r") as f:
            data = json.load(f)
            archivo = data.get(str(guild_id))
    
    embed = NexusEmbed(title="📋 Diagnóstico Logs", color=0x3498db)
    embed.add_field(name="En memoria", value=f"`{memoria}`" if memoria else "❌ No", inline=True)
    embed.add_field(name="En archivo", value=f"`{archivo}`" if archivo else "❌ No", inline=True)
    embed.add_field(name="Archivo existe", value="✅ Sí" if os.path.exists(LOG_CHANNELS_FILE) else "❌ No", inline=True)
    
    await ctx.send(embed=embed)

# ============================================================
#  COMANDO AVATAR - Para usuarios
# ============================================================

@bot.command(name="avatar", aliases=["av", "foto"])
async def cmd_avatar(ctx, miembro: discord.Member = None):
    """Muestra el avatar de un usuario"""
    target = miembro or ctx.author
    
    # Obtener la mejor calidad de avatar disponible
    avatar_url = target.display_avatar.url
    
    embed = NexusEmbed(
        title=f"🖼️ Avatar de {target.display_name}",
        color=target.color if target.color.value != 0 else 0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_image(url=avatar_url)
    embed.set_footer(
        text=f"Solicitado por {ctx.author.display_name} | ID: {target.id}",
        icon_url=ctx.author.display_avatar.url
    )
    
    # Añadir botón para ver en diferentes tamaños
    view = AvatarView(avatar_url, target.id)
    await ctx.send(embed=embed, view=view)


class AvatarView(discord.ui.View):
    """Vista con opciones de tamaño de avatar"""
    def __init__(self, avatar_url: str, user_id: int):
        super().__init__(timeout=60)
        self.avatar_url = avatar_url
        self.user_id = user_id
    
    @discord.ui.button(label="🖼️ PNG", style=discord.ButtonStyle.secondary, emoji="🖼️")
    async def png_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("❌ Solo el usuario que pidió el avatar puede usar esto.", ephemeral=True)
        
        png_url = self.avatar_url.replace("?size=1024", "?size=1024&format=png")
        await interaction.response.send_message(f"🔗 **PNG:** {png_url}", ephemeral=True)
    
    @discord.ui.button(label="🎨 JPG", style=discord.ButtonStyle.secondary, emoji="🎨")
    async def jpg_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("❌ Solo el usuario que pidió el avatar puede usar esto.", ephemeral=True)
        
        jpg_url = self.avatar_url.replace("?size=1024", "?size=1024&format=jpg")
        await interaction.response.send_message(f"🔗 **JPG:** {jpg_url}", ephemeral=True)
    
    @discord.ui.button(label="💾 WebP", style=discord.ButtonStyle.secondary, emoji="💾")
    async def webp_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("❌ Solo el usuario que pidió el avatar puede usar esto.", ephemeral=True)
        
        webp_url = self.avatar_url.replace("?size=1024", "?size=1024&format=webp")
        await interaction.response.send_message(f"🔗 **WebP:** {webp_url}", ephemeral=True)


# ── SLASH COMMAND AVATAR ──────────────────────────────────
@bot.tree.command(name="avatar", description="Muestra el avatar de un usuario")
@app_commands.describe(miembro="Usuario del que quieres ver el avatar (opcional)")
async def slash_avatar(interaction: discord.Interaction, miembro: discord.Member = None):
    target = miembro or interaction.user
    avatar_url = target.display_avatar.url
    
    embed = NexusEmbed(
        title=f"🖼️ Avatar de {target.display_name}",
        color=target.color if target.color.value != 0 else 0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_image(url=avatar_url)
    embed.set_footer(
        text=f"Solicitado por {interaction.user.display_name}",
        icon_url=interaction.user.display_avatar.url
    )
    
    await themed_interaction_send(interaction, embed=embed)

# ============================================================
#  COMANDO /servericon - Icono del servidor
# ============================================================

@bot.command(name="servericon", aliases=["icon", "serveravatar"])
async def cmd_servericon(ctx):
    """Muestra el icono del servidor"""
    guild = ctx.guild
    
    if not guild.icon:
        return await ctx.send(embed=embed_err("Sin icono", "Este servidor no tiene un icono configurado."))
    
    embed = NexusEmbed(
        title=f"🖼️ Icono de {guild.name}",
        color=0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_image(url=guild.icon.url)
    embed.set_footer(text=f"Solicitado por {ctx.author.display_name}")
    
    await ctx.send(embed=embed)


# ============================================================
#  COMANDO /informacion banner - Banner de usuario (requiere intent)
# ============================================================

@bot.hybrid_command(name="banner", aliases=["banneruser"])
async def cmd_banner(ctx, miembro: discord.Member = None):
    """Muestra el banner de un usuario (si tiene)"""
    target = miembro or ctx.author
    
    # Necesitas user.banner que requiere el intent members
    user = await bot.fetch_user(target.id)
    
    if not user.banner:
        return await ctx.send(embed=embed_info("Sin banner", f"{target.mention} no tiene un banner personalizado."))
    
    embed = NexusEmbed(
        title=f"🎨 Banner de {target.display_name}",
        color=target.color if target.color.value != 0 else 0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_image(url=user.banner.url)
    embed.set_footer(text=f"Solicitado por {ctx.author.display_name}")
    
    await ctx.send(embed=embed)


# ============================================================
#  COMANDO /informacion rolinfo - Info de un rol (para usuarios)
# ============================================================

@bot.hybrid_command(name="rolinfo", aliases=["roleinfo", "rol"])
async def cmd_rolinfo(ctx, *, rol: discord.Role = None):
    """Muestra información de un rol"""
    if not rol:
        return await ctx.send(embed=embed_err("Error", "Menciona un rol o escribe su nombre."))
    
    embed = NexusEmbed(
        title=f"🎭 Información del rol: {rol.name}",
        color=rol.color,
        timestamp=datetime.now(timezone.utc)
    )
    embed.add_field(name="🆔 ID", value=f"`{rol.id}`", inline=True)
    embed.add_field(name="🎨 Color", value=str(rol.color), inline=True)
    embed.add_field(name="👥 Miembros", value=len(rol.members), inline=True)
    embed.add_field(name="📅 Creado", value=rol.created_at.strftime("%d/%m/%Y"), inline=True)
    embed.add_field(name="🔝 Posición", value=rol.position, inline=True)
    embed.add_field(name="🔒 Mencionable", value="✅ Sí" if rol.mentionable else "❌ No", inline=True)
    embed.add_field(name="📌 Mostrar separado", value="✅ Sí" if rol.hoist else "❌ No", inline=True)
    
    # Mostrar algunos miembros que tienen el rol (máximo 10)
    miembros_con_rol = [m.mention for m in rol.members[:10] if not m.bot]
    if miembros_con_rol:
        embed.add_field(name="👤 Miembros con este rol", value=", ".join(miembros_con_rol), inline=False)
        if len(rol.members) > 10:
            embed.set_footer(text=f"Y {len(rol.members) - 10} más...")
    
    await ctx.send(embed=embed)


# ============================================================
#  COMANDO /membercount - Conteo de miembros
# ============================================================

@bot.command(name="membercount", aliases=["miembros", "users"])
async def cmd_membercount(ctx):
    """Muestra el conteo de miembros del servidor"""
    guild = ctx.guild
    
    total = guild.member_count
    humanos = sum(1 for m in guild.members if not m.bot)
    bots = total - humanos
    
    embed = NexusEmbed(
        title=f"👥 Miembros de {guild.name}",
        color=0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.add_field(name="📊 Total", value=f"**{total}**", inline=True)
    embed.add_field(name="👤 Humanos", value=f"**{humanos}**", inline=True)
    embed.add_field(name="🤖 Bots", value=f"**{bots}**", inline=True)
    
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    
    await ctx.send(embed=embed)


# ============================================================
#  COMANDO /informacion serverbanner - Banner del servidor
# ============================================================

@bot.hybrid_command(name="serverbanner", aliases=["guildbanner"])
async def cmd_serverbanner(ctx):
    """Muestra el banner del servidor (si tiene)"""
    guild = ctx.guild
    
    if not guild.banner:
        return await ctx.send(embed=embed_info("Sin banner", "Este servidor no tiene un banner configurado."))
    
    embed = NexusEmbed(
        title=f"🎨 Banner de {guild.name}",
        color=0x5865F2,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_image(url=guild.banner.url)
    embed.set_footer(text=f"Solicitado por {ctx.author.display_name}")
    
    await ctx.send(embed=embed)


# ============================================================
#  COMANDO /informacion roles - Lista de roles del servidor
# ============================================================

@bot.hybrid_command(name="roles", aliases=["listaroles"])
async def cmd_roles(ctx):
    """Muestra todos los roles del servidor"""
    roles = [r.mention for r in ctx.guild.roles if r.name != "@everyone"]
    
    if not roles:
        return await ctx.send(embed=embed_info("Sin roles", "Este servidor no tiene roles personalizados."))
    
    # Paginar si hay muchos roles
    paginas = []
    chunk = []
    for i, rol in enumerate(roles, 1):
        chunk.append(f"`{i}.` {rol}")
        if len(chunk) == 20:
            paginas.append("\n".join(chunk))
            chunk = []
    if chunk:
        paginas.append("\n".join(chunk))
    
    for idx, pagina in enumerate(paginas[:5], 1):
        embed = NexusEmbed(
            title=f"🎭 Roles de {ctx.guild.name} ({len(roles)} total)",
            description=pagina,
            color=0x5865F2
        )
        embed.set_footer(text=f"Página {idx}/{min(len(paginas), 5)}")
        await ctx.send(embed=embed)
    
    if len(paginas) > 5:
        await ctx.send(embed=embed_info("Más roles", f"Hay {len(roles)} roles en total."))


# ============================================================
#  COMANDO /time - Hora actual
# ============================================================

@bot.command(name="time", aliases=["hora", "reloj"])
async def cmd_time(ctx, zona: str = "UTC"):
    """Muestra la hora actual en diferentes zonas horarias"""
    
    zonas = {
        "UTC": "Etc/UTC",
        "ES": "Europe/Madrid",
        "MX": "America/Mexico_City",
        "AR": "America/Argentina/Buenos_Aires",
        "CO": "America/Bogota",
        "CL": "America/Santiago",
        "PE": "America/Lima",
        "US": "America/New_York",
        "US_LA": "America/Los_Angeles",
        "UK": "Europe/London"
    }
    
    zona_key = zona.upper()
    if zona_key not in zonas:
        # Si no es una zona conocida, mostrar ayuda
        await ctx.send(embed=embed_info(
            "🌍 Zonas disponibles",
            f"`UTC`, `ES`, `MX`, `AR`, `CO`, `CL`, `PE`, `US`, `US_LA`, `UK`\n\nEjemplo: `/time ES`"
        ))
        return
    
    try:
        import pytz
        tz = pytz.timezone(zonas[zona_key])
        ahora = datetime.now(tz)
        
        embed = NexusEmbed(
            title=f"🕐 Hora en {zona_key}",
            description=f"```\n{ahora.strftime('%A, %d de %B de %Y')}\n{ahora.strftime('%H:%M:%S')}\n```",
            color=0x5865F2,
            timestamp=datetime.now(timezone.utc)
        )
        embed.set_footer(text=f"Solicitado por {ctx.author.display_name}")
        await ctx.send(embed=embed)
    except ImportError:
        # Fallback simple sin pytz
        ahora = datetime.now(timezone.utc)
        embed = NexusEmbed(
            title="🕐 Hora UTC",
            description=f"```\n{ahora.strftime('%A, %d de %B de %Y')}\n{ahora.strftime('%H:%M:%S')} UTC\n```",
            color=0x5865F2
        )
        await ctx.send(embed=embed)

# ============================================================
#  COMANDO /ping - Versión mejorada
# ============================================================

@bot.hybrid_command(name="ping", aliases=["latencia"])
async def cmd_ping_mejorado(ctx):
    """Muestra la latencia del bot"""
    
    # Latencia de websocket
    ws_latency = round(bot.latency * 1000)
    
    # Medir latencia de mensaje
    start = datetime.now(timezone.utc)
    msg = await ctx.send("🏓 Calculando...")
    end = datetime.now(timezone.utc)
    msg_latency = round((end - start).total_seconds() * 1000)
    
    embed = NexusEmbed(
        title="🏓 Pong!",
        color=0x2ecc71 if ws_latency < 100 else 0xf39c12 if ws_latency < 200 else 0xe74c3c,
        timestamp=datetime.now(timezone.utc)
    )
    embed.add_field(name="📡 WebSocket", value=f"`{ws_latency}ms`", inline=True)
    embed.add_field(name="📨 Mensaje", value=f"`{msg_latency}ms`", inline=True)
    embed.set_footer(text=f"Solicitado por {ctx.author.display_name}")
    
    await msg.edit(content=None, embed=embed)


# ============================================================
#  COMANDO /top - Ranking de niveles (para usuarios)
# ============================================================

@bot.hybrid_command(name="top", aliases=["ranking", "leaderboard"])
async def cmd_top(ctx, pagina: int = 1):
    """Muestra el ranking de niveles del servidor"""
    
    from nexus_v14 import cfg as v14_cfg, xp_data, level_for
    if ctx.guild and "levels" in v14_cfg(bot,ctx.guild):
        if not v14_cfg(bot,ctx.guild)["levels"].get("enabled"):return await ctx.send(embed=embed_info("Niveles desactivados","Configura niveles desde el dashboard."))
        data=sorted(xp_data(ctx.guild.id).items(),key=lambda pair:pair[1]["xp"],reverse=True)
        data=[(uid,x) for uid,x in data if ctx.guild.get_member(int(uid))]
        pagina=max(1,min(pagina,max(1,(len(data)+9)//10)))
        return await ctx.send(embed=NexusEmbed(title="✦ Ranking del servidor",description="\n".join(f"#{i} · <@{uid}> · Nivel {level_for(x['xp'])} · {x['xp']} XP" for i,(uid,x) in enumerate(data[(pagina-1)*10:pagina*10],(pagina-1)*10+1)) or "Sin datos",color=0xD4AF37),allowed_mentions=discord.AllowedMentions.none())
    # Filtrar usuarios (excluir bots)
    usuarios_con_xp = [(uid, data) for uid, data in xp_db.items() 
                       if ctx.guild.get_member(uid) and not ctx.guild.get_member(uid).bot]
    
    if not usuarios_con_xp:
        return await ctx.send(embed=embed_info("Sin datos", "Todavía no hay suficientes datos de XP."))
    
    # Ordenar por XP descendente
    usuarios_con_xp.sort(key=lambda x: x[1].get("xp", 0), reverse=True)
    
    # Paginación
    items_por_pagina = 10
    total_paginas = (len(usuarios_con_xp) + items_por_pagina - 1) // items_por_pagina
    
    if pagina < 1 or pagina > total_paginas:
        pagina = 1
    
    inicio = (pagina - 1) * items_por_pagina
    fin = inicio + items_por_pagina
    top_usuarios = usuarios_con_xp[inicio:fin]
    
    # Construir ranking
    ranking_texto = ""
    for idx, (uid, data) in enumerate(top_usuarios, inicio + 1):
        member = ctx.guild.get_member(uid)
        if member:
            nivel = nivel_desde_xp(data.get("xp", 0))
            ranking_texto += f"**#{idx}** {member.mention} → Nivel **{nivel}** | XP: `{data.get('xp', 0):,}`\n"
    
    embed = NexusEmbed(
        title=f"🏆 Ranking de {ctx.guild.name}",
        description=ranking_texto,
        color=0xf1c40f,
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_footer(text=f"Página {pagina}/{total_paginas} | Usa /top <página>")
    await ctx.send(embed=embed)
    
# ============================================================
#  SLASH COMMAND: /servericon
# ============================================================

@bot.tree.command(name="servericon", description="Muestra el icono del servidor")
async def slash_servericon(interaction: discord.Interaction):
    if not interaction.guild.icon:
        return await themed_interaction_send(interaction, embed=embed_err("Sin icono", "Este servidor no tiene icono."))
    
    embed = NexusEmbed(
        title=f"🖼️ Icono de {interaction.guild.name}",
        color=0x5865F2
    )
    embed.set_image(url=interaction.guild.icon.url)
    await themed_interaction_send(interaction, embed=embed)


# ============================================================
#  SLASH COMMAND: /membercount
# ============================================================

@bot.tree.command(name="membercount", description="Muestra el conteo de miembros")
async def slash_membercount(interaction: discord.Interaction):
    guild = interaction.guild
    total = guild.member_count
    humanos = sum(1 for m in guild.members if not m.bot)
    bots = total - humanos
    
    embed = NexusEmbed(
        title=f"👥 Miembros de {guild.name}",
        color=0x5865F2
    )
    embed.add_field(name="📊 Total", value=f"**{total}**", inline=True)
    embed.add_field(name="👤 Humanos", value=f"**{humanos}**", inline=True)
    embed.add_field(name="🤖 Bots", value=f"**{bots}**", inline=True)
    
    await themed_interaction_send(interaction, embed=embed)


# ============================================================
#  SLASH COMMAND: /time
# ============================================================

@bot.tree.command(name="time", description="Muestra la hora actual en UTC")
async def slash_time(interaction: discord.Interaction):
    ahora = datetime.now(timezone.utc)
    embed = NexusEmbed(
        title="🕐 Hora UTC",
        description=f"```\n{ahora.strftime('%A, %d de %B de %Y')}\n{ahora.strftime('%H:%M:%S')} UTC\n```",
        color=0x5865F2
    )
    await themed_interaction_send(interaction, embed=embed)

# ============================================================
#   FUNCIONES COMPLETAS PARA SUPABASE (AGREGAR AL CÓDIGO)
# ============================================================

async def guardar_todo_supabase():
    """Guarda TODOS los datos en Supabase"""
    if not use_supabase:
        return
    
    supabase = get_supabase()
    if not supabase:
        return
    
    # XP Data - CORREGIDO
    for uid, data in xp_db.items():
        last_msg = data.get('last_message')
        # Verificar si es datetime antes de llamar isoformat()
        if isinstance(last_msg, datetime):
            last_msg_str = last_msg.isoformat()
        else:
            last_msg_str = last_msg  # ya es string o None
        
        supabase.table('xp_data').upsert({
            'user_id': uid,
            'guild_id': 0,
            'xp': data.get('xp', 0),
            'level': data.get('level', 0),
            'last_message': last_msg_str
        }).execute()
    
    # Economy Data
    for uid, data in economy_db.items():
        supabase.table('economy_data').upsert({
            'user_id': uid,
            'coins': data.get('coins', 500),
            'bank': data.get('bank', 0),
            'last_daily': data.get('last_daily'),
            'last_rob': data.get('last_rob')
        }).execute()
    
    # Warns
    for uid, warns in warn_db.items():
        for warn in warns:
            supabase.table('warn_db').insert({
                'user_id': uid,
                'guild_id': 0,
                'reason': warn.get('razon'),
                'warned_at': warn.get('fecha')
            }).execute()
    
    # Reputación - CORREGIDO
    for uid, data in reputacion_db.items():
        supabase.table('reputacion_db').upsert({
            'user_id': uid,
            'positivos': data.get('positivos', 0),
            'negativos': data.get('negativos', 0)
        }).execute()
        
        for votante_id, voto in data.get('votos_recibidos', {}).items():
            voto_ts = voto.get('timestamp')
            if isinstance(voto_ts, datetime):
                voto_ts_str = voto_ts.isoformat()
            else:
                voto_ts_str = voto_ts
            
            supabase.table('reputacion_votos').upsert({
                'user_id': uid,
                'votante_id': int(votante_id),
                'valor': voto.get('valor', 0),
                'votado_at': voto_ts_str
            }).execute()
    
    # Alianzas - VERSIÓN CORREGIDA (con manejo de duplicados)
    for guild_id, alianzas in alianzas_db.items():
        for alianza in alianzas:
            try:
                # Usar upsert con on_conflict para evitar duplicados
                supabase.table('alianzas_db').upsert({
                    'guild_id': guild_id,
                    'alias_id': alianza.get('servidor_id'),
                    'alias_nombre': alianza.get('nombre'),
                    'descripcion': alianza.get('descripcion'),
                    'fecha': alianza.get('fecha'),
                    'added_by': alianza.get('agregado_por')
                }, on_conflict='guild_id,alias_id').execute()
            except Exception as e:
                print(f"Error Alianza {guild_id}: {e}")
    
    # Perfiles
    for uid, data in perfiles_db.items():
        supabase.table('perfiles_db').upsert({
            'user_id': uid,
            'descripcion': data.get('descripcion'),
            'custom_title': data.get('custom_title')
        }).execute()
    
    # Trust
    for uid, data in trust_db.items():
        supabase.table('trust_db').upsert({
            'user_id': uid,
            'level': data.get('level', 0),
            'points': data.get('points', 0)
        }).execute()
    
    # FAQs
    for faq in faq_entries:
        supabase.table('faq_entries').upsert({
            'tag': faq.get('tag'),
            'title': faq.get('title'),
            'description': faq.get('description'),
            'guild_id': 0,
            'author_id': faq.get('author_id')
        }).execute()
    
    # Sugerencias
    for sug in sugerencias_db:
        supabase.table('sugerencias').upsert({
            'id': sug.get('id'),
            'author_id': sug.get('author_id'),
            'author_name': sug.get('author_name'),
            'guild_id': 0,
            'texto': sug.get('texto'),
            'upvotes': sug.get('upvotes', 0),
            'downvotes': sug.get('downvotes', 0),
            'status': sug.get('status', 'pending'),
            'message_id': sug.get('message_id'),
            'created_at': sug.get('timestamp')
        }).execute()
    
    # Apelaciones
    for appeal in appeals_db:
        supabase.table('appeals').upsert({
            'id': appeal.get('id'),
            'user_id': appeal.get('user_id'),
            'user_name': appeal.get('user_name'),
            'guild_id': appeal.get('guild_id'),
            'appeal_text': appeal.get('appeal_text'),
            'commitment': appeal.get('commitment'),
            'status': appeal.get('status', 'pending'),
            'created_at': appeal.get('timestamp')
        }).execute()
    
    # Reportes
    for report in reports_db:
        supabase.table('reports').upsert({
            'id': report.get('id'),
            'reporter_id': report.get('user_id'),
            'target_id': report.get('target_id'),
            'guild_id': 0,
            'reason': report.get('reason'),
            'evidence': report.get('evidence'),
            'status': report.get('status', 'pending'),
            'created_at': report.get('timestamp')
        }).execute()
    
    # Auto-mensajes
    for channel_id, data in auto_messages.items():
        supabase.table('auto_messages').upsert({
            'channel_id': channel_id,
            'message': data.get('message'),
            'interval_seconds': data.get('interval'),
            'next_post': data.get('next_post').isoformat() if data.get('next_post') else None,
            'last_message_id': data.get('last_message_id')
        }).execute()
    
    # Blacklist Global
    for uid in global_blacklist:
        supabase.table('global_blacklist').upsert({
            'user_id': uid
        }).execute()
    
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 🆕 AQUÍ VA EL CÓDIGO NUEVO (BOTS PERMITIDOS POR SERVIDOR)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    
    # Bots Permitidos por servidor (NUEVA ESTRUCTURA)
    for guild_id, bots_set in bots_permitidos.items():
        supabase.table('bots_permitidos_por_servidor').upsert({
            'guild_id': guild_id,
            'bots_ids': list(bots_set),
            'updated_at': datetime.now(timezone.utc).isoformat()
        }).execute()
    
    print("✅ Todos los datos guardados en Supabase")

async def cargar_todo_supabase():
    """Carga TODOS los datos desde Supabase"""
    global xp_db, economy_db, warn_db, reputacion_db, alianzas_db, perfiles_db
    global trust_db, faq_entries, sugerencias_db, appeals_db, reports_db, auto_messages
    global global_blacklist, bots_permitidos
    
    if not use_supabase:
        return
    
    supabase = get_supabase()
    if not supabase:
        return
    
    # Cargar XP Data
    response = supabase.table('xp_data').select('*').execute()
    for row in response.data:
        xp_db[row['user_id']] = {
            'xp': row.get('xp', 0),
            'level': row.get('level', 0),
            'last_message': row.get('last_message')
        }
    
    # Cargar Economy
    response = supabase.table('economy_data').select('*').execute()
    for row in response.data:
        economy_db[row['user_id']] = {
            'coins': row.get('coins', 500),
            'bank': row.get('bank', 0),
            'last_daily': row.get('last_daily'),
            'last_rob': row.get('last_rob')
        }
    
    # Cargar Warns
    response = supabase.table('warn_db').select('*').execute()
    for row in response.data:
        if row['user_id'] not in warn_db:
            warn_db[row['user_id']] = []
        warn_db[row['user_id']].append({
            'razon': row.get('reason'),
            'fecha': row.get('warned_at')
        })
    
    # Cargar Reputación
    response = supabase.table('reputacion_db').select('*').execute()
    for row in response.data:
        reputacion_db[row['user_id']] = {
            'positivos': row.get('positivos', 0),
            'negativos': row.get('negativos', 0),
            'votos_recibidos': {}
        }
    
    response = supabase.table('reputacion_votos').select('*').execute()
    for row in response.data:
        if row['user_id'] in reputacion_db:
            reputacion_db[row['user_id']]['votos_recibidos'][row['votante_id']] = {
                'valor': row.get('valor'),
                'timestamp': row.get('votado_at')
            }
    
    # Cargar Alianzas
    response = supabase.table('alianzas_db').select('*').execute()
    for row in response.data:
        guild_id = row['guild_id']
        if guild_id not in alianzas_db:
            alianzas_db[guild_id] = []
        alianzas_db[guild_id].append({
            'nombre': row.get('alias_nombre'),
            'servidor_id': row.get('alias_id'),
            'descripcion': row.get('descripcion'),
            'fecha': row.get('fecha'),
            'agregado_por': row.get('added_by')
        })
    
    # Cargar Perfiles
    response = supabase.table('perfiles_db').select('*').execute()
    for row in response.data:
        perfiles_db[row['user_id']] = {
            'descripcion': row.get('descripcion'),
            'custom_title': row.get('custom_title')
        }
    
    # Cargar Trust
    response = supabase.table('trust_db').select('*').execute()
    for row in response.data:
        trust_db[row['user_id']] = {
            'level': row.get('level', 0),
            'points': row.get('points', 0)
        }
    
    # Cargar FAQs
    response = supabase.table('faq_entries').select('*').execute()
    for row in response.data:
        faq_entries.append({
            'tag': row.get('tag'),
            'title': row.get('title'),
            'description': row.get('description'),
            'author_id': row.get('author_id')
        })
    
    # Cargar Sugerencias
    response = supabase.table('sugerencias').select('*').execute()
    for row in response.data:
        sugerencias_db.append({
            'id': row.get('id'),
            'author_id': row.get('author_id'),
            'author_name': row.get('author_name'),
            'texto': row.get('texto'),
            'upvotes': row.get('upvotes', 0),
            'downvotes': row.get('downvotes', 0),
            'votantes': {},
            'status': row.get('status', 'pending'),
            'message_id': row.get('message_id'),
            'timestamp': row.get('created_at')
        })
    
    # Cargar Apelaciones
    response = supabase.table('appeals').select('*').execute()
    for row in response.data:
        appeals_db.append({
            'id': row.get('id'),
            'user_id': row.get('user_id'),
            'user_name': row.get('user_name'),
            'guild_id': row.get('guild_id'),
            'appeal_text': row.get('appeal_text'),
            'commitment': row.get('commitment'),
            'status': row.get('status', 'pending'),
            'timestamp': row.get('created_at')
        })
    
    # Cargar Reportes
    response = supabase.table('reports').select('*').execute()
    for row in response.data:
        reports_db.append({
            'id': row.get('id'),
            'user_id': row.get('reporter_id'),
            'target_id': row.get('target_id'),
            'reason': row.get('reason'),
            'evidence': row.get('evidence'),
            'status': row.get('status', 'pending'),
            'timestamp': row.get('created_at')
        })
    
    # Cargar Auto-mensajes
    response = supabase.table('auto_messages').select('*').execute()
    for row in response.data:
        auto_messages[row['channel_id']] = {
            'message': row.get('message'),
            'interval': row.get('interval_seconds'),
            'next_post': row.get('next_post'),
            'last_message_id': row.get('last_message_id')
        }
    
    # Cargar Blacklist
    response = supabase.table('global_blacklist').select('*').execute()
    for row in response.data:
        global_blacklist.add(row['user_id'])
    
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 🆕 AQUÍ VA EL CÓDIGO NUEVO (BOTS PERMITIDOS POR SERVIDOR)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    
    # Bots Permitidos por servidor (NUEVA ESTRUCTURA)
    response = supabase.table('bots_permitidos_por_servidor').select('*').execute()
    for row in response.data:
        bots_permitidos[row['guild_id']] = set(row.get('bots_ids', []))
    
    print("✅ Todos los datos cargados desde Supabase")

# Agrega esto al final de tu archivo, antes de bot.run()

@tasks.loop(seconds=15)
async def auto_save_loop():
    if getattr(bot,"storage",None) and bot.storage.ready:
        await persist_nexus()

@bot.hybrid_command(name="fix_captcha_role")
@solo_owners()
async def cmd_fix_captcha_role(ctx):
    """Intenta arreglar el orden del rol de captcha"""
    cfg = get_guild_cfg(ctx.guild.id)
    nombre_rol = cfg.get("rol_verificacion", CAPTCHA_ROL_NOMBRE)
    rol = discord.utils.get(ctx.guild.roles, name=nombre_rol)
    
    if not rol:
        return await ctx.send(embed=embed_err("Error", f"El rol '{nombre_rol}' no existe."))
    
    bot_role = ctx.guild.me.top_role
    
    if bot_role.position <= rol.position:
        await ctx.send(embed=embed_warn(
            "⚠️ Orden incorrecto",
            f"Mi rol `{bot_role.name}` (posición {bot_role.position}) está por DEBAJO de `{rol.name}` (posición {rol.position}).\n\n"
            f"**Solución:** Ve a Configuración del Servidor > Roles y arrastra el rol del bot por ENCIMA del rol `{nombre_rol}`."
        ))
    else:
        await ctx.send(embed=embed_ok(
            "✅ Orden correcto",
            f"Mi rol `{bot_role.name}` está por encima de `{rol.name}`. El captcha debería funcionar."
        ))

@bot.hybrid_command(name="test_captcha")
@solo_owners()
async def cmd_test_captcha(ctx, miembro: discord.Member = None):
    """Diagnostica el sistema de captcha"""
    miembro = miembro or ctx.author
    cfg = get_guild_cfg(ctx.guild.id)
    nombre_rol = cfg.get("rol_verificacion", CAPTCHA_ROL_NOMBRE)
    rol = discord.utils.get(ctx.guild.roles, name=nombre_rol)
    bot_role = ctx.guild.me.top_role
    
    embed = NexusEmbed(title="🔐 Diagnóstico Captcha", color=0x3498db, timestamp=datetime.now(timezone.utc))
    embed.add_field(name="📌 Rol configurado", value=f"`{nombre_rol}`", inline=True)
    embed.add_field(name="🔧 Rol existe", value="✅ Sí" if rol else "❌ No", inline=True)
    embed.add_field(name="🤖 Captcha activo", value="✅ Sí" if cfg["captcha"] else "❌ No", inline=True)
    embed.add_field(name="⏳ Usuario pendiente", value="✅ Sí" if (ctx.guild.id,miembro.id) in captcha_pendiente else "❌ No", inline=True)
    
    if rol:
        puede_asignar = bot_role.position > rol.position
        embed.add_field(name="📊 Posición bot", value=f"`{bot_role.name}` (pos {bot_role.position})", inline=True)
        embed.add_field(name="📊 Posición rol", value=f"`{rol.name}` (pos {rol.position})", inline=True)
        embed.add_field(name="✅ Bot puede asignar", value="✅ Sí" if puede_asignar else "❌ NO (mueve el rol del bot ARRIBA)", inline=True)
    else:
        perms = ctx.guild.me.guild_permissions.manage_roles
        embed.add_field(name="🔐 Permiso manage_roles", value="✅ Sí" if perms else "❌ No", inline=False)
    
    await ctx.send(embed=embed)


@bot.hybrid_command(name="fix_captcha")
@solo_owners()
async def cmd_fix_captcha(ctx):
    """Intenta arreglar problemas comunes del captcha"""
    cfg = get_guild_cfg(ctx.guild.id)
    nombre_rol = cfg.get("rol_verificacion", CAPTCHA_ROL_NOMBRE)
    rol = discord.utils.get(ctx.guild.roles, name=nombre_rol)
    
    # Verificar permisos
    if not ctx.guild.me.guild_permissions.manage_roles:
        return await ctx.send(embed=embed_err(
            "❌ Permisos insuficientes",
            "Necesito el permiso **Gestionar Roles**.\n"
            "Ve a Configuración del Servidor > Roles y dame ese permiso."
        ))
    
    # Crear rol si no existe
    if not rol:
        try:
            rol = await ctx.guild.create_role(name=nombre_rol, reason="Fix captcha")
            await ctx.send(embed=embed_ok("✅ Rol creado", f"Se creó el rol `{nombre_rol}`"))
        except Exception as e:
            return await ctx.send(embed=embed_err("Error", f"No pude crear el rol: {e}"))
    
    # Verificar orden de roles
    bot_role = ctx.guild.me.top_role
    if bot_role.position <= rol.position:
        await ctx.send(embed=embed_warn(
            "⚠️ Orden de roles incorrecto",
            f"Mi rol `{bot_role.name}` está **por DEBAJO** de `{rol.name}`.\n\n"
            f"**Solución:** Ve a **Configuración del Servidor > Roles** y ARRASTRA\n"
            f"el rol `{bot_role.name}` por ENCIMA de `{rol.name}`.\n\n"
            f"📌 Posición actual:\n"
            f"├ `{bot_role.name}` → posición {bot_role.position}\n"
            f"└ `{rol.name}` → posición {rol.position}"
        ))
    else:
        # Activar captcha si está desactivado
        if not cfg["captcha"]:
            cfg["captcha"] = True
            guardar_guild_configs()
        
        await ctx.send(embed=embed_ok(
            "✅ Todo correcto",
            f"• Rol `{rol.name}` existe\n"
            f"• Mi rol `{bot_role.name}` está por encima\n"
            f"• Captcha ✅ activado\n\n"
            f"El captcha debería funcionar correctamente."
        ))

# ============================================================
# ══════ COMANDOS PARA PERMITIR/BLOQUEAR BOTS (POR SERVIDOR) ══════
# ============================================================

@bot.hybrid_command(name="allowbot", aliases=["permitirbot"])
@solo_owners()
async def cmd_allowbot(ctx, bot_id: SnowflakeID):
    e,v=dashboard_card(ctx.guild,restricted=True)
    await ctx.send(embed=e,view=v,ephemeral=True)


@bot.hybrid_command(name="denybot", aliases=["bloquearbot"])
@solo_owners()
async def cmd_denybot(ctx, bot_id: SnowflakeID):
    e,v=dashboard_card(ctx.guild,restricted=True)
    await ctx.send(embed=e,view=v,ephemeral=True)


@bot.hybrid_command(name="listbots")
@solo_owners()
async def cmd_listbots(ctx):
    cfg=get_guild_cfg(ctx.guild.id)
    ids=cfg.get('anti_bots_allowlist')
    if ids is None: ids=sorted(str(x) for x in bots_permitidos.get(ctx.guild.id,set()))
    e,v=dashboard_card(ctx.guild,restricted=True)
    e.add_field(name='Bots autorizados',value='\n'.join(f'`{x}`' for x in ids[:40]) or 'Ninguno',inline=False)
    await ctx.send(embed=e,view=v,ephemeral=True)

# ──────────────────────────────────────────────────────────
# 1. BASE DE DATOS PARA EMBEDS CUSTOMIZADOS (SUPABASE + LOCAL)
# ──────────────────────────────────────────────────────────

custom_embeds_db = {}  # {guild_id: {"channel_id": int, "title": str, "description": str, "color": int, "image_url": str, "thumbnail_url": str, "footer_text": str, "timestamp": bool, "author_name": str, "author_icon_url": str}}
custom_embeds_file = "custom_embeds.json"

def cargar_custom_embeds():
    """Carga los embeds customizados desde archivo local"""
    global custom_embeds_db
    if os.path.exists(custom_embeds_file):
        try:
            with open(custom_embeds_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                custom_embeds_db = {int(k): v for k, v in data.items()}
                print(f"  ✅ Embeds customizados cargados: {len(custom_embeds_db)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando custom_embeds: {e}")
    else:
        print("  📝 Sin custom_embeds.json")

def guardar_custom_embeds():
    """Guarda los embeds customizados en archivo local"""
    try:
        with open(custom_embeds_file, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in custom_embeds_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando custom_embeds: {e}")

async def cargar_custom_embeds_supabase():
    """Carga embeds customizados desde Supabase"""
    global custom_embeds_db
    if not use_supabase:
        return cargar_custom_embeds()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        response = supabase.table('custom_embeds').select('*').execute()
        custom_embeds_db = {}
        for row in response.data:
            custom_embeds_db[row['guild_id']] = {
                "channel_id": row.get('channel_id'),
                "title": row.get('title'),
                "description": row.get('description'),
                "color": row.get('color'),
                "image_url": row.get('image_url'),
                "thumbnail_url": row.get('thumbnail_url'),
                "footer_text": row.get('footer_text'),
                "timestamp": row.get('timestamp', False),
                "author_name": row.get('author_name'),
                "author_icon_url": row.get('author_icon_url')
            }
        print(f"  ✅ Embeds customizados cargados desde Supabase: {len(custom_embeds_db)} servidor(es)")
    except Exception as e:
        print(f"  ⚠️ Error cargando custom_embeds desde Supabase: {e}")
        cargar_custom_embeds()

async def guardar_custom_embeds_supabase(guild_id: int):
    """Guarda un embed customizado en Supabase"""
    if not use_supabase:
        return guardar_custom_embeds()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        data = custom_embeds_db.get(guild_id, {})
        supabase.table('custom_embeds').upsert({
            'guild_id': guild_id,
            'channel_id': data.get('channel_id'),
            'title': data.get('title'),
            'description': data.get('description'),
            'color': data.get('color'),
            'image_url': data.get('image_url'),
            'thumbnail_url': data.get('thumbnail_url'),
            'footer_text': data.get('footer_text'),
            'timestamp': data.get('timestamp', False),
            'author_name': data.get('author_name'),
            'author_icon_url': data.get('author_icon_url'),
            'updated_at': datetime.now(timezone.utc).isoformat()
        }).execute()
        print(f"  ✅ Embed customizado guardado para servidor {guild_id}")
    except Exception as e:
        print(f"  ⚠️ Error guardando custom_embed: {e}")
        guardar_custom_embeds()

# ──────────────────────────────────────────────────────────
# 2. SISTEMA VIP/PRO (SUSCRIPCIÓN)
# ──────────────────────────────────────────────────────────

vip_servers_db = {}  # {guild_id: {"expires_at": timestamp, "features": ["custom_embeds"]}}
VIP_FILE = "vip_servers.json"
VIP_PRICE_MESSAGE = "⚡ Para acceder a la función PRO, contacta a un owner global del bot.\n💰 Precio: Consultar con el staff."

def cargar_vip_servers():
    """Carga servidores VIP desde archivo local"""
    global vip_servers_db
    if os.path.exists(VIP_FILE):
        try:
            with open(VIP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                vip_servers_db = {int(k): v for k, v in data.items()}
                print(f"  ✅ Servidores VIP cargados: {len(vip_servers_db)}")
        except Exception as e:
            print(f"  ⚠️ Error cargando VIP: {e}")
    else:
        print("  📝 Sin vip_servers.json")

def guardar_vip_servers():
    """Guarda servidores VIP en archivo local"""
    try:
        with open(VIP_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in vip_servers_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando VIP: {e}")

async def cargar_vip_servers_supabase():
    """Carga servidores VIP desde Supabase"""
    global vip_servers_db
    if not use_supabase:
        return cargar_vip_servers()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        response = supabase.table('vip_servers').select('*').execute()
        vip_servers_db = {}
        for row in response.data:
            vip_servers_db[row['guild_id']] = {
                "expires_at": row.get('expires_at'),
                "features": row.get('features', [])
            }
        print(f"  ✅ Servidores VIP cargados desde Supabase: {len(vip_servers_db)}")
    except Exception as e:
        print(f"  ⚠️ Error cargando VIP desde Supabase: {e}")
        cargar_vip_servers()

async def guardar_vip_servers_supabase(guild_id: int):
    """Guarda un servidor VIP en Supabase"""
    if not use_supabase:
        return guardar_vip_servers()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        data = vip_servers_db.get(guild_id, {})
        supabase.table('vip_servers').upsert({
            'guild_id': guild_id,
            'expires_at': data.get('expires_at'),
            'features': data.get('features', [])
        }).execute()
        print(f"  ✅ Servidor VIP guardado: {guild_id}")
    except Exception as e:
        print(f"  ⚠️ Error guardando VIP: {e}")

def es_servidor_vip(guild_id: int) -> bool:
    """Verifica si un servidor tiene VIP activo"""
    if guild_id not in vip_servers_db:
        return False
    
    vip_data = vip_servers_db[guild_id]
    expires_at = vip_data.get("expires_at")
    
    if expires_at is None:
        return True  # VIP eterno
    
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    
    return datetime.now(timezone.utc) < expires_at

def tiene_feature_vip(guild_id: int, feature: str) -> bool:
    """Verifica si un servidor VIP tiene una característica específica"""
    if not es_servidor_vip(guild_id):
        return False
    return feature in vip_servers_db.get(guild_id, {}).get("features", [])

# ──────────────────────────────────────────────────────────
# 3. COMANDOS DE OWNER PARA GESTIONAR VIP (HÍBRIDOS)
# ──────────────────────────────────────────────────────────

@bot.hybrid_command(name="addvip")
@solo_owners()
async def cmd_addvip(ctx, guild_id: SnowflakeID, dias: int = 0, *, features: str = "custom_embeds"):
    """Agrega un servidor a VIP (solo owners globales)
    Uso: /addvip <guild_id> [días] [features]
    Ejemplo: /addvip 123456789 30 custom_embeds
    """
    if dias > 0:
        expires_at = datetime.now(timezone.utc) + timedelta(days=dias)
        expires_at_str = expires_at.isoformat()
    else:
        expires_at_str = None  # VIP eterno
    
    feature_list = [f.strip() for f in features.split(",")]
    
    vip_servers_db[guild_id] = {
        "expires_at": expires_at_str,
        "features": feature_list
    }
    
    if use_supabase:
        await guardar_vip_servers_supabase(guild_id)
    else:
        guardar_vip_servers()
    
    guild = bot.get_guild(guild_id)
    nombre_servidor = guild.name if guild else f"ID: {guild_id}"
    
    await ctx.send(embed=embed_ok(
        "👑 Servidor VIP agregado",
        f"**{nombre_servidor}** ahora es VIP.\n"
        f"**Características:** {', '.join(feature_list)}\n"
        f"**Expira:** {'Nunca' if dias == 0 else f'en {dias} días'}"
    ))

@bot.hybrid_command(name="removevip")
@solo_owners()
async def cmd_removevip(ctx, guild_id: SnowflakeID):
    """Remueve un servidor de VIP (solo owners globales)"""
    if guild_id not in vip_servers_db:
        return await ctx.send(embed=embed_err("No encontrado", f"El servidor `{guild_id}` no es VIP."))
    
    del vip_servers_db[guild_id]
    
    if use_supabase:
        supabase = get_supabase()
        if supabase:
            supabase.table('vip_servers').delete().eq('guild_id', guild_id).execute()
    else:
        guardar_vip_servers()
    
    await ctx.send(embed=embed_ok("👑 VIP removido", f"Servidor `{guild_id}` ya no es VIP."))

@bot.hybrid_command(name="listvip")
@solo_owners()
async def cmd_listvip(ctx):
    """Lista todos los servidores VIP"""
    if not vip_servers_db:
        return await ctx.send(embed=embed_info("Sin VIP", "No hay servidores VIP registrados."))
    
    lineas = []
    for gid, data in vip_servers_db.items():
        guild = bot.get_guild(gid)
        nombre = guild.name if guild else f"ID: {gid}"
        expires = data.get("expires_at")
        if expires:
            if isinstance(expires, str):
                expires = datetime.fromisoformat(expires)
            expira_str = f"Expira: {expires.strftime('%d/%m/%Y')}"
        else:
            expira_str = "VIP Eterno"
        
        features = ", ".join(data.get("features", []))
        lineas.append(f"**{nombre}**\n└ {expira_str} | {features}")
    
    embed = NexusEmbed(
        title=f"👑 Servidores VIP ({len(vip_servers_db)})",
        description="\n\n".join(lineas[:20]),
        color=0xf1c40f
    )
    embed.set_footer(text="Usa /addvip para agregar más")
    await ctx.send(embed=embed)

# ──────────────────────────────────────────────────────────
# 4. FUNCIÓN PARA ENVIAR EMBED CUSTOMIZADO
# ──────────────────────────────────────────────────────────

async def enviar_embed_customizado(channel: discord.TextChannel, guild_id: int):
    """Envía un embed según la configuración guardada del servidor"""
    if guild_id not in custom_embeds_db:
        return False
    
    config_data = custom_embeds_db[guild_id]
    channel_id = config_data.get("channel_id")
    
    # Verificar que el canal sea el correcto
    if channel.id != channel_id:
        return False
    
    embed = NexusEmbed()
    
    if config_data.get("title"):
        embed.title = config_data["title"]
    
    if config_data.get("description"):
        embed.description = config_data["description"]
    
    if config_data.get("color"):
        embed.color = config_data["color"]
    
    if config_data.get("image_url"):
        embed.set_image(url=config_data["image_url"])
    
    if config_data.get("thumbnail_url"):
        embed.set_thumbnail(url=config_data["thumbnail_url"])
    
    if config_data.get("footer_text"):
        embed.set_footer(text=config_data["footer_text"])
    
    if config_data.get("timestamp", False):
        embed.timestamp = datetime.now(timezone.utc)
    
    if config_data.get("author_name"):
        embed.set_author(
            name=config_data["author_name"],
            icon_url=config_data.get("author_icon_url")
        )
    
    await channel.send(embed=embed)
    return True

# ──────────────────────────────────────────────────────────
# 5. MODAL PARA CUSTOMIZAR EMBED
# ──────────────────────────────────────────────────────────

class CustomiseEmbedModal(discord.ui.Modal, title="🎨 Customizar Embed"):
    """Modal para configurar todos los campos del embed"""
    
    def __init__(self, guild_id: int):
        super().__init__(timeout=300)
        self.guild_id = guild_id
    
    canal_id = discord.ui.TextInput(
        label="📢 ID del canal (opcional)",
        placeholder="Deja vacío para usar el canal actual",
        required=False,
        max_length=20
    )
    
    titulo = discord.ui.TextInput(
        label="📝 Título del embed",
        placeholder="Ej: ¡Bienvenido a mi servidor!",
        required=False,
        max_length=256
    )
    
    descripcion = discord.ui.TextInput(
        label="📄 Descripción",
        placeholder="Texto principal del embed",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=2000
    )
    
    color_hex = discord.ui.TextInput(
        label="🎨 Color (hexadecimal)",
        placeholder="#5865F2 o 0x5865F2",
        required=False,
        max_length=9
    )
    
    imagen_url = discord.ui.TextInput(
        label="🖼️ URL de la imagen (banner)",
        placeholder="https://ejemplo.com/imagen.png",
        required=False,
        max_length=500
    )
    
    async def on_submit(self, interaction: discord.Interaction):
        # Procesar canal
        canal_id = None
        if self.canal_id.value.strip():
            try:
                canal_id = int(self.canal_id.value.strip())
                canal = interaction.guild.get_channel(canal_id)
                if not canal:
                    return await interaction.response.send_message(
                        embed=embed_err("Error", f"No existe el canal con ID `{canal_id}`"),
                        ephemeral=True
                    )
            except ValueError:
                return await interaction.response.send_message(
                    embed=embed_err("Error", "El ID del canal debe ser un número"),
                    ephemeral=True
                )
        else:
            canal_id = interaction.channel.id
        
        # Procesar color
        color = None
        if self.color_hex.value.strip():
            color_hex = self.color_hex.value.strip()
            if color_hex.startswith("#"):
                color_hex = color_hex[1:]
            if color_hex.startswith("0x"):
                color_hex = color_hex[2:]
            try:
                color = int(color_hex, 16)
            except ValueError:
                return await interaction.response.send_message(
                    embed=embed_err("Error", f"Color inválido: `{self.color_hex.value}`. Usa formato como `#5865F2`"),
                    ephemeral=True
                )
        
        # Guardar configuración
        custom_embeds_db[interaction.guild.id] = {
            "channel_id": canal_id,
            "title": self.titulo.value.strip() or None,
            "description": self.descripcion.value.strip() or None,
            "color": color,
            "image_url": self.imagen_url.value.strip() or None,
            "thumbnail_url": None,
            "footer_text": None,
            "timestamp": False,
            "author_name": None,
            "author_icon_url": None
        }
        
        if use_supabase:
            await guardar_custom_embeds_supabase(interaction.guild.id)
        else:
            guardar_custom_embeds()
        
        # Enviar embed de prueba
        embed_prueba = NexusEmbed(
            title=self.titulo.value.strip() or "Embed personalizado",
            description=self.descripcion.value.strip() or "Este es tu embed personalizado.",
            color=color or 0x5865F2
        )
        if self.imagen_url.value.strip():
            embed_prueba.set_image(url=self.imagen_url.value.strip())
        
        embed_prueba.set_footer(text="✅ Embed configurado correctamente")
        
        await interaction.response.send_message(
            embed=embed_ok("🎨 Embed customizado guardado", 
                          f"El embed se enviará automáticamente en <#{canal_id}>\n\n"
                          f"**Vista previa:**"),
            ephemeral=True
        )
        
        canal = interaction.guild.get_channel(canal_id)
        if canal:
            await canal.send(embed=embed_prueba)

# ──────────────────────────────────────────────────────────
# 6. COMANDO /customise (HÍBRIDO)
# ──────────────────────────────────────────────────────────

@bot.hybrid_command(name="customise", aliases=["cust"], description="Personaliza el bot para tu servidor (solo owners)")
async def cmd_customise(ctx, subcomando: str = None, *, args: str = None):
    """
    Personaliza el bot para tu servidor.
    
    COMANDOS DISPONIBLES:
    ┌─────────────────────────────────────────────────────────┐
    │ /customise embeds    → Configurar embed personalizado   │
    │ /customise pro       → Activar funciones PRO (pago)    │
    │ /customise list      → Ver configuración actual        │
    │ /customise clear     → Eliminar configuración          │
    │ /customise test      → Probar embed actual             │
    └─────────────────────────────────────────────────────────┘
    """
    
    # Verificar permisos (solo owners del servidor)
    if not es_owner(ctx.author.id, ctx.guild):
        return await ctx.send(embed=embed_err(
            "❌ Sin permiso",
            "Este comando solo puede ser usado por el **OWNER del servidor**."
        ))
    
    # ──────────────────────────────────────────────────────
    # /customise embeds
    # ──────────────────────────────────────────────────────
    if subcomando and subcomando.lower() == "embeds":
        # Verificar si tiene acceso PRO
        ES_PAGO = False
        
        if ES_PAGO and not tiene_feature_vip(ctx.guild.id, "custom_embeds"):
            embed_pago = NexusEmbed(
                title="🔒 Función Premium - Custom Embeds",
                description="La personalización de embeds es una función **PRO**.\n\n"
                           f"{VIP_PRICE_MESSAGE}\n\n"
                           "**Características PRO:**\n"
                           "• Título personalizado\n"
                           "• Descripción con formato\n"
                           "• Color personalizado\n"
                           "• Imagen de banner\n"
                           "• Múltiples canales\n"
                           "• Y más...",
                color=0xf1c40f,
                timestamp=datetime.now(timezone.utc)
            )
            embed_pago.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/190/190411.png")
            embed_pago.set_footer(text="Contacta a un owner global para activar VIP")
            return await ctx.send(embed=embed_pago)
        
        # Si es slash command, abre el modal
        if hasattr(ctx, "interaction") and ctx.interaction:
           modal = CustomiseEmbedModal(ctx.guild.id)
           return await ctx.interaction.response.send_modal(modal)
        
        # Si es prefix command, mostrar instrucciones
        embed_instrucciones = NexusEmbed(
            title="🎨 Configurar Embed Personalizado",
            description=(
                "Usa el **Slash Command** `/customise subcomando:embeds` para abrir el formulario de configuración.\n\n"
                "**Campos disponibles:**\n"
                "• 📢 **ID del canal** - Deja vacío para usar el canal actual\n"
                "• 📝 **Título** - Título del embed\n"
                "• 📄 **Descripción** - Texto principal\n"
                "• 🎨 **Color** - Color hexadecimal (ej: #5865F2)\n"
                "• 🖼️ **URL de imagen** - Banner del embed\n\n"
                "⚠️ **Nota:** Los comandos con prefijo `!` no soportan formularios. "
                "Por favor, usa `/customise subcomando:embeds` en su lugar."
            ),
            color=0x3498db,
            timestamp=datetime.now(timezone.utc)
        )
        await ctx.send(embed=embed_instrucciones)
    
    # ──────────────────────────────────────────────────────
    # /customise pro
    # ──────────────────────────────────────────────────────
    elif subcomando and subcomando.lower() == "pro":
        if es_servidor_vip(ctx.guild.id):
            # Mostrar info del VIP actual
            vip_data = vip_servers_db[ctx.guild.id]
            expires = vip_data.get("expires_at")
            if expires:
                if isinstance(expires, str):
                    expires = datetime.fromisoformat(expires)
                expira_str = f"Expira: {expires.strftime('%d/%m/%Y %H:%M')}"
            else:
                expira_str = "VIP Eterno - Sin expiración"
            
            features = ", ".join(vip_data.get("features", []))
            
            embed_vip = NexusEmbed(
                title="👑 ¡Ya eres VIP!",
                description=f"Tu servidor tiene activas las funciones PRO.\n\n"
                           f"**Estado:** {expira_str}\n"
                           f"**Funciones:** {features}\n\n"
                           f"✅ Puedes usar `/customise embeds` para personalizar tu embed.",
                color=0x2ecc71,
                timestamp=datetime.now(timezone.utc)
            )
            return await ctx.send(embed=embed_vip)
        else:
            # Mostrar información de cómo obtener VIP
            embed_info_vip = NexusEmbed(
                title="🌟 ¡Activa NEXUS GUARD PRO!",
                description="Lleva tu servidor al siguiente nivel con las funciones premium.\n\n"
                           "**✨ Funciones PRO incluidas:**\n"
                           "• 🎨 **Embeds personalizados** - Diseña mensajes únicos\n"
                           "• 📊 **Estadísticas avanzadas** - Más datos\n"
                           "• 🔧 **Configuración extendida** - Más opciones\n"
                           "• 🚀 **Soporte prioritario** - Respuesta rápida\n\n"
                           f"**💰 Precio:** Contacta a un owner global\n\n"
                           "**📞 ¿Cómo obtenerlo?**\n"
                           "1. Contacta a un owner del bot\n"
                           "2. Solicita activación VIP\n"
                           "3. ¡Disfruta de las funciones PRO!",
                color=0xf1c40f,
                timestamp=datetime.now(timezone.utc)
            )
            embed_info_vip.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/190/190411.png")
            embed_info_vip.set_footer(text="NEXUS GUARD PRO • La mejor protección")
            
            # Mostrar owners de contacto
            owners_list = []
            for owner_id in config.OWNER_IDS[:5]:
                owner = await bot.fetch_user(owner_id)
                if owner:
                    owners_list.append(f"• {owner.name} (`{owner.id}`)")
            
            if owners_list:
                embed_info_vip.add_field(
                    name="👑 Contacta a un owner",
                    value="\n".join(owners_list),
                    inline=False
                )
            
            await ctx.send(embed=embed_info_vip)
    
    # ──────────────────────────────────────────────────────
    # /customise list
    # ──────────────────────────────────────────────────────
    elif subcomando and subcomando.lower() == "list":
        if ctx.guild.id not in custom_embeds_db:
            return await ctx.send(embed=embed_info(
                "📋 Sin configuración",
                "No hay embed personalizado configurado.\n"
                "Usa `/customise embeds` para crear uno."
            ))
        
        config_data = custom_embeds_db[ctx.guild.id]
        canal = ctx.guild.get_channel(config_data.get("channel_id"))
        
        embed = NexusEmbed(
            title="🎨 Configuración actual de embeds",
            color=0x3498db,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.add_field(name="📢 Canal", value=canal.mention if canal else f"ID: {config_data.get('channel_id')}", inline=True)
        embed.add_field(name="📝 Título", value=config_data.get("title") or "❌ No configurado", inline=True)
        embed.add_field(name="🎨 Color", value=f"`{hex(config_data.get('color', 0x5865F2))}`" if config_data.get("color") else "Por defecto", inline=True)
        embed.add_field(name="🖼️ Imagen", value="✅ Configurada" if config_data.get("image_url") else "❌ No", inline=True)
        embed.add_field(name="🖼️ Miniatura", value="✅ Configurada" if config_data.get("thumbnail_url") else "❌ No", inline=True)
        embed.add_field(name="📄 Descripción", value=f"{len(config_data.get('description', ''))} caracteres" if config_data.get("description") else "❌ No", inline=True)
        
        embed.set_footer(text="Usa /customise embeds para modificar | /customise clear para eliminar")
        
        await ctx.send(embed=embed)
    
    # ──────────────────────────────────────────────────────
    # /customise clear
    # ──────────────────────────────────────────────────────
    elif subcomando and subcomando.lower() == "clear":
        if ctx.guild.id in custom_embeds_db:
            del custom_embeds_db[ctx.guild.id]
            if use_supabase:
                supabase = get_supabase()
                if supabase:
                    supabase.table('custom_embeds').delete().eq('guild_id', ctx.guild.id).execute()
            else:
                guardar_custom_embeds()
            await ctx.send(embed=embed_ok("🗑️ Configuración eliminada", "El embed personalizado ha sido eliminado."))
        else:
            await ctx.send(embed=embed_info("Sin configuración", "No hay embed personalizado para eliminar."))
    
    # ──────────────────────────────────────────────────────
    # /customise test
    # ──────────────────────────────────────────────────────
    elif subcomando and subcomando.lower() == "test":
        if ctx.guild.id not in custom_embeds_db:
            return await ctx.send(embed=embed_info(
                "📋 Sin configuración",
                "No hay embed personalizado configurado.\n"
                "Usa `/customise embeds` para crear uno."
            ))
        
        config_data = custom_embeds_db[ctx.guild.id]
        
        embed_prueba = NexusEmbed(
            title=config_data.get("title") or "Embed personalizado",
            description=config_data.get("description") or "Este es tu embed personalizado.",
            color=config_data.get("color") or 0x5865F2,
            timestamp=datetime.now(timezone.utc) if config_data.get("timestamp") else None
        )
        
        if config_data.get("image_url"):
            embed_prueba.set_image(url=config_data["image_url"])
        
        if config_data.get("thumbnail_url"):
            embed_prueba.set_thumbnail(url=config_data["thumbnail_url"])
        
        if config_data.get("footer_text"):
            embed_prueba.set_footer(text=config_data["footer_text"])
        
        if config_data.get("author_name"):
            embed_prueba.set_author(
                name=config_data["author_name"],
                icon_url=config_data.get("author_icon_url")
            )
        
        await ctx.send(embed=embed_prueba)
    
    # ──────────────────────────────────────────────────────
    # /customise help / sin argumentos
    # ──────────────────────────────────────────────────────
    else:
        embed_help = NexusEmbed(
            title="🎨 NEXUS GUARD - Customización",
            description="Personaliza la apariencia del bot en tu servidor.\n\n"
                       f"┌─────────────────────────────────────┐\n"
                       f"│ **COMANDOS DISPONIBLES**            │\n"
                       f"├─────────────────────────────────────┤\n"
                       f"│ `/customise embeds`                 │\n"
                       f"│   → Configurar embed personalizado   │\n"
                       f"│                                     │\n"
                       f"│ `/customise pro`                    │\n"
                       f"│   → Activar funciones PRO (pago)    │\n"
                       f"│                                     │\n"
                       f"│ `/customise list`                   │\n"
                       f"│   → Ver configuración actual        │\n"
                       f"│                                     │\n"
                       f"│ `/customise clear`                  │\n"
                       f"│   → Eliminar configuración          │\n"
                       f"│                                     │\n"
                       f"│ `/customise test`                   │\n"
                       f"│   → Probar embed actual             │\n"
                       f"└─────────────────────────────────────┘\n\n"
                       f"⚠️ **Nota:** Solo el OWNER del servidor puede usar estos comandos.",
            color=0x8B0000,
            timestamp=datetime.now(timezone.utc)
        )
        embed_help.set_footer(text="NEXUS GUARD • Personalización avanzada")
        embed_help.set_thumbnail(url=bot.user.display_avatar.url)
        
        await ctx.send(embed=embed_help)

# ============================================================
#  COMANDO /crimson_msg_owners - Enviar mensaje a TODOS los owners
#  DE CADA SERVIDOR DONDE ESTÁ EL BOT
#  SOLO PARA EL CREADOR DEL BOT
# ============================================================

CREADOR_ID = 1550668533904572561

# ============================================================
#  MODAL
# ============================================================

class CrimsonMsgOwnersModal(discord.ui.Modal, title="📨 ENVIAR MENSAJE A OWNERS"):

    def __init__(self):
        super().__init__(timeout=300)

    titulo = discord.ui.TextInput(
        label="📝 TÍTULO DEL MENSAJE",
        placeholder="Ej: ¡Nueva actualización disponible v3.5!",
        required=True,
        max_length=100
    )

    descripcion = discord.ui.TextInput(
        label="📄 CONTENIDO DEL MENSAJE",
        placeholder="Escribe el mensaje que quieres enviar...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000
    )

    imagen_url = discord.ui.TextInput(
        label="🖼️ URL DE IMAGEN (OPCIONAL)",
        placeholder="https://ejemplo.com/banner.png",
        required=False,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id not in config.OWNER_IDS:
            return await interaction.response.send_message('Comando exclusivo del propietario del bot.', ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from nexus_announcements import broadcast, make_embed
        ok, failed = await broadcast(bot, self.titulo.value, self.descripcion.value,
            self.imagen_url.value.strip(), get_guild_cfg, anuncios_config_db.get,
            log_channel_by_guild.get, config.LOG_CHANNEL_ID, owners=True)
        result = make_embed(bot, 'Comunicado procesado', f'Entregados: **{ok}**\nNo entregados: **{failed}**')
        await interaction.followup.send(embed=result, ephemeral=True)


# ============================================================
#  HYBRID COMMAND
# ============================================================

@bot.hybrid_command(
    with_app_command=False,
    name="crimson_msg_owners",
    aliases=["cmsg", "crimsonmail", "sendtoowners"],
    description="Enviar mensaje a owners de servidores"
)
async def cmd_crimson_msg_owners(ctx):

    # ========================================================
    #  SEGURIDAD
    # ========================================================

    if ctx.author.id not in config.OWNER_IDS:

        embed_error = NexusEmbed(
            title="⛔ ACCESO DENEGADO",
            description="```yaml\n❌ Este comando es exclusivo del creador del bot\n```",
            color=0x8B0000
        )

        return await ctx.send(embed=embed_error)

    # ========================================================
    #  SI ES SLASH COMMAND -> ABRIR MODAL
    # ========================================================

    # ✅ ESTA ES LA PARTE IMPORTANTE
    # Hybrid commands usan ctx.interaction

    if getattr(ctx, "interaction", None):

        try:
            modal = CrimsonMsgOwnersModal()

            await ctx.interaction.response.send_modal(modal)
            return

        except discord.errors.InteractionResponded:

            return await ctx.interaction.followup.send(
                "❌ La interacción ya fue respondida.",
                ephemeral=True
            )

        except Exception as e:

            print(f"❌ Error abriendo modal: {e}")

            return await ctx.send(
                f"❌ Error abriendo formulario:\n```py\n{e}\n```"
            )

    # ========================================================
    #  PREFIX COMMAND
    # ========================================================

    owners_unicos = {}

    for guild in bot.guilds:

        try:

            owner = guild.owner

            if not owner:
                continue

            if owner.id not in owners_unicos:
                owners_unicos[owner.id] = owner

        except Exception:
            pass

    embed_info = NexusEmbed(
        title="📨 SISTEMA DE MENSAJES",
        description=(
            "```yaml\n"
            "Envía comunicados a todos los owners\n"
            "de servidores donde está el bot\n"
            "```"
        ),
        color=0x8B0000,
        timestamp=datetime.now(timezone.utc)
    )

    embed_info.set_author(
        name="🛡️ NEXUS GUARD • Comunicación Global",
        icon_url=bot.user.display_avatar.url
    )

    embed_info.add_field(
        name="┌─────────────────────────────────────┐\n│ 📊 ESTADÍSTICAS",
        value=(
            f"│\n"
            f"│ 🌐 Servidores: {len(bot.guilds)}\n"
            f"│ 👑 Owners únicos: {len(owners_unicos)}\n"
            f"│\n"
            f"│ ⚠️ Usa el slash command:\n"
            f"│ /crimson_msg_owners\n"
            f"│\n"
            f"└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_info.add_field(
        name="┌─────────────────────────────────────┐\n│ 🚀 CÓMO USAR",
        value=(
            "│\n"
            "│ 1️⃣ Ejecuta `/crimson_msg_owners`\n"
            "│ 2️⃣ Completa el formulario\n"
            "│ 3️⃣ Presiona enviar\n"
            "│\n"
            "│ El mensaje llegará por DM\n"
            "│ a todos los owners únicos\n"
            "│\n"
            "└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_info.set_footer(
        text="🛡️ NEXUS GUARD • Sistema Oficial",
        icon_url=ctx.author.display_avatar.url
    )

    await ctx.send(embed=embed_info)



# ============================================================
#  SISTEMA DE ANUNCIOS POR SERVIDOR
#  CONFIGURACIÓN: /setanuncios (solo owner del servidor)
#  ENVIAR: /anuncio (solo owner del servidor)
#  DATOS GUARDADOS EN SUPABASE
# ============================================================

# ── ESTRUCTURA DE DATOS EN MEMORIA ──────────────────────────
anuncios_config_db = {}  # {guild_id: channel_id}
ANUNCIOS_CONFIG_FILE = "anuncios_config.json"

def cargar_anuncios_config():
    """Carga configuración de canales de anuncios desde archivo local"""
    global anuncios_config_db
    if os.path.exists(ANUNCIOS_CONFIG_FILE):
        try:
            with open(ANUNCIOS_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                anuncios_config_db = {int(k): v for k, v in data.items()}
                print(f"  ✅ Canales de anuncios cargados: {len(anuncios_config_db)} servidor(es)")
        except Exception as e:
            print(f"  ⚠️ Error cargando anuncios_config: {e}")
    else:
        print("  📝 Sin anuncios_config.json")

def guardar_anuncios_config():
    """Guarda configuración de canales de anuncios en archivo local"""
    try:
        with open(ANUNCIOS_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in anuncios_config_db.items()}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  ⚠️ Error guardando anuncios_config: {e}")

async def cargar_anuncios_supabase():
    """Carga configuración de canales de anuncios desde Supabase"""
    global anuncios_config_db
    if not use_supabase:
        return cargar_anuncios_config()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        response = supabase.table('anuncios_config').select('*').execute()
        anuncios_config_db = {}
        for row in response.data:
            anuncios_config_db[row['guild_id']] = row['channel_id']
        print(f"  ✅ Canales de anuncios cargados desde Supabase: {len(anuncios_config_db)} servidor(es)")
    except Exception as e:
        print(f"  ⚠️ Error cargando anuncios desde Supabase: {e}")
        cargar_anuncios_config()

async def guardar_anuncios_supabase(guild_id: int, channel_id: int):
    """Guarda configuración de anuncios en Supabase"""
    if not use_supabase:
        return guardar_anuncios_config()
    
    supabase = get_supabase()
    if not supabase:
        return
    
    try:
        supabase.table('anuncios_config').upsert({
            'guild_id': guild_id,
            'channel_id': channel_id,
            'updated_at': datetime.now(timezone.utc).isoformat()
        }).execute()
        print(f"  ✅ Configuración de anuncios guardada para servidor {guild_id}")
    except Exception as e:
        print(f"  ⚠️ Error guardando anuncios en Supabase: {e}")
        guardar_anuncios_config()

async def guardar_anuncio_historial_supabase(guild_id: int, anuncio_id: str, titulo: str, contenido: str, imagen_url: str, footer: str, enviado_por: int):
    path = "ng_announcements.json"
    data = read_json(path,{})
    rows = data.setdefault(str(guild_id),[])
    rows.append({"anuncio_id":anuncio_id,"titulo":titulo,"contenido":contenido,"imagen_url":imagen_url,"footer":footer,"enviado_por":enviado_por,"enviado_en":datetime.now(timezone.utc).isoformat()})
    data[str(guild_id)] = rows[-100:]
    atomic_json(path,data)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  MODAL PARA ENVIAR ANUNCIO
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class EnviarAnuncioModal(discord.ui.Modal, title="📢 ENVIAR ANUNCIO"):
    """Modal para enviar anuncio al canal configurado"""
    
    def __init__(self, guild_id: int):
        super().__init__(timeout=300)
        self.guild_id = guild_id
    
    titulo = discord.ui.TextInput(
        label="📝 TÍTULO DEL ANUNCIO",
        placeholder="Ej: ¡Nuevo evento este sábado!",
        required=True,
        max_length=256
    )
    
    contenido = discord.ui.TextInput(
        label="📄 CONTENIDO DEL ANUNCIO",
        placeholder="Escribe el contenido de tu anuncio aquí...\n\nPuedes usar **negrita**, *cursiva*, `código`\ny hasta [enlaces](https://ejemplo.com)",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000
    )
    
    imagen_url = discord.ui.TextInput(
        label="🖼️ URL DE IMAGEN (OPCIONAL)",
        placeholder="https://ejemplo.com/imagen.png",
        required=False,
        max_length=500
    )
    
    footer_texto = discord.ui.TextInput(
        label="📌 FOOTER / PIE DE PÁGINA (OPCIONAL)",
        placeholder="Ej: ¡No te lo pierdas! | Organizado por el Staff",
        required=False,
        max_length=200
    )
    
    async def on_submit(self, interaction: discord.Interaction):
        # Verificar que sea el owner del servidor
        if not es_owner(interaction.user.id, interaction.guild):
            return await interaction.response.send_message(
                embed=embed_err("❌ Sin permiso", "Solo el OWNER del servidor puede enviar anuncios."),
                ephemeral=True
            )
        
        # Verificar que haya un canal configurado
        if self.guild_id not in anuncios_config_db:
            return await interaction.response.send_message(
                embed=embed_err("❌ Canal no configurado", 
                               f"Usa `/setanuncios #canal` para configurar el canal de anuncios."),
                ephemeral=True
            )
        
        canal_id = anuncios_config_db[self.guild_id]
        canal = interaction.guild.get_channel(canal_id)
        
        if not canal:
            return await interaction.response.send_message(
                embed=embed_err("❌ Canal no encontrado", 
                               "El canal configurado ya no existe. Usa `/setanuncios` para reconfigurarlo."),
                ephemeral=True
            )
        
        await interaction.response.defer(ephemeral=True)
        
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        #  📢 EMBED PROFESIONAL DEL ANUNCIO
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        
        # Determinar color según el servidor
        color_embed = interaction.guild.me.color if interaction.guild.me.color.value != 0 else 0x8B0000
        
        embed_anuncio = NexusEmbed(
            title=f"📢 **{self.titulo.value}**",
            description=self.contenido.value,
            color=color_embed,
            timestamp=datetime.now(timezone.utc)
        )
        
        # Autor (quién envía el anuncio)
        embed_anuncio.set_author(
            name=f"🛡️ ANUNCIO OFICIAL • {interaction.guild.name}",
            icon_url=interaction.guild.icon.url if interaction.guild.icon else bot.user.display_avatar.url
        )
        
        # Imagen si se proporcionó
        if self.imagen_url.value:
            embed_anuncio.set_image(url=self.imagen_url.value)
        
        # Footer personalizado o por defecto
        footer = self.footer_texto.value or f"Anuncio oficial • {interaction.guild.name}"
        embed_anuncio.set_footer(
            text=footer,
            icon_url=interaction.user.display_avatar.url
        )
        
        # Añadir información del remitente (opcional pero profesional)
        embed_anuncio.add_field(
            name="┌─────────────────────────────────────┐\n│ 👑 **PUBLICADO POR**",
            value=f"│\n│ {interaction.user.mention}\n│ `{interaction.user.name}`\n│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        # Enviar el anuncio
        await canal.send(embed=embed_anuncio, **auto_banner(embed_anuncio, interaction.guild, kind="community",channel=canal))
        
        # Guardar en historial (opcional)
        anuncio_id = f"{interaction.guild.id}_{int(datetime.now(timezone.utc).timestamp())}"
        await guardar_anuncio_historial_supabase(
            guild_id=interaction.guild.id,
            anuncio_id=anuncio_id,
            titulo=self.titulo.value,
            contenido=self.contenido.value,
            imagen_url=self.imagen_url.value,
            footer=footer,
            enviado_por=interaction.user.id
        )
        
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        #  ✅ CONFIRMACIÓN PARA EL OWNER
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        
        embed_confirmacion = NexusEmbed(
            title="✅ **ANUNCIO ENVIADO**",
            description="```yaml\nEl anuncio ha sido publicado correctamente\n```",
            color=0x2ecc71,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed_confirmacion.add_field(
            name="┌─────────────────────────────────────┐\n│ 📊 **DETALLES DEL ANUNCIO**",
            value=f"│\n"
                  f"│ 📝 **Título:** {self.titulo.value[:50]}{'...' if len(self.titulo.value) > 50 else ''}\n"
                  f"│ 📄 **Contenido:** {len(self.contenido.value)} caracteres\n"
                  f"│ 🖼️ **Imagen:** {'✅ Incluida' if self.imagen_url.value else '❌ No incluida'}\n"
                  f"│ 📌 **Footer:** {'✅ Personalizado' if self.footer_texto.value else '❌ Por defecto'}\n"
                  f"│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        embed_confirmacion.add_field(
            name="┌─────────────────────────────────────┐\n│ 📢 **PUBLICADO EN**",
            value=f"│\n│ {canal.mention}\n│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        embed_confirmacion.set_footer(
            text=f"🛡️ NEXUS GUARD • Sistema de Anuncios",
            icon_url=interaction.user.display_avatar.url
        )
        
        await interaction.followup.send(embed=embed_confirmacion, ephemeral=True)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  COMANDO: /setanuncios (solo OWNER del servidor)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.hybrid_command(name="setanuncios", aliases=["setanuncio", "configanuncios"])
async def cmd_setanuncios(ctx, canal: discord.TextChannel = None):
    """
    📢 Configura el canal donde se enviarán los anuncios.
    Solo disponible para el OWNER del servidor.
    
    Uso: /setanuncios #canal  → Configurar canal
         /setanuncios         → Ver configuración actual
         /setanuncios remove  → Eliminar configuración
    """
    
    # Verificar permisos (solo owner del servidor)
    if not es_owner(ctx.author.id, ctx.guild):
        return await ctx.send(embed=embed_err(
            "❌ Sin permiso",
            "Este comando solo puede ser usado por el **OWNER del servidor**."
        ))
    
    # ──────────────────────────────────────────────────────────
    #  VER CONFIGURACIÓN ACTUAL
    # ──────────────────────────────────────────────────────────
    if canal is None:
        canal_id = anuncios_config_db.get(ctx.guild.id)
        
        if not canal_id:
            embed = NexusEmbed(
                title="📢 **SISTEMA DE ANUNCIOS**",
                description="```yaml\n⚠️ No hay canal de anuncios configurado\n```",
                color=0xf39c12,
                timestamp=datetime.now(timezone.utc)
            )
            embed.add_field(
                name="┌─────────────────────────────────────┐\n│ 📝 **CÓMO CONFIGURAR**",
                value=f"│\n"
                      f"│ Usa `/setanuncios #canal`\n"
                      f"│ para configurar el canal de anuncios.\n"
                      f"│\n"
                      f"│ Luego usa `/anuncio` o `/anuncio`\n"
                      f"│ para enviar anuncios.\n"
                      f"│\n└─────────────────────────────────────┘",
                inline=False
            )
            embed.set_footer(text="🛡️ NEXUS GUARD • Sistema de Anuncios")
            return await ctx.send(embed=embed)
        
        canal_obj = ctx.guild.get_channel(canal_id)
        
        embed = NexusEmbed(
            title="📢 **SISTEMA DE ANUNCIOS**",
            description="```yaml\n✅ Configuración actual\n```",
            color=0x2ecc71,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📍 **CANAL CONFIGURADO**",
            value=f"│\n"
                  f"│ {canal_obj.mention if canal_obj else f'ID: {canal_id} (❌ Canal eliminado)'}\n"
                  f"│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        embed.add_field(
            name="┌─────────────────────────────────────┐\n│ 📝 **CÓMO USAR**",
            value=f"│\n"
                  f"│ • `/anuncio` o `/anuncio`\n"
                  f"│ • Completa el formulario\n"
                  f"│ • ¡El anuncio se publicará automáticamente!\n"
                  f"│\n└─────────────────────────────────────┘",
            inline=False
        )
        
        embed.set_footer(text="🛡️ NEXUS GUARD • Sistema de Anuncios")
        return await ctx.send(embed=embed)
    
    # ──────────────────────────────────────────────────────────
    #  REMOVER CONFIGURACIÓN
    # ──────────────────────────────────────────────────────────
    if isinstance(canal, str) and canal.lower() == "remove":
        if ctx.guild.id not in anuncios_config_db:
            return await ctx.send(embed=embed_err("Error", "No había ningún canal configurado."))
        
        del anuncios_config_db[ctx.guild.id]
        
        if use_supabase:
            supabase = get_supabase()
            if supabase:
                supabase.table('anuncios_config').delete().eq('guild_id', ctx.guild.id).execute()
        else:
            guardar_anuncios_config()
        
        embed = NexusEmbed(
            title="🗑️ **CONFIGURACIÓN ELIMINADA**",
            description="```yaml\nEl canal de anuncios ha sido desconfigurado\n```",
            color=0x2ecc71,
            timestamp=datetime.now(timezone.utc)
        )
        return await ctx.send(embed=embed)
    
    # ──────────────────────────────────────────────────────────
    #  CONFIGURAR CANAL
    # ──────────────────────────────────────────────────────────
    if not isinstance(canal, discord.TextChannel):
        return await ctx.send(embed=embed_err("Error", "Menciona un canal de texto válido."))
    
    # Verificar permisos del bot en el canal
    perms = canal.permissions_for(ctx.guild.me)
    if not perms.send_messages or not perms.embed_links:
        return await ctx.send(embed=embed_err(
            "❌ Sin permisos",
            f"No tengo permisos para enviar mensajes o embeds en {canal.mention}.\n"
            f"Asegúrate de que el bot tenga permisos de **Enviar Mensajes** y **Insertar Enlaces**."
        ))
    
    # Guardar configuración
    anuncios_config_db[ctx.guild.id] = canal.id
    
    if use_supabase:
        await guardar_anuncios_supabase(ctx.guild.id, canal.id)
    else:
        guardar_anuncios_config()
    
    embed = NexusEmbed(
        title="✅ **CANAL DE ANUNCIOS CONFIGURADO**",
        description="```yaml\nLos anuncios se enviarán automáticamente aquí\n```",
        color=0x2ecc71,
        timestamp=datetime.now(timezone.utc)
    )
    
    embed.add_field(
        name="┌─────────────────────────────────────┐\n│ 📍 **CANAL CONFIGURADO**",
        value=f"│\n│ {canal.mention}\n│\n└─────────────────────────────────────┘",
        inline=False
    )
    
    embed.add_field(
        name="┌─────────────────────────────────────┐\n│ 📝 **CÓMO ENVIAR ANUNCIOS**",
        value=f"│\n"
              f"│ Usa `/anuncio` o `/anuncio`\n"
              f"│ Completa el formulario con:\n"
              f"│ • Título\n"
              f"│ • Contenido\n"
              f"│ • Imagen (opcional)\n"
              f"│ • Footer (opcional)\n"
              f"│\n└─────────────────────────────────────┘",
        inline=False
    )
    
    embed.set_footer(text="🛡️ NEXUS GUARD • Sistema de Anuncios")
    
    await ctx.send(embed=embed)
    
    # Log
    await log_guild(bot, ctx.guild, "📢 Canal de anuncios configurado",
                    f"**{ctx.author}** configuró {canal.mention} como canal de anuncios.",
                    color=0x2ecc71)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  COMANDO: /anuncio (solo OWNER del servidor) - Envía anuncio
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.hybrid_command(name="anuncio", aliases=["anunciar", "announce"])
async def cmd_anuncio(ctx):

    # ──────────────────────────────────────────────────────────
    #  VERIFICAR OWNER
    # ──────────────────────────────────────────────────────────

    if not es_owner(ctx.author.id, ctx.guild):

        embed_perm = embed_err(
            "❌ Sin permiso",
            "Este comando solo puede ser usado por el **OWNER del servidor**."
        )

        # SI ES SLASH
        if hasattr(ctx, "interaction") and ctx.interaction:

            if not ctx.interaction.response.is_done():
                return await ctx.interaction.response.send_message(
                    embed=embed_perm,
                    ephemeral=True
                )

            return await ctx.interaction.followup.send(
                embed=embed_perm,
                ephemeral=True
            )

        # SI ES PREFIX
        return await ctx.send(embed=embed_perm)

    # ──────────────────────────────────────────────────────────
    #  VERIFICAR CONFIG
    # ──────────────────────────────────────────────────────────

    if ctx.guild.id not in anuncios_config_db:

        embed_config = embed_err(
            "❌ Canal no configurado",
            f"Usa `/setanuncios #canal` para configurar el canal de anuncios."
        )

        # SI ES SLASH
        if hasattr(ctx, "interaction") and ctx.interaction:

            if not ctx.interaction.response.is_done():
                return await ctx.interaction.response.send_message(
                    embed=embed_config,
                    ephemeral=True
                )

            return await ctx.interaction.followup.send(
                embed=embed_config,
                ephemeral=True
            )

        # SI ES PREFIX
        return await ctx.send(embed=embed_config)

    # ──────────────────────────────────────────────────────────
    #  SLASH COMMAND -> ABRIR MODAL
    # ──────────────────────────────────────────────────────────

    if hasattr(ctx, "interaction") and ctx.interaction:

        modal = EnviarAnuncioModal(ctx.guild.id)

        if not ctx.interaction.response.is_done():
            return await ctx.interaction.response.send_modal(modal)

        return

    # ──────────────────────────────────────────────────────────
    #  PREFIX COMMAND
    # ──────────────────────────────────────────────────────────

    canal_id = anuncios_config_db[ctx.guild.id]
    canal = ctx.guild.get_channel(canal_id)

    embed_instrucciones = NexusEmbed(
        title="📢 **ENVIAR ANUNCIO**",
        description="```yaml\nPara enviar un anuncio, usa el Slash Command\n```",
        color=0x8B0000,
        timestamp=datetime.now(timezone.utc)
    )

    embed_instrucciones.add_field(
        name="┌─────────────────────────────────────┐\n│ 🚀 **CÓMO USAR**",
        value=(
            "│\n"
            "│ Usa `/anuncio`\n"
            "│ Se abrirá un formulario donde podrás:\n"
            "│ • 📝 Título\n"
            "│ • 📄 Contenido\n"
            "│ • 🖼️ Imagen\n"
            "│ • 📌 Footer\n"
            "│\n└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_instrucciones.add_field(
        name="┌─────────────────────────────────────┐\n│ 📍 **CANAL CONFIGURADO**",
        value=(
            f"│\n│ {canal.mention if canal else '❌ Canal no encontrado'}\n"
            "│\n└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_instrucciones.set_footer(
        text="🛡️ NEXUS GUARD • Sistema de Anuncios",
        icon_url=ctx.author.display_avatar.url
    )

    await ctx.send(embed=embed_instrucciones)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  COMANDO PARA VER EL ÚLTIMO ANUNCIO (OPCIONAL)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.hybrid_command(name="ultimoanuncio", aliases=["lastannounce", "veranuncio"])
async def cmd_ultimo_anuncio(ctx):
    """📢 Muestra el último anuncio enviado en el servidor"""
    
    if ctx.guild.id not in anuncios_config_db:
        return await ctx.send(embed=embed_err("Error", "No hay canal de anuncios configurado en este servidor."))
    
    try:
        rows = read_json("ng_announcements.json",{}).get(str(ctx.guild.id),[])
        if not rows:
            return await ctx.send(embed=embed_info("Sin anuncios", "No se ha enviado ningún anuncio aún."))
        anuncio = rows[-1]

        embed = NexusEmbed(
            title=f"📢 **ÚLTIMO ANUNCIO**",
            description="```yaml\nHistorial de anuncios del servidor\n```",
            color=0x3498db,
            timestamp=datetime.now(timezone.utc)
        )
        
        embed.add_field(
            name="📝 **Título**",
            value=anuncio.get('titulo', 'Sin título'),
            inline=False
        )
        
        embed.add_field(
            name="📄 **Contenido**",
            value=anuncio.get('contenido', 'Sin contenido')[:500],
            inline=False
        )
        
        fecha = datetime.fromisoformat(anuncio['enviado_en']).strftime('%d/%m/%Y %H:%M:%S')
        embed.add_field(
            name="📅 **Enviado**",
            value=fecha,
            inline=True
        )
        
        embed.set_footer(text="🛡️ NEXUS GUARD • Sistema de Anuncios")
        
        await ctx.send(embed=embed)
        
    except Exception as e:
        await ctx.send(embed=embed_err("Error", f"No se pudo obtener el último anuncio: {str(e)[:100]}"))

# ============================================================
#  COMANDO /mensajeservers
#  ENVIAR MENSAJE A TODOS LOS SERVIDORES
#  SOLO PARA EL CREADOR DEL BOT
# ============================================================

CREADOR_ID = 1550668533904572561

# ============================================================
#  MODAL
# ============================================================

class MensajeServersModal(
    discord.ui.Modal,
    title="📨 ENVIAR MENSAJE A TODOS LOS SERVIDORES"
):

    def __init__(self):
        super().__init__(timeout=300)

    titulo = discord.ui.TextInput(
        label="📝 TÍTULO DEL MENSAJE",
        placeholder="Ej: ¡Actualización importante v3.5!",
        required=True,
        max_length=100
    )

    descripcion = discord.ui.TextInput(
        label="📄 CONTENIDO DEL MENSAJE",
        placeholder="Escribe el mensaje que se enviará...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000
    )

    imagen_url = discord.ui.TextInput(
        label="🖼️ URL DE IMAGEN (OPCIONAL)",
        placeholder="https://ejemplo.com/imagen.png",
        required=False,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id not in config.OWNER_IDS:
            return await interaction.response.send_message('Comando exclusivo del propietario del bot.', ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from nexus_announcements import broadcast, make_embed
        ok, failed = await broadcast(bot, self.titulo.value, self.descripcion.value,
            self.imagen_url.value.strip(), get_guild_cfg, anuncios_config_db.get,
            log_channel_by_guild.get, config.LOG_CHANNEL_ID, owners=False)
        result = make_embed(bot, 'Comunicado procesado', f'Entregados: **{ok}**\nNo entregados: **{failed}**')
        await interaction.followup.send(embed=result, ephemeral=True)


# ============================================================
#  HYBRID COMMAND
# ============================================================

@bot.hybrid_command(
    with_app_command=False,
    name="mensajeservers",
    aliases=[
        "msgservers",
        "broadcast",
        "anunciarglobal"
    ],
    description="Mensaje global a todos los servidores"
)
async def cmd_mensajeservers(ctx):

    # ========================================================
    #  SEGURIDAD
    # ========================================================

    if ctx.author.id not in config.OWNER_IDS:

        embed_error = NexusEmbed(
            title="⛔ ACCESO DENEGADO",
            description="```yaml\n❌ Este comando es exclusivo del creador\n```",
            color=0x8B0000
        )

        return await ctx.send(embed=embed_error)

    # ========================================================
    #  VALIDAR SERVIDORES
    # ========================================================

    if len(bot.guilds) == 0:

        embed_error = NexusEmbed(
            title="⚠️ SIN SERVIDORES",
            description="```yaml\nEl bot no está en servidores\n```",
            color=0xe74c3c
        )

        return await ctx.send(embed=embed_error)

    # ========================================================
    #  SLASH COMMAND -> ABRIR MODAL
    # ========================================================

    try:

        if hasattr(ctx, "interaction") and ctx.interaction:

            # Evitar doble respuesta
            if ctx.interaction.response.is_done():

                return await ctx.send(
                    "❌ La interacción ya fue respondida."
                )

            modal = MensajeServersModal()

            await ctx.interaction.response.send_modal(
                modal
            )

            return

    except Exception as e:

        print(f"❌ Error abriendo modal: {e}")

        return await ctx.send(
            embed=NexusEmbed(
                title="❌ ERROR",
                description=f"```py\n{str(e)[:150]}\n```",
                color=0xe74c3c
            )
        )

    # ========================================================
    #  PREFIX COMMAND
    # ========================================================

    embed_info = NexusEmbed(
        title="📨 MENSAJE GLOBAL",
        description=(
            "```yaml\n"
            "Sistema para enviar comunicados\n"
            "a todos los servidores\n"
            "```"
        ),
        color=0x8B0000,
        timestamp=datetime.now(timezone.utc)
    )

    embed_info.set_author(
        name="🛡️ NEXUS GUARD • Comunicación Global",
        icon_url=bot.user.display_avatar.url
    )

    embed_info.add_field(
        name="┌─────────────────────────────────────┐\n│ 📊 ESTADÍSTICAS",
        value=(
            f"│\n"
            f"│ 🌐 Servidores: {len(bot.guilds)}\n"
            f"│\n"
            f"│ ⚠️ Usa el slash command:\n"
            f"│ `/mensajeservers`\n"
            f"│\n"
            f"└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_info.add_field(
        name="┌─────────────────────────────────────┐\n│ 🚀 CÓMO USAR",
        value=(
            "│\n"
            "│ 1️⃣ Ejecuta `/mensajeservers`\n"
            "│ 2️⃣ Completa el formulario\n"
            "│ 3️⃣ Presiona enviar\n"
            "│\n"
            "│ El mensaje llegará a todos\n"
            "│ los servidores del bot\n"
            "│\n"
            "└─────────────────────────────────────┘"
        ),
        inline=False
    )

    embed_info.set_footer(
        text="🛡️ NEXUS GUARD • Sistema Oficial",
        icon_url=ctx.author.display_avatar.url
    )

    await ctx.send(embed=embed_info)

@bot.hybrid_command(name="forcesync")
@solo_owners()
async def cmd_forcesync(ctx, servidor: bool = False):
    """Sincronización global y opcionalmente del servidor actual."""
    if ctx.interaction and not ctx.interaction.response.is_done():
        await ctx.defer(ephemeral=True)
    results, errors = await sync_nexus_commands(ctx.guild if servidor else None)
    await ctx.send(embed=(embed_warn if errors else embed_ok)("Sincronización de comandos", "\n".join(results + errors)), ephemeral=True)

# ============================================================
#  OPTIMIZACIONES ADICIONALES - LIMPIEZA DE CACHÉS
# ============================================================

# Caché para es_exento()
_exento_cache = {}
_EXENTO_CACHE_TTL = 60

def es_exento_cached(uid: int) -> bool:
    ahora = datetime.now(timezone.utc).timestamp()
    if uid in _exento_cache:
        cached_time, resultado = _exento_cache[uid]
        if ahora - cached_time < _EXENTO_CACHE_TTL:
            return resultado
    resultado = es_owner(uid) or uid in whitelist_db
    _exento_cache[uid] = (ahora, resultado)
    return resultado

# Cache para scam
_scam_cache = {}
_SCAM_CACHE_TTL = 300

def analizar_scam_cached(contenido: str) -> dict:
    ahora = datetime.now(timezone.utc).timestamp()
    if contenido in _scam_cache:
        cached_time, resultado = _scam_cache[contenido]
        if ahora - cached_time < _SCAM_CACHE_TTL:
            return resultado
    resultado = analizar_scam(contenido)
    _scam_cache[contenido] = (ahora, resultado)
    return resultado

# Limpieza periódica de cachés
@tasks.loop(hours=2)
async def limpiar_caches():
    _config_cache.clear()
    _config_cache_time.clear()
    _riesgo_cache.clear()
    _miembros_cache.clear()
    _exento_cache.clear()
    _scam_cache.clear()
    obtener_economia_cache.cache_clear()
    print("🧹 Todas las cachés limpiadas")

# En on_ready(), agregar:
# limpiar_caches.start()  
# ============================================================
#                       INICIAR BOT
# ============================================================

# Runtime state checkpoint. Ephemeral caches, voice URLs and credentials are excluded.
_nexus_sync_lock = asyncio.Lock()

def _runtime_encode(value):
    if isinstance(value, datetime): return {"__ng_datetime__":value.isoformat()}
    if isinstance(value, set): return {"__ng_set__":sorted(value)}
    if isinstance(value, dict): return {str(k):_runtime_encode(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [_runtime_encode(v) for v in value]
    return value

def _runtime_decode(value):
    if isinstance(value, dict):
        if set(value)=={"__ng_datetime__"}: return datetime.fromisoformat(value["__ng_datetime__"])
        if set(value)=={"__ng_set__"}: return set(value["__ng_set__"])
        return {(int(k) if k.isdigit() else k):_runtime_decode(v) for k,v in value.items()}
    if isinstance(value,list): return [_runtime_decode(v) for v in value]
    return value

_RUNTIME_FILES = {
    "ng_moderation_runtime.json": ("warn_db","alts_detectados","apelaciones_cooldown"),
    "ng_community_runtime.json": ("active_giveaways","active_polls","active_tickets","active_tickets_advanced"),
    "ng_snapshots.json": ("snapshots_db","backup_data"),
}

def cargar_runtime_nexus():
    for filename,names in _RUNTIME_FILES.items():
        values = read_json(filename,{})
        for name in names:
            if name not in values: continue
            restored = _runtime_decode(values[name])
            if name=="warn_db": restored=defaultdict(list,restored)
            globals()[name]=restored
    # Existing older snapshot files remain available after migration.
    from pathlib import Path
    for path in Path('.').glob('snapshot_*.json'):
        try:
            gid=int(path.stem.split('_',1)[1])
            if gid not in snapshots_db: snapshots_db[gid]=[read_json(path,{})]
        except (ValueError,OSError): pass
    if not os.path.exists('ng_moderation_runtime.json') and os.path.exists('warns_data.json'):
        old=read_json('warns_data.json',{})
        if isinstance(old,dict):
            for k,v in old.items():
                if str(k).isdigit() and isinstance(v,list): warn_db[int(k)]=v
    if os.path.exists('dominios_permitidos.json'):
        domains=read_json('dominios_permitidos.json',[])
        if isinstance(domains,list): config.DOMINIOS_PERMITIDOS=domains

def checkpoint_nexus():
    for filename,names in _RUNTIME_FILES.items():
        value={name:_runtime_encode(globals()[name]) for name in names}
        if read_json(filename,None)!=value: atomic_json(filename,value)
    if read_json("dominios_permitidos.json",None)!=config.DOMINIOS_PERMITIDOS:
        atomic_json("dominios_permitidos.json",config.DOMINIOS_PERMITIDOS)
    # Local loaders keep their original formats. New cloud layer mirrors those files.

async def persist_nexus():
    if not getattr(bot,'storage',None): return False
    async with _nexus_sync_lock:
        try:
            checkpoint_nexus()
            files=await asyncio.to_thread(bot.storage.files)
            count=await asyncio.to_thread(bot.storage.flush,files)
            if count: print(f"  💾 Supabase: {count} documentos sincronizados")
            return True
        except Exception as e:
            print(f"  ⚠️ Guardado pendiente: {e}")
            return False

install_extras(bot, lambda: mantenimiento_activo, get_guild_cfg, guardar_guild_configs)
from nexus_owner_panel import install as install_owner_panel
def owner_set_maintenance(mode):
    global mantenimiento_activo
    if mode not in ('on','off','status'):raise ValueError('Estado inválido.')
    if mode!='status':
        value=mode=='on'
        atomic_json(MANTENIMIENTO_FILE,{'activo':value})
        mantenimiento_activo=value
    return mantenimiento_activo

bot.nexus_owner_maintenance=owner_set_maintenance
bot.nexus_owner_sync=sync_nexus_commands
install_owner_panel(bot)
from nexus_owner_panel import install_native_controls
install_native_controls(bot)

from nexus_ai_discord import install_ai
nexus_ai_mention = install_ai(bot, get_guild_cfg, guardar_guild_configs,
    lambda gid: (_config_cache.pop(gid, None), _config_cache_time.pop(gid, None)),
    lambda: mantenimiento_activo)

from nexus_integrations import install as install_integrations
install_integrations(bot)
from nexus_premium import install as install_premium
def premium_set_title(uid,title):
    from copy import deepcopy
    updated=deepcopy(perfiles_db); updated.setdefault(uid,{})['custom_title']=title
    atomic_json(PERFILES_FILE,{str(k):v for k,v in updated.items()})
    perfiles_db.clear(); perfiles_db.update(updated)
install_premium(bot,es_admin_bot,lambda uid:idiomas_usuarios.get(uid),premium_set_title)

@tasks.loop(minutes=5)
async def premium_role_cleanup():
    if bot.is_ready():
        await bot.premium.reconcile(bot)


@tasks.loop(hours=6)
async def premium_expiry_reminders():
    if bot.is_ready() and getattr(bot, 'nexus_initialized', False):
        try:
            from nexus_premium_notices import expiry_check
            await expiry_check(bot)
        except Exception:
            logging.getLogger(__name__).exception('Premium expiry reminder check failed')

# Discord permits 100 roots including the Music cog. Relocate emoji preview into the information group.
_emoji_cmd=bot.tree.remove_command('emojis')
if _emoji_cmd is not None: bot.tree.get_command('informacion').add_command(_emoji_cmd)
@bot.tree.command(name='dashboard',description='Abre el centro de control web de NexusGuard')
@app_commands.guild_only()
async def slash_dashboard(i:discord.Interaction):
    e,v=dashboard_card(i.guild)
    await i.response.send_message(embed=e,view=v,ephemeral=True,**auto_banner(e,i.guild,kind='dashboard',channel=i.channel))
@bot.tree.get_command('ajustes').command(name='dasboard',description='Acceso alternativo al dashboard web')
async def slash_dasboard(i:discord.Interaction):
    await slash_dashboard.callback(i)
for _cmd in bot.tree.get_commands():
    if isinstance(_cmd,app_commands.Command) and (private_info(_cmd.qualified_name) or _cmd.name in {"ban","unban","kick","mute","unmute","timeout","untimeout"}):
        _cmd.default_permissions=discord.Permissions(administrator=True)

# Keep the Discord root command limit (100 including Music).
_channelinfo_cmd = bot.tree.remove_command('channelinfo')
if _channelinfo_cmd is not None:
    bot.tree.get_command('informacion').add_command(_channelinfo_cmd)
from nexus_bot_joins import install as install_bot_joins, notify_nexus
install_bot_joins(bot, get_guild_cfg, lambda: guild_configs, GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None), _config_cache_time.pop(gid,None)), config.OWNER_IDS)

from nexus_trap import install as install_trap
install_trap(bot, get_guild_cfg, lambda: guild_configs, GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None), _config_cache_time.pop(gid,None)))

from nexus_audit_logs import install as install_audit_logs
install_audit_logs(bot, get_guild_cfg, lambda: guild_configs, GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None), _config_cache_time.pop(gid,None)),
    lambda gid: log_channel_by_guild.get(gid) or config.LOG_CHANNEL_ID)

from nexus_defense import Defense, install as install_defense
install_defense(bot, Defense(bot,get_guild_cfg,lambda: guild_configs,GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None),_config_cache_time.pop(gid,None)),
    lambda: permisos_backup,guardar_permisos_backup,general_log_channel,verificar_accion_bot_externo,persist_nexus))

from nexus_social import Social, install as install_social
install_social(bot, Social(bot,get_guild_cfg,lambda: guild_configs,GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None),_config_cache_time.pop(gid,None))))

from nexus_v12 import install as install_v12
install_v12(bot,get_guild_cfg,lambda: guild_configs,GUILD_CONFIGS_FILE,
    lambda gid: (_config_cache.pop(gid,None),_config_cache_time.pop(gid,None)),lambda: alianzas_db,guardar_alianzas)

from nexus_v14 import install as install_v14
install_v14(bot,guardar_guild_configs)
from nexus_community_plus import install as install_community_plus
install_community_plus(bot,lambda:mantenimiento_activo)
from nexus_invite_roles import install as install_community_access
install_community_access(bot,get_guild_cfg,guardar_guild_configs,captcha_pendiente,lambda:mantenimiento_activo)
from nexus_minigames import install as install_minigames
install_minigames(bot,get_guild_cfg)
from nexus_control_center import install as install_control_center
install_control_center(bot,get_guild_cfg)

@bot.event
async def on_guild_join(guild):
    if getattr(bot,'nexus_initialized',False):
        from nexus_announcements import provision_notice_channels
        asyncio.create_task(provision_notice_channels(bot,[guild]))
        await notify_nexus(bot, guild, guild_configs)

# Registered once; all starts and retries use these same live configuration callbacks.
bot.nexus_promotion_args = (get_guild_cfg, lambda gid: anuncios_config_db.get(gid),
    lambda gid: log_channel_by_guild.get(gid), config.LOG_CHANNEL_ID)

if __name__ == "__main__":
    print("🛡️ Iniciando NEXUS GUARD...")
    
    if not config.BOT_TOKEN or config.BOT_TOKEN == "tu_token_aqui":
        print("❌ ERROR: BOT_TOKEN no configurado")
    elif not config.OWNER_IDS:
        print("❌ ERROR: OWNER_IDS no configurado")
    else:
        async def main():
            from dashboard import start_dashboard
            from dashboard_bridge import make_handler
            handler=make_handler(bot,get_guild_cfg,lambda: guild_configs,GUILD_CONFIGS_FILE,lambda gid: (_config_cache.pop(gid,None),_config_cache_time.pop(gid,None)),persist_nexus, audit=lambda guild,title,description,**kw: log_guild(bot,guild,title,description,**kw))
            server=start_dashboard(handler,asyncio.get_running_loop())
            try:
                from nexus_rate_limits import login_with_backoff, install_http_guard, connect_with_backoff
                install_http_guard(bot)
                async with bot:
                    if await login_with_backoff(bot,config.BOT_TOKEN):
                        await connect_with_backoff(bot)
                    # Keep HTTP health/public pages available on a terminal login
                    # error or a graceful Discord disconnect. Do not spin/restart.
                    print('  ⚠️ Discord desconectado; web disponible en modo mantenimiento.')
                    await asyncio.Event().wait()
            finally:
                await asyncio.to_thread(server.shutdown)
                server.server_close()
        asyncio.run(main())
