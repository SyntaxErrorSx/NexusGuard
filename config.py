"""
config.py — Configuración centralizada de Nexus Guard v3
Carga variables desde .env y define todos los ajustes del bot.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Credenciales ──────────────────────────────────────────
BOT_TOKEN   = os.getenv("BOT_TOKEN", "")
PREFIX      = os.getenv("PREFIX", "-")
LEGACY_PREFIX = os.getenv("NEXUS_LEGACY_PREFIX", "0") == "1"
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0") or "0")
INVITE_PROPIO  = os.getenv("INVITE_PROPIO", "")

_owner_raw = os.getenv("OWNER_IDS", "")
OWNER_IDS = list(dict.fromkeys([1550668533904572561] + [int(x.strip()) for x in _owner_raw.split(",") if x.strip().isdigit()]))

# ── Anti-Spam ─────────────────────────────────────────────
SPAM_MENSAJES  = 5      # mensajes en...
SPAM_SEGUNDOS  = 5      # ...N segundos = mute
SPAM_MUTE_MIN  = 10     # minutos de mute
SPAM_IGUAL_MSG = 3      # mensajes idénticos consecutivos = spam

# ── Anti-Raid ─────────────────────────────────────────────
RAID_JOINS    = 5       # joins en...
RAID_SEGUNDOS = 10      # ...N segundos = raid

# ── Anti-Nuke ─────────────────────────────────────────────
NUKE_ACCIONES  = 3      # acciones en...
NUKE_SEGUNDOS  = 10     # ...N segundos = nuke
NUKE_BAN_AUTO  = False  # banear automáticamente al nuker (True/False)

# ── Cuentas nuevas ────────────────────────────────────────
CUENTA_DIAS_MIN = 3     # días mínimos de antigüedad
CUENTA_ACCION   = "kick"  # "kick", "ban" o "log"

# ── Anti-Invite ───────────────────────────────────────────
ANTI_INVITE_ACTIVO = True

# ── Anti-Mention Spam ─────────────────────────────────────
MAX_MENCIONES    = 5    # menciones en un mismo mensaje = mute
MENTION_MUTE_MIN = 15

# ── Anti-Link ─────────────────────────────────────────────
# Lista de dominios permitidos además del invite propio
DOMINIOS_PERMITIDOS = ["https://www.youtube.com/@YimForceDev_1"]  # Ej: ["youtube.com", "twitch.tv"]

# ── Verificación ─────────────────────────────────────────
# Si True, los nuevos miembros deben reaccionar a un mensaje para hablar
VERIFICACION_ACTIVA = False
VERIFICACION_EMOJI  = "✅"

# ── Auto-Roles ────────────────────────────────────────────
# Roles que se dan automáticamente al unirse (nombres exactos)
AUTO_ROLES = []   # Ej: ["Miembro", "Verificado"]

# ── Alt Detection ─────────────────────────────────────────
ALT_DIAS_SOSPECHOSO = 30