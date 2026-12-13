"""Discord UI for Nexus AI. Installed as a single slash root (/ia)."""
import logging
import re
import time
from collections import OrderedDict

import discord
from discord import app_commands

from nexus_ai import AIError, AIService, LABELS, GLOBAL_CHOICES, SECRET, message_prompt, explicit_prompt, disabled_message, OFF_MESSAGE, channel_allowed
from nexus_ui import NexusEmbed, auto_banner, emoji, set_style_context

NO_MENTIONS = discord.AllowedMentions.none()
GOLD = 0xD4AF60
log = logging.getLogger(__name__)


def safe_text(s):
    return discord.utils.escape_mentions(SECRET.sub("[credencial omitida]", str(s)))


def clip_text(text, limit=3850):
    text = safe_text(text or "").strip()
    return text if len(text) <= limit else text[: limit - 30] + "\n\n*Respuesta recortada.*"


def plain_answer_text(text):
    text = clip_text(text, 1900)
    return text or "No recibí contenido de respuesta."


def make_embed(bot, title, desc, *, error=False):
    e = NexusEmbed(title=title, description=desc, color=0xEF5675 if error else GOLD)
    e.set_author(name="NEXUSGUARD  /  AI STUDIO", icon_url=bot.user.display_avatar.url if bot.user else None)
    e.set_footer(text="NexusGuard • Asistente inteligente")
    return e


def answer_embed(bot, answer):
    return make_embed(bot, f'{emoji("ai")} Nexus AI', clip_text(answer.text))


def output_mode(cfg):
    mode = str(cfg.get("ai_response_mode", "embed")).strip().lower()
    return mode if mode in {"embed", "texto"} else "embed"


async def disabled_interaction(i):
    try:
        text=disabled_message(i.user.id,i.id)
    except Exception:
        log.exception("IA: no se pudo guardar descuento slash")
        text=OFF_MESSAGE+" No se pudo aplicar el descuento."
    if i.response.is_done():
        return await i.followup.send(text,ephemeral=True,allowed_mentions=NO_MENTIONS)
    return await i.response.send_message(text,ephemeral=True,allowed_mentions=NO_MENTIONS)

def install_ai(bot, get_cfg, save_cfg, invalidate, maintenance):
    service = AIService()
    bot.nexus_ai = service
    bot.nexus_ai_config = get_cfg
    notices = OrderedDict()
    import asyncio
    from nexus_ai_context import guild_context
    from nexus_ai_files import read_attachments
    attachment_slots=asyncio.Semaphore(2)

    def scope(guild, channel, user):
        return (guild.id, channel.id, user.id)

    def selected(guild):
        return service.selected()

    def is_admin(user):
        return isinstance(user, discord.Member) and user.guild_permissions.manage_guild

    def notice_ok(message):
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now - notices.get(key, -1e9) < 20:
            return False
        notices[key] = now
        notices.move_to_end(key)
        while len(notices) > 512:
            notices.popitem(last=False)
        return True

    def permitted(guild, channel, user):
        cfg = get_cfg(guild.id)
        if maintenance():
            return "La IA no está disponible durante el mantenimiento."
        if not service.enabled:
            return OFF_MESSAGE
        if not cfg.get("ai_enabled", True):
            return "La IA está desactivada aquí. Un administrador puede activarla con `/ia configurar`."
        if cfg.get("emergency_mode") or cfg.get("lockdown_mode"):
            return "La IA no está disponible durante un bloqueo de seguridad."
        allowed = cfg.get("ai_channel_id")
        if not channel_allowed(allowed, channel.id):
            return f"Utiliza la IA en <#{allowed}>."
        from nexus_v14 import disabled
        if disabled(bot, guild, "ia preguntar"):
            return "El comando de IA está desactivado en el dashboard."
        if getattr(user, "is_timed_out", lambda: False)():
            return "No puedes usar la IA durante un timeout."
        from nexus_commerce import ai_access
        if not ai_access(bot,user.id,guild.id,member=user):
            return 'Nexus AI requiere un plan personal o acceso compartido habilitado en este servidor. https://www.nexusforms.lat/premium'
        return None

    def error_embed(message):
        return make_embed(bot, f'{emoji("alert")} IA no disponible', f"> {message}", error=True)

    def info_embed():
        return make_embed(
            bot,
            "✦ Conversa con Nexus AI",
            "### Tu asistente inteligente\n"
            "> Mencióname, escribe Nexx seguido de tu pregunta o usa `/ia preguntar`.\n\n"
            "Tus respuestas pueden salir en **embed** o en **texto normal** según la configuración del servidor.\n"
            "`/ia estado` · `/ia limpiar` · `/ia configurar`",
        )

    async def send_text_reply(message, text):
        content = plain_answer_text(text)
        try:
            await message.reply(content, mention_author=False, allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            try:
                await message.channel.send(content, allowed_mentions=NO_MENTIONS)
            except discord.HTTPException as exc:
                log.warning("IA: texto no entregado guild=%s canal=%s HTTP=%s", message.guild.id, message.channel.id, exc.status)

    async def send_embed_reply(message, embed, fallback):
        # A missing attachment or invalid custom style must not hide the answer.
        options = {}
        try:
            options = auto_banner(embed, message.guild, kind="ai", channel=message.channel)
            await message.reply(embed=embed, mention_author=False, allowed_mentions=NO_MENTIONS, **options)
            return
        except Exception as exc:
            log.warning("IA: embed con banner falló guild=%s tipo=%s", message.guild.id, type(exc).__name__)
        finally:
            if 'file' in options:
                options['file'].close()
        try:
            if str(getattr(embed.image, 'url', '')).startswith('attachment://'):
                embed.set_image(url=None)
            await message.channel.send(embed=embed, allowed_mentions=NO_MENTIONS)
        except Exception as exc:
            log.warning("IA: embed sin banner falló guild=%s tipo=%s", message.guild.id, type(exc).__name__)
            await send_text_reply(message, fallback)

    async def mention(message):
        if not bot.user or message.author.bot or message.webhook_id or not message.guild:
            return False
        prompt = message_prompt(message, bot.user.id)
        if prompt is None:
            return False
        if not service.enabled:
            try:
                text=disabled_message(message.author.id,message.id,charge=explicit_prompt(message,bot.user.id) and bool(prompt or getattr(message,"attachments",())))
            except Exception:
                log.exception("IA: no se pudo guardar descuento")
                text=OFF_MESSAGE+" No se pudo aplicar el descuento."
            await send_text_reply(message,text)
            return True
        async def respond(text, *, error=False, info=False):
            if output_mode(get_cfg(message.guild.id)) == "texto":
                await send_text_reply(message, text)
                return
            try:
                embed = info_embed() if info else error_embed(text) if error else make_embed(bot, f'{emoji("ai")} Nexus AI', clip_text(text))
            except Exception:
                await send_text_reply(message, text)
                return
            await send_embed_reply(message, embed, text)
        try:
            try:
                set_style_context(bot, message.guild)
                from nexus_ui import set_command_style
                set_command_style(bot,message.guild,"ia preguntar")
            except Exception as exc:
                log.warning("IA: estilo no disponible guild=%s tipo=%s", message.guild.id, type(exc).__name__)
            issue = permitted(message.guild, message.channel, message.author)
            if issue:
                if notice_ok(message):
                    await respond(issue, error=True)
                return True
            attachments=bool(getattr(message,"attachments",()))
            if attachments and (message.author.id!=message.guild.owner_id or not re.search(rf'<@!?{bot.user.id}>',message.content or "")):
                await respond("Solo el propietario del servidor puede adjuntar archivos al mencionar a NexusGuard.",error=True);return True
            if not prompt and not attachments:
                if notice_ok(message):
                    await respond("Mencióname junto a una pregunta o usa `/ia preguntar`.", info=True)
                return True
            try:
                await message.channel.typing()
            except Exception:
                pass
            from nexus_commerce import reserve_ai,refund_ai
            ticket=reserve_ai(bot,message.author.id,message.guild.id,member=message.author)
            if not ticket:
                await respond('No quedan consultas disponibles o alcanzaste el límite diario compartido. Consulta /ia estado.',error=True);return True
            try:
                docs,images=[],[]
                if attachments:
                    if attachment_slots.locked():raise AIError('El lector de archivos está ocupado. Inténtalo después.')
                    async with attachment_slots:docs,images=await read_attachments(message,bot.user.id)
                answer = await service.ask(scope(message.guild, message.channel, message.author), prompt or 'Describe y resume los archivos adjuntos.', selected(message.guild), context=guild_context(message.guild,message.channel,message.author),documents=docs,images=images)
            except BaseException:
                refund_ai(ticket);raise
            await respond(answer.text)
        except AIError as exc:
            await respond(str(exc), error=True)
        except Exception as exc:
            log.warning("IA mención: guild=%s tipo=%s", message.guild.id, type(exc).__name__)
            await send_text_reply(message, "Nexus AI: error interno. Contacta al propietario del bot y consulta `/ia estado`.")
        return True

    async def interaction_answer(i, text, *, error=False):
        if output_mode(get_cfg(i.guild.id)) == "texto":
            return await i.followup.send(plain_answer_text(text), allowed_mentions=NO_MENTIONS)
        options = {}
        try:
            e = error_embed(text) if error else make_embed(bot, f'{emoji("ai")} Nexus AI', clip_text(text))
            options = auto_banner(e, i.guild, kind="ai", channel=i.channel)
            return await i.followup.send(embed=e, allowed_mentions=NO_MENTIONS, **options)
        except Exception as exc:
            log.warning("IA slash: embed falló guild=%s tipo=%s", i.guild.id, type(exc).__name__)
            return await i.followup.send(plain_answer_text(text), allowed_mentions=NO_MENTIONS)
        finally:
            if 'file' in options:
                options['file'].close()

    group = app_commands.Group(name="ia", description="Nexus AI · asistente inteligente", guild_only=True)

    @group.command(name="preguntar", description="Conversa con la IA de NexusGuard")
    @app_commands.guild_only()
    @app_commands.describe(pregunta="Tu pregunta (no incluyas datos privados)")
    async def ask(i: discord.Interaction, pregunta: app_commands.Range[str, 1, 2000]):
        if not service.enabled:
            return await disabled_interaction(i)
        issue = permitted(i.guild, i.channel, i.user)
        if issue:
            return await i.response.send_message(plain_answer_text(issue), ephemeral=True, allowed_mentions=NO_MENTIONS)
        await i.response.defer(thinking=True)
        try:
            from nexus_commerce import reserve_ai,refund_ai
            ticket=reserve_ai(bot,i.user.id,i.guild.id,member=i.user)
            if not ticket:return await interaction_answer(i,'No quedan consultas disponibles o alcanzaste el límite diario compartido.',error=True)
            try:answer = await service.ask(scope(i.guild, i.channel, i.user), pregunta, selected(i.guild),context=guild_context(i.guild,i.channel,i.user))
            except BaseException:
                refund_ai(ticket);raise
        except AIError as exc:
            return await interaction_answer(i, str(exc), error=True)
        except Exception as exc:
            log.warning("IA slash: guild=%s tipo=%s", i.guild.id, type(exc).__name__)
            return await interaction_answer(i, "Error interno de IA. Consulta `/ia estado`.", error=True)
        await interaction_answer(i, answer.text)

    @group.command(name="estado", description="Consulta el proveedor y la configuración de IA")
    @app_commands.guild_only()
    async def status(i: discord.Interaction):
        cfg = get_cfg(i.guild.id)
        e = make_embed(
            bot,
            "✦ Estado de Nexus AI",
            "### Motor conversacional\n"
            "> Menciona al bot o usa `/ia preguntar`. Las respuestas pueden salir en embed o en texto normal según la preferencia del servidor.",
        )
        if not service.enabled:
            e.add_field(name="Mantenimiento global",value="IA bloqueada para todos. Las solicitudes explícitas descuentan hasta 100 créditos IA de tu saldo personal, sin deuda.",inline=False)
        from nexus_commerce import shared_summary, ai_access
        shared=shared_summary(bot,i.guild,cfg)
        mode='Activado' if service.enabled and shared['eligible'] and shared['enabled'] else 'Desactivado o sin plan compatible'
        e.add_field(name="IA comunitaria",value=mode,inline=True)
        e.add_field(name="Tu acceso",value="Habilitado" if service.enabled and ai_access(bot,i.user.id,i.guild.id,member=i.user) else "No habilitado",inline=True)
        if shared['eligible'] and shared['enabled']:
            e.add_field(name="Límite comunitario",value=f"{cfg.get('ai_shared_daily','10')} consultas por miembro al día (UTC)",inline=False)
        if i.user.id==i.guild.owner_id:
            e.add_field(name="Cuota del plan compartido",value=f"{shared['remaining']:,} / {shared['total']:,} consultas",inline=False)
        from config import OWNER_IDS
        if i.user.id in OWNER_IDS:e.add_field(name="Proveedor activo", value=LABELS[selected(i.guild)], inline=True)
        e.add_field(name="Servidor", value="Activo" if service.enabled and cfg.get("ai_enabled", True) else "Desactivado", inline=True)
        e.add_field(name="Canal", value=f'<#{cfg["ai_channel_id"]}>' if cfg.get("ai_channel_id") else "Todos los permitidos", inline=True)
        e.add_field(name="Modo de respuesta", value="Texto normal" if output_mode(cfg) == "texto" else "Embed premium", inline=True)
        if i.user.id in OWNER_IDS:
            e.add_field(
                name="Proveedores",
                value="\n".join(
                    f'**{LABELS[n]}** · ' + ("Configurado" if p.key and p.model else "Sin configurar")
                    for n, p in service.providers.items()
                ),
                inline=False,
            )
            e.add_field(name="Modelo seleccionado", value=safe_text(service.providers[selected(i.guild)].model) if service.enabled else "Ninguno · mantenimiento", inline=True)
        e.add_field(name="Acceso a menciones", value="Intent activo en código" if bot.intents.message_content else "Intent desactivado en código", inline=False)
        e.add_field(name="Memoria temporal", value="10 minutos · por usuario y canal" if service.memory_on else "Desactivada", inline=True)
        if i.user.id in OWNER_IDS:e.add_field(name="Proveedor alternativo", value="Desactivado · selección global estricta", inline=True)
        await i.response.send_message(embed=e, ephemeral=True, allowed_mentions=NO_MENTIONS, **auto_banner(e, i.guild, kind="ai", channel=i.channel))

    @group.command(name="limpiar", description="Olvida tu contexto temporal en este canal")
    @app_commands.guild_only()
    async def reset(i: discord.Interaction):
        s = scope(i.guild, i.channel, i.user)
        if s in service.active:
            return await i.response.send_message("Espera a que termine tu respuesta.", ephemeral=True)
        service.reset(s)
        e = make_embed(bot, "Contexto limpiado", "No se conservarán tus turnos anteriores en la memoria temporal del bot.")
        await i.response.send_message(embed=e, ephemeral=True, **auto_banner(e, i.guild, kind="ai", channel=i.channel))

    @group.command(name="configurar", description="Activa la IA, restringe su canal y elige el estilo de respuesta")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(activa="Permite usar la IA en este servidor", canal="Canal permitido; si lo omites, todos los canales", modo="Cómo quieres que responda la IA")
    @app_commands.choices(
        modo=[
            app_commands.Choice(name="Embed premium", value="embed"),
            app_commands.Choice(name="Texto normal", value="texto"),
        ]
    )
    async def settings(i: discord.Interaction, activa: bool, canal: discord.TextChannel | None = None, modo: str = "embed"):
        if not isinstance(i.user, discord.Member) or not i.user.guild_permissions.manage_guild:
            return await i.response.send_message("Necesitas Gestionar servidor.", ephemeral=True)
        cfg = get_cfg(i.guild.id)
        cfg["ai_enabled"] = activa
        cfg["ai_channel_id"] = canal.id if canal else None
        cfg["ai_response_mode"] = modo if modo in {"embed", "texto"} else "embed"
        if not activa:
            service.clear_guild(i.guild.id)
        save_cfg()
        invalidate(i.guild.id)
        e = make_embed(
            bot,
            "Configuración actualizada",
            f'**IA:** {"Activa" if activa else "Desactivada"}\n'
            f'**Canal:** {canal.mention if canal else "Todos los permitidos"}\n'
            f'**Modo de respuesta:** {"Texto normal" if cfg["ai_response_mode"] == "texto" else "Embed premium"}',
        )
        await i.response.send_message(embed=e, ephemeral=True, allowed_mentions=NO_MENTIONS, **auto_banner(e, i.guild, kind="ai", channel=i.channel))

    @group.command(name="proveedor", description="Elige el proveedor global de IA de NexusGuard")
    @app_commands.describe(proveedor="Proveedor de IA; predeterminado usa el configurado por el propietario")
    @app_commands.choices(proveedor=[app_commands.Choice(name=LABELS[n], value=n) for n in GLOBAL_CHOICES] + [app_commands.Choice(name="Predeterminado del bot", value="default")])
    async def provider(i: discord.Interaction, proveedor: str):
        from config import OWNER_IDS
        if i.user.id not in OWNER_IDS:
            return await i.response.send_message(embed=error_embed("Solo el propietario global de NexusGuard puede cambiar el proveedor."), ephemeral=True)
        await i.response.defer(ephemeral=True)
        try:
            result=await service.set_global_provider(bot,i.user.id,proveedor)
        except (ValueError,RuntimeError,PermissionError) as exc:
            return await i.followup.send(embed=error_embed(str(exc)),ephemeral=True)
        name=result['provider']
        e=make_embed(bot,"✦ Motor de IA global actualizado",
            f"### {LABELS[name]}\n" + ("Todos los servidores, Roleplay y revisión IA utilizan este proveedor. Sin fallback.\n" if service.enabled else "IA bloqueada para todos. Los intentos explícitos descuentan hasta 100 créditos personales.\n") +
            ("Guardado local; sincronización pendiente." if result['cloud_pending'] else
             "Guardado en Supabase." if result['cloud_enabled'] else "Guardado local."))
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=NO_MENTIONS,**auto_banner(e,i.guild,kind="ai",channel=i.channel))

    bot.tree.add_command(group)
    return mention
