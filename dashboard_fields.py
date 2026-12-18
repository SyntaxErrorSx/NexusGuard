"""Allowlisted settings actually consumed by the bot. No global actions."""
import string
from urllib.parse import urlsplit
SECTIONS = [
 ("logs","Centro de logs","Canales privados solo para administradores. Se registran eventos de canales públicos; no se guardan argumentos de comandos.",[
 ("audit_log_general","Logs generales","channel","Canal general de auditoría y moderación."),
 ("audit_log_general_format","Formato de logs generales","select","Embed o texto normal; conserva el GIF animado.", ['embed','text']),
 ("audit_log_edit","Mensajes editados","channel","Canal de registros de edición."),
 ("audit_log_edit_format","Formato de mensajes editados","select","Embed o texto normal; conserva el GIF animado.", ['embed','text']),
 ("audit_log_delete","Mensajes borrados","channel","Canal de registros de eliminación."),
 ("audit_log_delete_format","Formato de mensajes borrados","select","Embed o texto normal; conserva el GIF animado.", ['embed','text']),
 ("audit_log_voice","Movimientos de voz","channel","Entradas, salidas y cambios de canales de voz públicos."),
 ("audit_log_voice_format","Formato de movimientos de voz","select","Embed o texto normal; conserva el GIF animado.", ['embed','text']),
 ("audit_log_staff","Actividad de administradores","channel","Invocaciones de comandos y acciones oficiales de auditoría."),
 ("audit_log_staff_format","Formato de actividad administrativa","select","Embed o texto normal; conserva el GIF animado.", ['embed','text']),
 ("audit_log_content","Incluir texto público","bool","Opcional: registra texto anterior y posterior disponible. No se registran canales privados ni DM.")]),
 ('seguridad','Seguridad','Protege tu comunidad de amenazas.',[
 ('anti_alts','AntiAlts','bool','Detecta cuentas sospechosas.'),('anti_scam','AntiScam','bool','Detecta estafas y phishing mediante señales de texto, dominios y huellas de imágenes.'),('anti_everyone','Anti menciones','bool','Protege frente a menciones masivas.'),('anti_nick_spam','Anti nombres spam','bool','Detecta nombres abusivos.'),('anti_alts_review_ids','IDs sospechosos revisados por staff','ids','Si tienen menos de una hora de antigüedad, serán expulsados. No uses semejanzas de nombres como prueba.'),('anti_alts_confirmed_ids','IDs de evasión o raid confirmados por staff','ids','Solo IDs con pruebas revisadas. Si vuelven a entrar, AntiAlts los baneará y eliminará sus mensajes de las últimas 24 horas.'),('anti_scam_accion','Acción AntiScam','select','Sanción automática.', ['delete','warn','mute','kick','ban'])]),
 ('canal-trampa','Canal trampa','Canal dedicado: publicar un aviso y banear automáticamente a miembros no exentos que escriban.', [('trap_channel','Canal trampa','channel','Selecciona un canal dedicado. El bot publicará y fijará la advertencia; vacío desactiva la protección.'),('trap_mode','Formato del aviso','select','Texto o embed. El GIF del aviso se conserva en ambos formatos.',['embed','text']),('trap_dm_title','Título del aviso privado','optional_text','Opcional. El motivo real siempre se incluye.'),('trap_dm_body','Texto adicional de aviso privado','optional_text','Opcional. Hasta 1000 caracteres.'),('trap_dm_banner','Banner del aviso privado','url','URL HTTPS de imagen o GIF.'),('trap_dm_upload','Subir banner privado','upload','PNG, JPG o GIF hasta 256 KB.')]),
 ('antibots','AntiBots','Configura los bots autorizados y la protección de entrada.', [('anti_bots_externos','Protección AntiBots','bool','Interruptor general.'),('anti_bots_verified','Bots verificados por Discord','bool','Controla bots con insignia oficial.'),('anti_bots_unverified','Bots no verificados','bool','Controla bots sin insignia oficial.'),('anti_bots_action','Respuesta','select','Expulsar o registrar solamente.', ['kick','alert']),('anti_bots_allowlist','Bots permitidos','ids','ID de cada bot, uno por línea.'),('bot_join_channel','Canal de avisos de bots','channel','Registra nuevos bots en este servidor; sin seleccionar desactiva los avisos.')]),
 ('links','AntiLinks / AntiInvite','Los administradores y propietarios están exentos. Premium vinculado permite listas por servidor.', [('anti_links','AntiLinks','bool','Bloquea enlaces externos.'),('anti_invite','AntiInvite','bool','Bloquea invitaciones Discord.'),('link_mode','Modo de enlaces','select','all = bloquear todos; allow = permitir solo la lista; deny = bloquear solo la lista.', ['all','allow','deny']),('link_domains','Dominios','words','Dominios o URL, uno por línea.'),('invite_mode','Modo de invitaciones','select','all = bloquear todas; allow = permitir solo la lista; deny = bloquear solo la lista.', ['all','allow','deny']),('invite_codes','Códigos de invitación','words','Código exacto, uno por línea.')]),
 ('filtros','Automoderación','Mantén las conversaciones limpias.',[
 ('anti_massdm','Anti DM masivo','bool','Detecta ráfagas de mensajes enviados al propio bot. Discord no permite observar DM entre usuarios.'),('anti_zalgo','Anti Zalgo','bool','Filtra caracteres abusivos.'),('anti_mayusculas','Anti mayúsculas','bool','Detecta exceso de mayúsculas.'),('anti_repeticion','Anti repetición','bool','Detecta mensajes repetidos.'),('filtrar_palabras','Filtro de palabras','bool','Aplica las palabras bloqueadas del servidor.'),('palabras_prohibidas','Palabras bloqueadas','words','Una palabra por línea.')]),
 ('verificacion','Verificación','Controla la verificación de nuevos miembros.',[('captcha_method','Método de verificación','select','La actividad requiere habilitar Discord Activities y compilar su SDK. El código se conserva como respaldo.', ['code','both','activity']),('captcha','CAPTCHA','bool','Activa el sistema de verificación existente.'),('rol_verificacion','Nombre del rol de verificación','text','Nombre exacto del rol utilizado por el bot.'),('captcha_channel','Canal de verificación','channel','Canal dedicado donde llega la verificación.'),('captcha_length','Longitud del código','select','Número de caracteres.', ['4','6','8']),('captcha_pending_role','ID del rol no verificado','optional_id','Opcional. ID de un rol sin permisos de administración o moderación.'),('captcha_verified_role','ID del rol verificado','optional_id','Opcional. ID de un rol sin permisos de administración o moderación.')]),
 ('bienvenida','Bienvenida y despedida','Personaliza la llegada y salida de miembros.',[
 ('welcome_auto','Bienvenida automática','bool','Usa un canal público de bienvenida o general si no hay canal seleccionado.'),('welcome_title','Título de bienvenida','optional_text','Título del embed; admite emojis del servidor.'),('welcome_button_emoji','Emoji del botón','optional_text','Emoji Unicode o formato <:nombre:ID> / <a:nombre:ID> del servidor.'),('welcome_channel','Canal de bienvenida','channel','Selecciona un canal de texto.'),('welcome_message','Mensaje de bienvenida','textarea','Variables: {mencion}, {user}, {server}, {miembros}.'),('welcome_image_url','Banner de bienvenida / URL GIF','url','HTTPS. Para animación usa una URL directa .gif del CDN de Discord.'),('welcome_upload','Subir bienvenida','upload','PNG, JPG o GIF hasta 256 KB; al activar GIF experimental, sube aquí el GIF.'),('welcome_mode','Formato bienvenida','select','Texto o embed.', ['embed','text']),('welcome_gif_enabled','GIF experimental · Bienvenidas','bool','Requiere Nexus Eternity. Sube un GIF o usa una URL directa .gif; la tarjeta conserva avatar y textos sobre la animación.'),('welcome_button_channel','Botón de bienvenida · Canal de destino','channel','Canal al que lleva el botón. Sin seleccionar, no se muestra.'),('welcome_button_label','Texto del botón de bienvenida','optional_text','Hasta 80 caracteres. Vacío: Ir al canal.'),('goodbye_channel','Canal de despedida','channel','Selecciona un canal de texto.'),('goodbye_message','Mensaje de despedida','textarea','Variables: {user}, {server}.'),('goodbye_mode','Formato despedida','select','Texto o embed.', ['embed','text']),('goodbye_gif_enabled','GIF experimental · Despedidas','bool','Requiere Nexus Eternity. Sube un GIF o usa una URL directa .gif; la tarjeta conserva avatar y textos sobre la animación.'),('goodbye_image_url','Banner de despedida','url','Enlace HTTPS opcional.'),('goodbye_upload','Subir despedida','upload','PNG, JPG o GIF hasta 256 KB.'),('goodbye_button_channel','Botón de despedida · Canal de destino','channel','Canal al que lleva el botón. Sin seleccionar, no se muestra.'),('goodbye_button_label','Texto del botón de despedida','optional_text','Hasta 80 caracteres. Vacío: Ir al canal.')]),
 ('ia','Inteligencia artificial','Configura el asistente Nexus AI.',[
 ('ai_enabled','IA activa','bool','Permite conversar con acceso personal o comunitario.'),('ai_shared_enabled','Compartir IA con tu servidor','bool','Solo el propietario. Business, packs y planes compatibles vinculados; la cuota mensual se comparte y no se gastan créditos permanentes del propietario.'),('ai_shared_scope','Acceso comunitario','select','Todos los miembros o únicamente los roles autorizados.', ['all','roles']),('ai_shared_roles','Roles autorizados','ids','Selecciona uno o varios roles (Ctrl/Cmd para selección múltiple). Solo en modo roles.'),('ai_shared_daily','Consultas comunitarias por miembro y día','select','Reinicio a medianoche UTC; no modifica la cuota mensual.', ['1','5','10','20','30','50','100']),('ai_channel_id','Canal de IA','channel','Sin seleccionar permite todos los canales.'),('ai_response_mode','Formato de respuesta','select','Elige cómo responde.', ['texto','embed']),('ai_review_links','IA · Revisar enlaces','bool','Requiere cuota IA del propietario. Opt-in: analiza URLs sin abrirlas, usando el proveedor elegido. Solo canales públicos.'),('ai_review_media','IA · Revisar multimedia','bool','Requiere cuota IA del propietario. Opt-in: envía imágenes y fotogramas de vídeos pequeños al proveedor elegido si admite visión. Solo canales públicos. No sanciona.'),('ai_review_channel','Canal de alertas IA','channel','Canal de revisión del staff. Vacío: usa el registro general.')]),
 ('votes','Votos y reputación','Formato de avisos y ranking semanal.', [('votes_mode','Formato de votos','select','Embed o texto normal.', ['embed','text'])]),
 ('minigames','Minigames','Publica el panel o usa /comunidad jugar en el canal elegido. Motor local sin API y modo online opcional.', [('games_enabled','Minigames activos','bool','Activa los juegos para miembros.'),('games_channel','Canal de juegos','channel','Selecciona un canal de texto.'),('games_guess','Adivina el número','bool','Habilitar juego de números.'),('games_trivia','Trivia','bool','Habilitar preguntas.'),('games_akinator','Adivina el personaje','bool','Adivina personajes mediante preguntas.'),('games_akinator_engine','Motor de personajes','select','Local sin red u online opcional (requiere instalar akinator).',['local','online']),('games_rps','Piedra, papel o tijera','bool','Habilitar desafío.'),('games_wheel','Rueda arcade','bool','Puntos de partida, no de cartera.'),('games_dice','Dados arcade','bool','Dados sin apuestas.'),('games_competitive','Duelos competitivos','bool','Habilita /comunidad duelo en hilos públicos. Puntos de partida sin valor ni acceso a cartera.'),('games_poker','Póker de cinco cartas','bool','Habilita póker competitivo con manos privadas y cartas ilustradas.'),('games_count','Conteo infinito','bool','Empieza en 1; alterna jugadores. Un error reinicia a 0.'),('games_count_channel','Canal de conteo','channel','Canal exclusivo para números.' )])]
SECTIONS.append(('public-showcase','Comunidad en la web','El propietario y los miembros con Administrador o Gestionar servidor pueden autorizar que el nombre, icono y número de miembros aparezcan públicamente en la portada.',[('web_showcase_public','Mostrar mi comunidad en la portada','bool','Los servidores privados no aparecen sin tu permiso. Los servidores que ya están en Discovery aparecen por defecto; desactiva esta opción y guarda para ocultarlos.')]))
# Additive card settings; original message format and banner remain independent.
from nexus_member_cards import DEFAULTS as CARD_DEFAULTS, TEMPLATES as CARD_TEMPLATES, validate_card_text
from nexus_dm_welcome import DM_DEFAULTS
_dm_section=('bienvenida-dm','Bienvenida por DM','Envía un mensaje privado de bienvenida a cada nuevo miembro admitido. Los miembros deben permitir mensajes directos. Independiente de los canales y del CAPTCHA.',[
    ('dmwelcome_enabled','Activar bienvenida por DM','bool','Solo se envía a miembros humanos que pasan los controles de entrada.'),
    ('dmwelcome_mode','Modo del mensaje','select','Embed o texto normal.',['embed','text']),
    ('dmwelcome_title','Título del mensaje','optional_text','Vacío: título predeterminado. Variables: {user}, {server}, {mencion}, {miembros}.'),
    ('dmwelcome_message','Mensaje privado','textarea','Vacío: mensaje predeterminado. Variables: {user}, {server}, {mencion}, {miembros}.'),
    ('dmwelcome_color','Color del embed','color','Color de la barra lateral del embed.'),
    ('dmwelcome_image_url','Banner por URL','url','HTTPS. Para tarjetas PNG usa el CDN de Discord; para otros fondos sube el archivo.'),
    ('dmwelcome_upload','Subir banner privado','upload','PNG, JPG o GIF hasta 256 KB; tiene prioridad sobre la URL.')])
SECTIONS.insert(next(i for i,s in enumerate(SECTIONS) if s[0]=='bienvenida')+1,_dm_section)
for section in SECTIONS:
    if section[0] in ('bienvenida','bienvenida-dm'):
        for kind,label in ((('welcome','Bienvenida'),('goodbye','Despedida')) if section[0]=='bienvenida' else (('dmwelcome','Bienvenida por DM'),)):
            section[3].extend([
                (kind+'_card_template',label+' · Plantilla de imagen','select',('Original envía solo el banner (personalizado o de NexusGuard). ' if kind=='dmwelcome' else 'Original conserva el sistema anterior. ')+'Las otras opciones generan una tarjeta PNG con avatar y banner (primer fotograma de GIF).',list(CARD_TEMPLATES)),
                (kind+'_card_title',label+' · Título de la tarjeta','optional_text','Vacío: título automático. Variables: {user}, {server}, {miembros}.'),
                (kind+'_card_name',label+' · Nombre en la tarjeta','optional_text','Usa {user} para el nombre real del miembro.'),
                (kind+'_card_subtitle',label+' · Texto inferior','optional_text','Hasta 180 caracteres. Variables: {user}, {server}, {miembros}.'),
                (kind+'_card_accent',label+' · Color del título','color','Color de acento de la tarjeta.'),
                (kind+'_card_name_color',label+' · Color del nombre','color','Color del nombre del miembro.'),
                (kind+'_card_text_color',label+' · Color del texto inferior','color','Color del mensaje inferior.')])
            section[3].append((kind+'_card_badge',label+' · Insignia','bool','NUEVO / DE REGRESO según el historial observado.' if kind!='goodbye' else 'BYE en la primera salida observada; ¿DE NUEVO? desde la segunda.'))
SECTIONS.append(('memes','Memes','Meme Center · Escribe meme en el canal elegido para recibir un meme. Fuentes públicas, sin claves API. Contenido marcado NSFW o spoiler se descarta.',[
    ('memes_enabled','Activar Meme Center','bool','Activa las respuestas automáticas en el canal seleccionado.'),
    ('memes_channel','Canal de memes','channel','Elige el canal donde se aceptan las palabras meme y memes.'),
    ('memes_category','Categoría','select','mix = variedad; wholesome = humor positivo; animals = animales; gaming = videojuegos.',['mix','wholesome','animals','gaming','tech','cats']),
    ('memes_recommendations','Recomendar páginas','bool','Responde a frases como páginas para memes o dónde encontrar memes.')]))
from nexus_community_plus import DEFAULTS as COMMUNITY_DEFAULTS
for s in SECTIONS:
    if s[0]=='memes':s[3].append(('memes_mode','Formato de memes','select','Respuesta en embed o texto.',['embed','text']))
SECTIONS.extend([
 ('freegames','Juegos gratis y rebajas','Ofertas de Epic, GamerPower y CheapShark. Consulta cada 10 minutos; los precios de referencia en USD pueden variar por región.',[
 ('freegames_enabled','Activar avisos','bool','Disponible sin Premium.'),('freegames_channel','Canal de ofertas','channel','Canal de anuncios.'),('freegames_role','ID de rol a mencionar','optional_id','Opcional; no admite @everyone.'),('freegames_stores','Tiendas','select','Todas o una tienda.',['all','epic','steam','gog','itch.io','ubisoft','origin','ea'])]),
 ('achievements','Logros y experiencia','Logros por mensajes, respuestas, ediciones y reacciones. Requiere Niveles y XP activo. El progreso se conserva al desactivar.',[
 ('achievements_enabled','Activar logros','bool','Entrega XP adicional una vez por hito.'),('achievements_messages','Logros por enviar mensajes','bool','25, 100 y 500 mensajes válidos: +10, +25 y +50 XP. Sin espera adicional; no cuentan duplicados ni spam bloqueado.'),('achievements_replies','Logros por responder','bool','5, 25 y 100 mensajes distintos de otros miembros: +10, +20 y +40 XP. Sin espera adicional.'),('achievements_edits','Logros por editar','bool','5, 20 y 50 mensajes propios distintos: +5, +10 y +20 XP. Intervalo de 60 segundos.'),('achievements_reactions','Logros por reaccionar','bool','5, 25 y 100 mensajes distintos: +10, +20 y +40 XP.'),('achievements_allow_channels','Canales permitidos para logros','ids','Busca y marca canales. Vacío: canales públicos válidos de XP. Una selección explícita permite también canales con acceso por rol; se respetan las exclusiones de XP.'),('achievements_ignore_channels','Canales excluidos de logros','ids','Busca y marca canales. Las exclusiones de logros y XP siempre tienen prioridad.'),('achievements_channel','Canal de notificaciones de logros','channel','Solo recibe avisos; no limita el progreso. Vacío: canal de actividad. Si el canal elegido falla, el aviso queda pendiente.'),('achievements_mode','Formato','select','Tarjeta personalizada en ambos modos.',['embed','text']),('achievements_banner','Banner GIF o PNG por URL','url','Opcional. HTTPS.'),('achievements_upload','Subir banner','upload','Opcional, hasta 256 KB.')]),
 ('boost-notices','Boosts','Agradecimientos públicos por nuevas activaciones de boost.',[
 ('boost_notice_enabled','Activar avisos de boost','bool','Menciona al miembro que impulsa el servidor.'),('boost_notice_channel','Canal de boosts','channel','Elige el canal de agradecimientos.')]),
 ('afk-notices','AFK','Elige el destino y formato de los avisos. Se conservan las preferencias personales.',[
 ('afk_destination','Destino de avisos','select','Servidor por defecto o mensaje privado.',['server','dm']),('afk_mode','Formato','select','Texto o embed.',['text','embed'])]),
 ('roleplay','IA Roleplay','Premium vinculado al servidor y un crédito IA personal por respuesta. Tres canales independientes.',[
 ('roleplay_enabled','Activar Roleplay','bool','Solo servidores con Premium vinculado.')]+[f for n in range(1,4) for f in [(f'roleplay_channel_{n}',f'Canal Roleplay {n}','channel','Opcional; no repetir canal.'),(f'roleplay_prompt_{n}',f'Prompt Roleplay {n}','optional_text','Describe el personaje y el escenario (máximo 1000 caracteres).')]])
])
for section in SECTIONS:
    if section[0]=='verificacion':section[3].append(('captcha_display_mode','Formato de verificación por código','select','Aplica a avisos, códigos privados y respuestas de verificación.',['embed','text']))
SECTIONS.extend([
 ('invite-notices','Invitaciones de miembros','Avisa quién invitó a cada nuevo miembro cuando Discord permite identificarlo. Requiere Gestionar servidor.',[
 ('invite_notice_enabled','Activar avisos de invitaciones','bool','No se atribuyen invitaciones ambiguas o desconocidas.'),
 ('invite_notice_channel','Canal de avisos','channel','Canal donde se publica la llegada.'),
 ('invite_notice_message','Mensaje personalizado','textarea','Variables: {inviter}, {member}, {server}, {uses}. No se permiten menciones masivas.')]),
 ('selfroles','Panel de autoroles','Publica botones de roles o permite pedirlos con Nexx. Solo roles sin permisos ni accesos especiales. El propietario puede autorizar roles también con Nexx poner rol NOMBRE.',[
 ('selfroles_enabled','Activar autoroles','bool','Permite añadir y quitar los roles autorizados.'),
 ('selfroles_channel','Canal del panel','channel','Selecciona dónde publicar el panel de botones.'),
 ('selfroles_ids','Roles autorizados','ids','Busca y marca hasta 25 roles seguros.'),
 ('selfroles_custom_buttons','Personalizar botones (Premium de servidor)','bool','Usa etiquetas y emojis personalizados. Los stickers no son compatibles con botones de Discord.'),
 ('selfroles_button_style','Diseño de botones','textarea','Edita el nombre y emoji de cada botón. Requiere Premium de servidor.'),
 ('selfroles_use_stickers','Usar stickers del servidor (Premium)','bool','Muestra un sticker PNG/APNG/GIF como miniatura compacta. Los botones usan emojis.'),
 ('selfroles_sticker_ids','Stickers del panel','ids','Selecciona hasta 3 stickers; se usa el primero compatible como miniatura.'),
 ('selfroles_title','Título del panel','optional_text','Hasta 100 caracteres.'),
 ('selfroles_description','Descripción del panel','optional_text','Hasta 1000 caracteres.')])])
FIELDS={f[0]:f for s in SECTIONS for f in s[3]}

def validate_patch(data):
    if not isinstance(data,dict) or not data or not set(data)<=set(FIELDS): raise ValueError('Configuración inválida o campo no permitido.')
    out={}
    for k,v in data.items():
        f=FIELDS[k]; kind=f[2]
        if kind=='bool' and type(v) is bool: pass
        elif kind=='number' and type(v) is int and 0<=v<=100: pass
        elif kind=='select' and v in f[4]: pass
        elif kind=='channel' and (v is None or isinstance(v,str) and v.isascii() and v.isdigit() and 15<=len(v)<=22): v=int(v) if v else None
        elif kind=='ids' and isinstance(v,list) and len(v)<=200 and all(isinstance(w,str) and w.isascii() and w.isdigit() and 15<=len(w)<=22 for w in v): v=list(dict.fromkeys(v))
        elif k in {'link_domains','invite_codes'} and isinstance(v,list) and len(v)<=100 and all(isinstance(w,str) and 0<len(w.strip())<=500 for w in v):
            from nexus_v12 import domain,invite_code
            fn=domain if k=='link_domains' else invite_code
            v=list(dict.fromkeys(fn(w) for w in v))
        elif kind=='words' and isinstance(v,list) and len(v)<=200 and all(isinstance(w,str) and 0<len(w.strip())<=80 for w in v): v=list(dict.fromkeys(w.strip().lower() for w in v))
        elif kind=='url' and isinstance(v,str) and len(v)<=500:
            if v:
                p=urlsplit(v)
                if p.scheme!='https' or not p.hostname or p.username or p.password: raise ValueError('El banner debe usar una URL HTTPS válida.')
            else: v=None
        elif kind=='upload' and isinstance(v,str):
            if v:
                from nexus_embed_studio import validate_upload
                validate_upload(v)
        elif kind=='optional_id' and isinstance(v,str) and (not v or v.isascii() and v.isdigit() and 15<=len(v)<=22): pass
        elif k=='invite_notice_message':
            from nexus_invite_roles import validate_invite_template
            v=validate_invite_template(v)
        elif k=='selfroles_button_style':
            if not isinstance(v,str) or len(v)>5500 or len(v.splitlines())>25:raise ValueError('Máximo 25 diseños de botones.')
            v=v.strip()
        elif k=='selfroles_title' and isinstance(v,str) and len(v)<=100: v=v.strip()
        elif k in ('dmwelcome_title','dmwelcome_message'):
            from nexus_dm_welcome import validate_message
            v=validate_message(k,v)
        elif k in CARD_DEFAULTS and kind=='optional_text': v=validate_card_text(k,v)
        elif kind=='color' and isinstance(v,str) and __import__('re').fullmatch(r'#[0-9a-fA-F]{6}',v): v=v.upper()
        elif kind=='optional_text' and isinstance(v,str) and len(v)<=(80 if k in {'welcome_button_label','goodbye_button_label','welcome_button_emoji'} else 100 if k in {'trap_dm_title','welcome_title'} else 1000):
            if k in {'welcome_button_label','goodbye_button_label'} and any(ord(ch)<32 or ord(ch)==127 for ch in v): raise ValueError('El texto del botón debe estar en una sola línea.')
            v=v.strip()
        elif kind=='text' and isinstance(v,str) and 0<len(v.strip())<=100: v=v.strip()
        elif kind=='textarea' and isinstance(v,str) and 0<len(v)<=1500:
            allowed={'user','server'}|({'mencion','miembros'} if k=='welcome_message' else set())
            for _,field,spec,conv in string.Formatter().parse(v):
                if field is not None and (field not in allowed or spec or conv): raise ValueError('Variable de mensaje no admitida.')
        else: raise ValueError('Valor no válido para '+f[1])
        if k=='selfroles_sticker_ids' and len(v)>3:raise ValueError('Máximo 3 stickers.')
        if k=='selfroles_ids' and len(v)>25:raise ValueError('Máximo 25 autoroles.')
        if k=='selfroles_title' and len(v)>100:raise ValueError('Título demasiado largo.')
        out[k]=v
    return out
