# NexusGuard — Command Center

**Nexus Studios · Documentación oficial del proyecto**  
Catálogo de comandos slash y herramientas del centro de control.

[Dashboard](https://crimsonguard.onrender.com/dashboard) · [Sitio web](https://crimsonguard.onrender.com/) · [Licencia](LICENSE.md)

> **Tu comunidad. Tu identidad. Tu centro de control.**

## 01 · Antes de empezar

- Escribe `/` en Discord, selecciona NexusGuard y el comando correspondiente. Los nombres agrupados se escriben tal como aparecen en las tablas.
- El acceso al dashboard requiere iniciar sesión con Discord y seleccionar una comunidad autorizada. Los cambios dependen de los permisos del usuario, los permisos del bot, la jerarquía de roles y los módulos habilitados.
- **Owner global** = propietario autorizado de NexusGuard, no cualquier propietario de servidor. Estos comandos se excluyen del esquema público y se reservan a servidores privados autorizados. **Propietario del servidor** = dueño de la comunidad de Discord.
- `—` indica que no hay opciones declaradas. Las opciones entre corchetes son opcionales; Discord puede mostrar sus nombres o elecciones en la interfaz. Los alias de prefijo no son comandos slash adicionales.
- **Web** identifica un slash que abre el dashboard en vez de ejecutar directamente la configuración. **Premium** identifica requisitos explícitos del código; el resto no implica acceso universal ni ausencia de cuotas.
- Catálogo obtenido mediante revisión estática del código de `crimsonguard-main(8).zip`, incluidos los comandos híbridos y los módulos instalados por `bot.py`. No representa una consulta en vivo a Discord. La sincronización, mantenimiento y disponibilidad de servicios externos pueden afectar los comandos visibles.

## 02 · Catálogo slash

**245 rutas de comando identificadas** (incluidas las reservadas al owner y las que redirigen a la web).

### Centro de ayuda y acceso

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/ayuda` | Muestra los comandos disponibles en NEXUS GUARD | — | Según permisos y configuración |
| `/centro` | Explora todos los comandos slash de NexusGuard | — | Según permisos y configuración |
| `/customise` | Personaliza el bot para tu servidor (solo owners) | `[subcomando]`, `[args]` | Según permisos y configuración |
| `/dashboard` | Abre el centro de control web de NexusGuard | — | Web |
| `/embed` | Diseña y publica un embed con vista previa privada | — | Gestionar mensajes |
| `/estado` | Panel privado de protección del servidor | — | Según permisos y configuración |
| `/idioma` | Configura o consulta el idioma. | `[idioma]` | Según permisos y configuración |
| `/invite` | Muestra el enlace para invitar a NEXUS GUARD, con formato configurable por servidor. | — | Según permisos y configuración |
| `/ping` | Muestra la latencia del bot | — | Según permisos y configuración |
| `/setinvite` | Configura el estilo del comando /invite en este servidor | `[estilo]`, `[banner]`, `[url]` | Según permisos y configuración |
| `/staffpanel` | Centro privado de operaciones de moderación | — | Gestionar servidor |
| `/vercomandospremium` | Explora tus comandos y beneficios Premium | — | Según permisos y configuración |
| `/vercomandosusers` | Explora el catálogo público de NexusGuard | — | Según permisos y configuración |

### Moderación y acciones de seguridad

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/ban` | Banea a un usuario del servidor | `miembro`, `[razon]` | Según permisos y configuración |
| `/bans` | Consulta los usuarios baneados. | — | Según permisos y configuración |
| `/clearwarns` | Borra todas las advertencias de un usuario | `miembro` | Según permisos y configuración |
| `/emergency` | Controla el modo de emergencia. | `[estado]` | Según permisos y configuración |
| `/exportarsanciones` | Exporta historial de sanciones a un archivo | `[miembro]` | Según permisos y configuración |
| `/kick` | Expulsa a un usuario del servidor | `miembro`, `[razon]` | Según permisos y configuración |
| `/lockall` | Bloquea canales del servidor. | — | Según permisos y configuración |
| `/mute` | Silencia a un miembro. | `miembro`, `[duracion]`, `[razon]` | Según permisos y configuración |
| `/nick` | Cambia o resetea el nick de un usuario | `miembro`, `[nuevo]` | Según permisos y configuración |
| `/purge` | Elimina una cantidad de mensajes. | `cantidad` | Según permisos y configuración |
| `/report` | Abre o envía un reporte de usuario. | `usuario`, `razon` | Según permisos y configuración |
| `/role` | Gestiona un rol de un miembro. | `accion`, `miembro`, `rol_nombre` | Según permisos y configuración |
| `/say` | Publica un mensaje independiente como NexusGuard | `mensaje` | Según permisos y configuración |
| `/timeout` | Aplica timeout a un usuario | `miembro`, `[minutos]`, `[razon]` | Según permisos y configuración |
| `/unban` | Desbanea a un usuario por nombre o ID | `usuario` | Según permisos y configuración |
| `/unlockall` | Desbloquea canales del servidor. | — | Según permisos y configuración |
| `/unmute` | Retira el silencio de un miembro. | `miembro` | Según permisos y configuración |
| `/untimeout` | Remueve el timeout de un usuario | `miembro` | Según permisos y configuración |
| `/unwarn` | Elimina una advertencia. | `miembro`, `[numero]` | Según permisos y configuración |
| `/warn` | Advierte a un usuario | `miembro`, `[razon]` | Según permisos y configuración |
| `/warns` | Ver advertencias de un usuario | `miembro` | Según permisos y configuración |

### Comunidad y herramientas

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/afk` | Activa tu estado ausente en este servidor | `[motivo]` | Según permisos y configuración |
| `/alianzas` | Muestra las alianzas activas del servidor | — | Según permisos y configuración |
| `/anuncio` | Abre la creación de un anuncio del servidor. | — | Según permisos y configuración |
| `/apelar` | Abre formulario de apelación | — | Según permisos y configuración |
| `/downvote` | Dar -1 de reputación a un usuario (puedes cambiar tu voto cada 1 hora) | `miembro` | Según permisos y configuración |
| `/endpoll` | Finaliza una encuesta por ID de mensaje. | `message_id` | Según permisos y configuración |
| `/faq` | Consulta preguntas frecuentes. | `[tag]` | Según permisos y configuración |
| `/freegames_now` | Consulta juegos gratuitos activos | — | Según permisos y configuración |
| `/giveaway` | Crea un sorteo con duración y ganadores. | `tiempo`, `ganadores`, `premio` | Según permisos y configuración |
| `/memes` | Recibe un meme o descubre páginas de memes | `[categoria]` | Según permisos y configuración |
| `/poll` | Crea una encuesta. | `pregunta`, `opciones` | Según permisos y configuración |
| `/removealianza` | Elimina una alianza | `nombre_o_id` | Servidor vinculado, nivel Ascendant o superior |
| `/setalianza` | Agrega una alianza con otro servidor | `server_id`, `nombre`, `[descripcion]`, `[invitacion]` | Servidor vinculado, nivel Ascendant o superior |
| `/setanuncios` | 📢 Configura el canal donde se enviarán los anuncios. | `[canal]` | Según permisos y configuración |
| `/sugerir` | Envía una sugerencia al canal de sugerencias | `texto` | Según permisos y configuración |
| `/ticket` | Abre el centro web de tickets. | `[motivo]` | Web |
| `/ticket_close` | Cierra un ticket. | — | Según permisos y configuración |
| `/ultimoanuncio` | 📢 Muestra el último anuncio enviado en el servidor | — | Según permisos y configuración |
| `/upvote` | Dar +1 de reputación a un usuario (puedes cambiar tu voto cada 1 hora) | `miembro` | Según permisos y configuración |
| `/votesemanal` | Ranking de votos de los últimos siete días en este servidor | — | Según permisos y configuración |

### Perfil, información y utilidades

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/avatar` | Muestra el avatar de un usuario | `[miembro]` | Según permisos y configuración |
| `/calc` | Calcula una expresión aritmética. | `expresion` | Según permisos y configuración |
| `/nivel` | Consulta tu nivel y tarjeta de experiencia | `[miembro]` | Según permisos y configuración |
| `/nivelset` | Establece el nivel de un miembro (solo propietario del servidor) | `miembro`, `nivel` | Propietario del servidor |
| `/profile` | Muestra el perfil completo de un usuario | `[miembro]` | Según permisos y configuración |
| `/remindme` | Programa un recordatorio. | `tiempo`, `mensaje` | Según permisos y configuración |
| `/servericon` | Muestra el icono del servidor | — | Según permisos y configuración |
| `/serverinfo` | Consulta información del servidor. | — | Según permisos y configuración |
| `/setdesc` | Establece tu descripción de perfil. | `descripcion` | Según permisos y configuración |
| `/time` | Muestra la hora actual en UTC | — | Según permisos y configuración |
| `/top` | Muestra el ranking de niveles del servidor | `[pagina]` | Según permisos y configuración |
| `/weather` | Consulta el clima de una ubicación. | `ciudad` | Según permisos y configuración |

### Economía local

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/8ball` | Responde una pregunta con una respuesta aleatoria. | `pregunta` | Según permisos y configuración |
| `/coins` | Consulta el saldo de monedas de la economía local. | `[miembro]` | Según permisos y configuración |
| `/daily` | Reclama monedas diarias de la economía local. | — | Según permisos y configuración |
| `/rob` | Juego de economía para intentar robar monedas virtuales. | `miembro` | Según permisos y configuración |
| `/work` | Trabaja para ganar monedas de la economía local. | — | Según permisos y configuración |

### Reproductor musical

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/clearqueue` | Vacía las canciones pendientes | — | Según permisos y configuración |
| `/join` | Conecta NexusGuard al canal de voz | — | Según permisos y configuración |
| `/leave` | Desconecta el reproductor | — | Según permisos y configuración |
| `/loop` | Activa o desactiva la repetición de canción | — | Según permisos y configuración |
| `/loopqueue` | Activa o desactiva la repetición de la cola | — | Aegis |
| `/nowplaying` | Muestra la canción actual y sus controles | — | Según permisos y configuración |
| `/pause` | Pausa la canción actual | — | Según permisos y configuración |
| `/play` | Reproduce música de YouTube por nombre o enlace | `query` | Según permisos y configuración |
| `/queue` | Muestra la cola musical | — | Según permisos y configuración |
| `/remove` | Retira una canción de la cola por posición | `posicion` | Según permisos y configuración |
| `/resume` | Reanuda una canción pausada | — | Según permisos y configuración |
| `/shuffle` | Mezcla la cola de canciones | — | Aegis |
| `/skip` | Salta la canción actual | — | Según permisos y configuración |
| `/stop` | Detiene la música y limpia la cola | — | Según permisos y configuración |
| `/volume` | Consulta o ajusta el volumen del reproductor | `[volumen]` | Según permisos y configuración |

### Seguridad · /seguridad

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/seguridad allowbot` | Abre el panel de bots permitidos. | `bot_id` | Web; Configuración / staff autorizado |
| `/seguridad antialts` | Controla la detección de cuentas alternativas. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antialts_accion` | Configura la respuesta de AntiAlts. | `accion` | Configuración / staff autorizado |
| `/seguridad antialts_historial` | Muestra el historial de alts detectados en esta sesión. | — | Configuración / staff autorizado |
| `/seguridad antialts_umbral` | Configura el umbral de AntiAlts. | `umbral` | Configuración / staff autorizado |
| `/seguridad antibots` | Abre la configuración web de AntiBots. | `[estado]` | Web; Configuración / staff autorizado |
| `/seguridad antibots_allow` | Abre la gestión web de bots autorizados. | `bot_id` | Web; Configuración / staff autorizado |
| `/seguridad antibots_deny` | Abre la gestión web de bots bloqueados. | `bot_id` | Web; Configuración / staff autorizado |
| `/seguridad antibots_kick` | Expulsa manualmente un bot externo del servidor. | `bot_id` | Configuración / staff autorizado |
| `/seguridad antibots_list` | Abre la gestión web de la lista de bots. | — | Web; Configuración / staff autorizado |
| `/seguridad antieveryone` | Controla el filtro de menciones masivas. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antiinvite` | Abre la configuración web de invitaciones. | `[estado]` | Web; Configuración / staff autorizado |
| `/seguridad antimassdm` | Controla la protección contra DM masivos al bot. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antimayusculas` | Controla el filtro de mayúsculas. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antinick` | Controla el filtro de nombres abusivos. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antiraid` | Activa, desactiva o consulta el bloqueo manual AntiRaid. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antirepeticion` | Controla el filtro de mensajes repetidos. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antiscam` | Controla el filtro de estafas. | `[estado]` | Configuración / staff autorizado |
| `/seguridad antiscam_accion` | Configura la acción del Anti-Scam: delete \| warn \| mute \| kick \| ban | `accion` | Configuración / staff autorizado |
| `/seguridad antiscam_test` | Prueba el detector de scam con un texto personalizado. | `texto` | Configuración / staff autorizado |
| `/seguridad antivpn` | Controla la detección de VPN/Proxy. Uso: /seguridad antivpn on/off/status | `[estado]` | Configuración / staff autorizado |
| `/seguridad antizalgo` | Controla el filtro de texto Zalgo. | `[estado]` | Configuración / staff autorizado |
| `/seguridad blacklist_toggle` | Controla la aplicación de la lista negra. | `estado` | Configuración / staff autorizado |
| `/seguridad denybot` | Abre la configuración web de bots bloqueados. | `bot_id` | Web; Configuración / staff autorizado |
| `/seguridad listbots` | Abre la gestión web de bots. | — | Web; Configuración / staff autorizado |

### Filtros · /filtros

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/filtros antilinks` | Abre la configuración web de AntiLinks. | `[modo]` | Web; Configuración / staff autorizado |
| `/filtros antilinks_add` | Abre la gestión web de dominios. | `dominio` | Web; Configuración / staff autorizado |
| `/filtros antilinks_list` | Abre la lista de dominios en la web. | — | Web; Configuración / staff autorizado |
| `/filtros antilinks_remove` | Abre la gestión web de dominios. | `dominio` | Web; Configuración / staff autorizado |
| `/filtros antipalabras` | Controla el filtro de palabras. | `[estado]` | Configuración / staff autorizado |
| `/filtros antipalabras_add` | Agrega una palabra al filtro. | `palabra` | Configuración / staff autorizado |
| `/filtros antipalabras_list` | Lista las palabras del filtro. | — | Configuración / staff autorizado |
| `/filtros antipalabras_remove` | Elimina una palabra del filtro. | `palabra` | Configuración / staff autorizado |
| `/filtros antiphishing` | Configura la protección unificada de estafas y phishing | `[estado]` | Configuración / staff autorizado |
| `/filtros captcha` | Controla la verificación CAPTCHA. | `[estado]` | Configuración / staff autorizado |
| `/filtros fix_captcha` | Intenta arreglar problemas comunes del captcha | — | Configuración / staff autorizado |
| `/filtros fix_captcha_role` | Intenta arreglar el orden del rol de captcha | — | Configuración / staff autorizado |
| `/filtros setrolverificacion` | Configura el rol que se asigna al pasar el captcha. | `[nombre_rol]` | Configuración / staff autorizado |
| `/filtros test_captcha` | Diagnostica el sistema de captcha | `[miembro]` | Configuración / staff autorizado |
| `/filtros whitelist` | Gestiona la whitelist de usuarios exentos de protecciones. | `accion`, `[miembro]` | Configuración / staff autorizado |

### Ajustes · /ajustes

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/ajustes backup` | Administra las copias de seguridad mediante una acción. | `accion` | Según permisos y configuración |
| `/ajustes check_logs` | Comprueba la configuración de los logs. | — | Según permisos y configuración |
| `/ajustes dasboard` | Acceso alternativo al dashboard web | — | Web |
| `/ajustes logstatus` | Consulta el estado del canal de logs. | — | Según permisos y configuración |
| `/ajustes restaurar_snapshot` | Restaura una instantánea por su número. | `numero` | Según permisos y configuración |
| `/ajustes setgoodbye` | Configura el canal y mensaje de despedida | `[canal]`, `[mensaje]` | Según permisos y configuración |
| `/ajustes setlog` | Configura el canal de logs. | `[canal]` | Según permisos y configuración |
| `/ajustes setticket` | Abre el centro web para configurar tickets. | `opcion`, `[valor]` | Web |
| `/ajustes setwelcome` | Configura el canal y mensaje de bienvenida. /ajustes setwelcome #canal [mensaje] | `[canal]`, `[mensaje]` | Según permisos y configuración |
| `/ajustes setwelcomeimg` | Configura una imagen de fondo para el embed de bienvenida | `[url]` | Según permisos y configuración |
| `/ajustes snapshots` | Lista las instantáneas disponibles. | — | Según permisos y configuración |
| `/ajustes test_welcome` | Prueba manualmente el sistema de bienvenida | — | Según permisos y configuración |
| `/ajustes unsetlog` | Desactiva el canal de logs configurado. | — | Según permisos y configuración |

### Comunidad · /comunidad

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/comunidad addtrust` | Ajusta los puntos de confianza de un miembro. | `miembro`, `puntos` | Según permisos y configuración |
| `/comunidad afk` | Activa un estado AFK para este servidor | `[motivo]` | Según permisos y configuración |
| `/comunidad aprobar` | Aprueba una apelación por ID. | `apelacion_id` | Según permisos y configuración |
| `/comunidad aprobar_sug` | Aprobar una sugerencia | `sugerencia_id` | Según permisos y configuración |
| `/comunidad automessage` | Configura un mensaje automático periódico. | `intervalo`, `mensaje` | Según permisos y configuración |
| `/comunidad autoroles` | Abre la configuración de paneles de autoroles | — | Web |
| `/comunidad cumpleanos` | Registra tu cumpleaños en este servidor (MM-DD) | `fecha` | Según permisos y configuración |
| `/comunidad denegar` | Deniega una apelación por ID. | `apelacion_id`, `[razon]` | Según permisos y configuración |
| `/comunidad denegar_sug` | Denegar una sugerencia | `sugerencia_id`, `[razon]` | Según permisos y configuración |
| `/comunidad faq_add` | Añade una entrada de preguntas frecuentes. | `tag`, `titulo`, `descripcion` | Según permisos y configuración |
| `/comunidad faq_remove` | Elimina una entrada de preguntas frecuentes. | `tag` | Según permisos y configuración |
| `/comunidad formulario` | Responde un formulario del servidor | `nombre` | Según permisos y configuración |
| `/comunidad jugar` | Juega minigames de NexusGuard en el canal configurado | `juego` | Canal y juego habilitados |
| `/comunidad personalizado` | Ejecuta un comando personalizado de este servidor | `nombre`, `[argumentos]` | Según permisos y configuración |
| `/comunidad reportes` | Consulta reportes. | — | Según permisos y configuración |
| `/comunidad resetvotos` | Resetea TODOS los votos de un usuario (solo owners) | `miembro` | Según permisos y configuración |
| `/comunidad resolver` | Marca un reporte como resuelto. | `reporte_id` | Según permisos y configuración |
| `/comunidad stopautomessage` | Detiene los mensajes automáticos. | — | Según permisos y configuración |
| `/comunidad sugerencias` | Ver sugerencias por estado: pending, approved, denied | `[estado]` | Según permisos y configuración |

### Información · /informacion

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/informacion banner` | Muestra el banner de un usuario (si tiene) | `[miembro]` | Sovereign |
| `/informacion channelinfo` | Muestra información del canal | `[canal]` | Según permisos y configuración |
| `/informacion comandos_embed` | Muestra un embed con botones de comandos (alternativa visual) | — | Según permisos y configuración |
| `/informacion comandos_menu` | Muestra un menú desplegable con todos los comandos de moderación | — | Según permisos y configuración |
| `/informacion emojis` | Vista previa de los emojis automáticos de NexusGuard | — | Según permisos y configuración |
| `/informacion integraciones buscar` | Busca contenido público en una plataforma | `plataforma`, `consulta` | Según permisos y configuración |
| `/informacion list` | Muestra la lista de miembros del servidor. | — | Según permisos y configuración |
| `/informacion listban` | Muestra la lista de usuarios baneados del servidor. | — | Según permisos y configuración |
| `/informacion membercount` | Muestra el conteo de miembros | — | Según permisos y configuración |
| `/informacion roles` | Muestra todos los roles del servidor | — | Según permisos y configuración |
| `/informacion rolinfo` | Muestra información de un rol | `[rol]` | Según permisos y configuración |
| `/informacion serverbanner` | Muestra el banner del servidor (si tiene) | — | Sovereign |
| `/informacion settitle` | (Solo owners) Asigna un título personalizado a un usuario. | `miembro`, `titulo` | Según permisos y configuración |
| `/informacion votostatus` | Ver tu historial de votos hacia otros usuarios | `[miembro]` | Según permisos y configuración |

### Defensa, registros y redes · /bot

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/bot antinuke` | Activar, desactivar o consultar AntiNuke independiente | `[estado]` | Configuración / staff autorizado |
| `/bot antinuke-premium` | AntiNuke avanzado: umbral, ventana y respuesta | `[estado]`, `[acciones]`, `[segundos]`, `[respuesta]` | Premium vinculado; Configuración / staff autorizado |
| `/bot antiraid-auto` | Activa o desactiva la detección automática de entradas masivas | `[estado]` | Configuración / staff autorizado |
| `/bot antiraid-premium` | AntiRaid avanzado: umbral, ventana y límite de canales | `[estado]`, `[entradas]`, `[segundos]`, `[canales]` | Premium vinculado; Configuración / staff autorizado |
| `/bot backup-seguro` | Exporta canales, roles y permisos del servidor (Premium) | — | Servidor vinculado, nivel Ascendant o superior; propietario; Configuración / staff autorizado |
| `/bot canal-trampa` | Configura el canal trampa; omite el canal para desactivar | `[canal]`, `[confirmar]` | Configuración / staff autorizado |
| `/bot directos` | Configura notificaciones de Twitch y Kick en la web | — | Web; Configuración / staff autorizado |
| `/bot logs` | Configura canales de auditoría; omite canal para desactivar | `tipo`, `[canal]`, `[contenido]` | Configuración / staff autorizado |
| `/bot logs-estado` | Consulta los canales de auditoría configurados | — | Configuración / staff autorizado |
| `/bot social` | Configura notificaciones de YouTube, Instagram y TikTok en la web | — | Web; Configuración / staff autorizado |
| `/bot unido-en` | Configura el canal y formato de avisos cuando entra otro bot; permite Embed, Texto o heredar el formato predeterminado de Owner Studio. El GIF se conserva en ambos formatos. | `[canal]`, `[formato]` | Configuración / staff autorizado |

### Nexus AI · /ia

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/ia configurar` | Activa la IA, restringe su canal y elige el estilo de respuesta | `activa`, `[canal]`, `[modo]` | Gestionar servidor |
| `/ia estado` | Consulta el proveedor y la configuración de IA | — | Según permisos y configuración |
| `/ia limpiar` | Olvida tu contexto temporal en este canal | — | IA habilitada / cuota cuando corresponda |
| `/ia preguntar` | Conversa con la IA de NexusGuard | `pregunta` | IA habilitada / cuota cuando corresponda |

### Nexus Connect · /integraciones

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/integraciones discord` | Consulta información pública en discord | `consulta` | Según permisos y configuración |
| `/integraciones github` | Consulta información pública en github | `consulta` | Según permisos y configuración |
| `/integraciones instagram` | Consulta información pública en instagram | `consulta` | Según permisos y configuración |
| `/integraciones minecraft` | Consulta información pública en minecraft | `consulta` | Según permisos y configuración |
| `/integraciones roblox` | Consulta información pública en roblox | `consulta` | Según permisos y configuración |
| `/integraciones spotify` | Consulta información pública en spotify | `consulta` | Según permisos y configuración |
| `/integraciones tiktok` | Consulta información pública en tiktok | `consulta` | Según permisos y configuración |
| `/integraciones youtube` | Consulta información pública en youtube | `consulta` | Según permisos y configuración |

### Webs · /webs

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/webs agregar` | Permite al staff agregar una web del servidor | `nombre`, `url` | Gestionar servidor |
| `/webs eliminar` | Quita una web personalizada por nombre | `nombre` | Gestionar servidor |
| `/webs ver` | Muestra las webs oficiales y las agregadas en este servidor | — | Según permisos y configuración |

### Premium, tienda y NexusBits · /ajustes premium

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/ajustes premium apodo` | Cambia apodo del bot en tu servidor | `apodo` | Plan, vínculo y permisos aplicables |
| `/ajustes premium asignar` | Vincula un servidor propio a una plaza Premium | `servidor_id` | Según permisos y configuración |
| `/ajustes premium autoresponder` | Crea una respuesta exacta | `disparador`, `respuesta` | Plan, vínculo y permisos aplicables |
| `/ajustes premium beneficios` | Consulta beneficios y cuotas | — | Según permisos y configuración |
| `/ajustes premium bienvenida` | Añade bienvenida Premium | `canal`, `mensaje` | Plan, vínculo y permisos aplicables |
| `/ajustes premium canjear` | Canjea un código de regalo privado | `codigo` | Según permisos y configuración |
| `/ajustes premium cashshop` | Consulta o canjea artículos por NexusBits | `[producto]` | Según permisos y configuración |
| `/ajustes premium comunidad` | Informe de comunidad | — | Eternity |
| `/ajustes premium estado` | Consulta tu suscripción | — | Según permisos y configuración |
| `/ajustes premium identidad` | Edita identidad local del bot | `campo`, `[texto]`, `[imagen]` | Plan, vínculo y permisos aplicables |
| `/ajustes premium perfil` | Tarjeta personal VIP | — | Ascendant |
| `/ajustes premium reaccion` | Configura rol por reacción | `canal`, `mensaje_id`, `emoji`, `rol` | Plan, vínculo y permisos aplicables |
| `/ajustes premium rol` | Reclama tu rol VIP | — | Ascendant |
| `/ajustes premium saldo` | Consulta NexusBits y créditos de IA | — | Según permisos y configuración |
| `/ajustes premium tienda` | Abre Nexus Store y el catálogo de planes | — | Según permisos y configuración |
| `/ajustes premium titulo` | Personaliza tu título | `titulo` | Ascendant |
| `/ajustes premium vincular` | Vincula tu servidor | — | Según permisos y configuración |

### Owner global · comandos privados

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/addvip` | Agrega un servidor a VIP (solo owners globales) | `guild_id`, `[dias]`, `[features]` | Owner global |
| `/ajustes addadmin` | Agrega un admin del bot (puede usar comandos de moderación como mute, purge, say, role). | `miembro` | Owner global |
| `/ajustes admins` | Muestra la lista de admins del bot. | — | Owner global |
| `/ajustes deladmin` | Elimina un admin del bot. | `miembro` | Owner global |
| `/ajustes forcesync` | Owner: sincroniza los comandos de NexusGuard | `[servidor]` | Owner global |
| `/ajustes mantenimiento` | Owner: controla el mantenimiento global | `[estado]` | Owner global |
| `/ajustes pid` | Consulta información de identificación del bot. | — | Owner global |
| `/ajustes premium activar` | Concede una suscripción | `usuario`, `plan`, `[dias]`, `[servidor_id]` | Owner global |
| `/ajustes premium anual` | Activa plan anual de servidor | `servidor_id`, `plan` | Owner global |
| `/ajustes premium anual-revocar` | Revoca un plan anual | `servidor_id` | Owner global |
| `/ajustes premium darbits` | Owner: ajusta NexusBits o créditos de una cuenta | `usuario`, `cantidad`, `[tipo]` | Owner global |
| `/ajustes premium darpack` | Owner: concede cualquier producto del catálogo | `usuario`, `producto`, `[meses]`, `[servidor_id]` | Owner global |
| `/ajustes premium revocar` | Revoca una suscripción | `usuario` | Owner global |
| `/ajustes premium revocarproducto` | Owner: revoca una concesión mediante su ID | `concesion_id` | Owner global |
| `/ajustes sync` | Owner: sincroniza los comandos de NexusGuard | `[servidor]` | Owner global |
| `/antinukelogs` | Owner global: destino de incidentes AntiRaid y AntiNuke | `[canal]` | Owner global |
| `/bot nexus-unido-en` | Owner global: configura el canal de avisos de red cuando NexusGuard entra en otro servidor. El formato (Embed o Texto con GIF) se controla en Owner Studio y también se aplica al DM de bienvenida al propietario del nuevo servidor. | `[canal]` | Owner global |
| `/comunidad apelaciones` | Consulta las apelaciones registradas. | — | Owner global |
| `/comunidad verapelacion` | Ver detalles completos de una apelación específica | `apelacion_id` | Owner global |
| `/crimson_msg_owners` | Owner: enviar un comunicado privado a propietarios | — | Owner global |
| `/diagnostico` | Consulta el estado del bot y las dependencias de música | — | Owner global |
| `/filtros blacklist` | Gestiona la blacklist global. | `accion`, `[usuario]` | Owner global |
| `/ia proveedor` | Elige el proveedor global de IA de NexusGuard | `proveedor` | Owner global |
| `/informacion trust` | Consulta la reputación o confianza de un usuario. | `[miembro]` | Owner global |
| `/listvip` | Lista todos los servidores VIP | — | Owner global |
| `/mensajeservers` | Owner: enviar un comunicado a los servidores | — | Owner global |
| `/removevip` | Remueve un servidor de VIP (solo owners globales) | `guild_id` | Owner global |
| `/scan` | Escanea un usuario o todo el servidor en busca de alts/sospechosos | `[miembro]` | Owner global |
| `/userinfo` | Información de un usuario | `[miembro]` | Owner global |

### Otros comandos

| Comando | Función | Opciones | Acceso / nota |
| --- | --- | --- | --- |
| `/scanalt` | Busca grupos de posibles alts por similitud de nombre | — | Según permisos y configuración |

## 03 · Configuración desde el dashboard

Abre [el centro de control](https://crimsonguard.onrender.com/dashboard) o utiliza `/dashboard`. Las siguientes son funciones web, **no comandos slash nuevos**. Selecciona el servidor antes de modificar sus ajustes. Algunas secciones solo se muestran a administradores, al propietario del servidor, al owner global o con un plan elegible.

### Seguridad, defensa y recuperación

| Módulo | Qué puedes configurar o consultar |
| --- | --- |
| Mapa de sistemas | Estado de los interruptores y accesos directos a los módulos; indicador de cobertura de configuración. |
| AntiRaid | Bloqueo manual, restauración de permisos, detección automática de entradas, parámetros de respuesta avanzada, canales excluidos y estado del incidente. |
| AntiNuke | Protección frente a acciones administrativas abusivas; configuración de umbral, ventana y respuesta avanzada según plan. |
| AntiAlts | Detección de cuentas sospechosas, revisión de IDs y tratamiento de evasiones confirmadas. |
| AntiBots | Bots verificados/no verificados, lista de autorizados, expulsión o aviso y canal de nuevas incorporaciones. |
| ProtectUser & AntiScam | Protección de datos sensibles, detección de phishing, dominios personalizados, sanciones, duración del timeout y avisos. |
| AntiLinks / AntiInvite | Bloqueo de enlaces e invitaciones; modos de lista permitida o denegada según plan. |
| Automoderación | Filtros de palabras, menciones, nombres, texto Zalgo, mayúsculas, repetición y DM masivos al bot. |
| AutoMod Studio | Reglas avanzadas de menciones, duplicados, ráfagas, emojis, líneas, stickers, encuestas, adjuntos, enlaces, spoilers y mensajes largos. |
| AutoMod nativo | Administración de las reglas de moderación automática de Discord desde la web. |
| Verificación | CAPTCHA, rol de verificación, canal, formato y publicación del panel de acceso. |
| Canal trampa | Selección del canal, advertencia pública y mensaje privado configurable. Usar un canal dedicado. |
| Ban global | Consulta y aplicación de la política central; registro de bloqueos reservado al owner global. |
| Centro de moderación | Selección de usuarios y sanciones, confirmación de acciones e historial disponible. |
| Casos y auditoría | Registro de sanciones y eventos de administración. |
| Auditoría de permisos | Diagnóstico de permisos y riesgos; revisar y confirmar las correcciones disponibles. |
| Copias de seguridad | Crear, programar, revisar y restaurar copias según plan; estructura, roles, permisos y opciones de recuperación ampliada, según el contenido capturado y los límites de Discord. |

### Registro, avisos e identidad

| Módulo | Qué puedes configurar o consultar |
| --- | --- |
| Centro de logs | Canales de auditoría general, edición, eliminación, voz y staff; inclusión opcional del contenido público. |
| Bitácora | Registro de actividades de administración. |
| Avisos de NexusGuard | Destino de notificaciones del bot. |
| Confianza / lista blanca | Gestión de usuarios, bots o roles autorizados según el módulo. |
| Registro de incorporación | Avisos de nuevos bots y actividad de incorporación. |
| Idioma del bot | Preferencias de idioma. |
| Editor de avisos y logs (Event Studio) | Personalización de embeds de eventos, colores, textos, imágenes y emojis con previsualización. |
| Embed Studio | Creación de embeds y publicación mediante las herramientas disponibles. |

**Acceso especial a Event Studio:** el owner global puede editar la configuración global y habilitar la personalización local. Para el propietario o administrador de un servidor, el interruptor debe estar activado y el servidor debe cumplir la elegibilidad de Nexus Bastion III, Nexus Ascendant o Nexus Eternity (incluidos productos que concedan los planes personales elegibles conforme al código). No basta con tener cualquier producto que otorgue rango 4 al servidor. La edición local no concede control sobre los avisos exclusivamente globales.

### Comunidad, bienvenida y automatizaciones

| Módulo | Qué puedes configurar o consultar |
| --- | --- |
| Bienvenidas y despedidas | Canales, mensajes, formato, imágenes, colores, botones disponibles y prueba de bienvenida. |
| Bienvenida por DM | Activar el mensaje privado, título, texto, banner, formato y colores. Depende de que el destinatario permita DM. |
| Member Card Studio | Plantillas de tarjetas, avatar, fondo, textos, colores e insignias de llegada o salida; previsualización PNG. |
| Comunidad en la web | Autorizar u ocultar la aparición de la comunidad en la portada pública. |
| Niveles y XP | Activación, canales permitidos o excluidos, recompensas y configuración de las tarjetas y avisos de nivel. |
| Logros y experiencia | Hitos por mensajes, respuestas, ediciones y reacciones; requiere XP activo. |
| Roles automáticos | Reglas de asignación automática de roles. |
| Panel de autoroles | Roles seguros seleccionables por botones y publicación del panel. |
| Apodos | Reglas automáticas de apodos. |
| Contadores / estadísticas | Configuración de canales de estadísticas. |
| Voz temporal | Canales activadores y creación automática de salas temporales. |
| Cumpleaños | Registro y publicación de felicitaciones según la configuración del servidor. |
| Formularios | Crear y publicar formularios que reciben respuestas privadas. |
| Generador de mensajes | Crear mensajes, embeds, botones y anuncios. |
| Comandos personalizados | Crear reglas con nombre, permisos, roles y canales permitidos/ignorados, respuesta o acción, argumentos y tiempos de espera. |
| Minigames | Activación, canal, publicación del panel y selección de juegos: número, trivia, personaje y piedra/papel/tijera. |
| Memes | Activar Meme Center, seleccionar canal, categoría y formato. |
| Juegos gratis | Avisos de ofertas temporales, tiendas, canal y rol opcional. |
| Boosts | Canal de agradecimiento por mejoras del servidor. |
| AFK | Destino del aviso (servidor o DM) y formato de texto o embed. |
| Invitaciones de miembros | Canal y mensaje para identificar al invitador cuando Discord lo permite. |
| Votos | Configuración de avisos y presentación de votos según las opciones del panel. |
| Centro de tickets | Categoría, staff, botones, panel y gestión de soporte y transcripciones. |
| Alianzas | Gestionar las comunidades asociadas al servidor según el acceso disponible. |

### IA y conexiones externas

| Módulo | Qué puedes configurar o consultar |
| --- | --- |
| Nexus AI | Activación, canal, modo de respuesta y opciones de contexto disponibles. |
| Revisión IA | Análisis de enlaces y multimedia, sujeto a configuración, proveedor y créditos o cuota. |
| IA compartida | Configuración de uso compartido de créditos cuando el producto y los permisos lo permiten. |
| IA Roleplay | Hasta tres canales con instrucciones independientes; Premium vinculado y crédito personal por respuesta. |
| Social & Live Center | Avisos de YouTube, Instagram, TikTok, Twitch y Kick, cuentas, canales, menciones y vista previa. |
| Social Connect | Conexiones de cuentas propias cuando los servicios y sus credenciales estén disponibles. |

Las integraciones slash consultan información pública; no garantizan acceso a cuentas privadas ni a plataformas sin las credenciales necesarias. La IA requiere un proveedor operativo; la cuota y las capacidades del modelo pueden limitar sus respuestas.

### Premium, cuenta, tienda y pagos

| Área | Funciones web |
| --- | --- |
| Premium Studio | Consultar el plan, vincular servidores, configurar identidad local, respuestas automáticas, roles por reacción y bienvenidas adicionales según plan. |
| Cuenta NexusGuard | Consultar las preferencias personales y las opciones de personalización disponibles. |
| Nexus Store | Catálogo de suscripciones, mejoras de servidor, packs, IA, créditos y NexusBits. |
| Cartera | Saldo y compras; consultar las concesiones y gestionar el historial disponible. |
| Regalos | Regalar productos elegibles y canjear códigos privados. |
| Pagos | Solicitar un producto y seleccionar uno de los métodos habilitados o el flujo de ticket. |
| Pagos y soporte | Consultar solicitudes, conversar de forma privada con el staff y gestionar comprobantes según los permisos. |
| Comercio / administración | Configuración de catálogo, descuentos, promociones, pedidos, métodos de pago y concesiones (owner autorizado). |

### Owner Studio · administración global

Estas herramientas **no están destinadas al staff de cualquier servidor**.

| Área | Funciones |
| --- | --- |
| Owner Studio | Configurar proveedor global de IA, juegos gratis y Roleplay global; administrar mantenimiento y sincronización de comandos. |
| Comunicados | Enviar avisos globales a comunidades o mensajes privados a propietarios. |
| Administración Premium | Conceder/revocar planes personales, planes anuales y productos; administrar saldo NexusBits y créditos. |
| Commerce Control | Gestionar promociones globales, descuentos individuales, pagos, pedidos y revocación de concesiones. |
| Global Bans | Registrar y gestionar bloqueos centrales de NexusGuard. |
| Event Studio global | Editar estilos globales y permitir o impedir la edición local de avisos elegibles. |
| Destinos globales de logs | Configurar avisos de incorporaciones de NexusGuard e incidentes AntiNuke/AntiRaid. |
| Temporadas y decoración | Gestionar la apariencia estacional de la web. |
| Novedades | Publicar y retirar anuncios de novedades del dashboard. |
| Acceso | Administradores globales, administradores delegados y usuarios excluidos según la política de acceso. |

## 04 · Premium y disponibilidad

| Familia | Productos definidos en el catálogo |
| --- | --- |
| Personal | Nexus Aegis, Nexus Sovereign, Nexus Ascendant, Nexus Eternity. |
| Servidor | Nexus Bastion I (1 plaza), II (3 plazas), III (5 plazas); conceden Premium Eternity a los servidores vinculados. |
| Packs | Nexus Vanguard, Nexus Legend, Nexus Infinity; combinan plan personal, plazas de servidor y cuota de IA. |
| IA | Nexus AI Core, Dreamer, Ultra, Business. |
| Otros | NexusBits, créditos adicionales, Bastion de 30 días, personalización anual y solicitud de bot propio anual. |

El acceso se comprueba mediante las concesiones y planes activos, no únicamente por tener un rol VIP en Discord. El número de plazas, cuotas y beneficios depende del producto. Los precios y las promociones pueden cambiar desde Commerce Control; esta documentación no fija precios ni condiciones comerciales. Consulta [LICENSE.md](LICENSE.md) y el catálogo vigente para los términos de suscripción.

## 05 · Ejemplos de uso

| Ejemplo | Resultado esperado |
| --- | --- |
| `/vercomandosusers` | Abrir el catálogo público. |
| `/centro` | Explorar comandos según acceso. |
| `/dashboard` | Abrir el centro de control privado. |
| `/bot antiraid-auto estado:status` | Consultar la detección automática. |
| `/seguridad antiraid estado:on` | Activar el bloqueo manual si estás autorizado. |
| `/seguridad antiraid estado:off` | Solicitar la restauración del bloqueo manual. |
| `/bot antinuke estado:status` | Consultar AntiNuke. |
| `/bot logs tipo:general canal:#logs` | Configurar el destino general de auditoría. |
| `/comunidad personalizado nombre:reglas` | Ejecutar el comando personalizado `reglas`, si fue creado previamente y tienes permiso. |
| `/comunidad jugar juego:Trivia` | Abrir una trivia si está habilitada en ese canal. |
| `/ia preguntar pregunta:¿Cómo configurar la bienvenida?` | Consultar la IA, sujeta a disponibilidad. |
| `/ajustes premium saldo` | Consultar NexusBits y créditos. |
| `/play` | Buscar música por nombre o enlace con la opción que muestra Discord. |

> **AntiRaid y AntiNuke:** las opciones `on`, `off` y `status` no son equivalentes entre el bloqueo manual, la detección automática y los modos avanzados. Desactivar el modo avanzado no restaura necesariamente un bloqueo manual activo. Revisa el estado del sistema y finaliza cualquier recuperación antes de repetir una operación.

## 06 · Funciones sin barra `/`

Además de los comandos slash y la web, el bot implementa interacciones por botones y formularios, respuestas a menciones de IA, avisos automáticos, respuestas de memes en el canal configurado y autoroles con `Nexx`. Los propietarios pueden autorizar roles seguros con `Nexx poner rol NOMBRE`. Los nombres de comandos personalizados se crean en el dashboard y se ejecutan con `/comunidad personalizado`; no son comandos slash raíz registrados individualmente.

## 07 · Verificación y mantenimiento del catálogo

- Fuentes revisadas: `bot.py`, `nexus_routes.py`, `nexus_ui.py`, `nexus_owner_scope.py`, `nexus_privacy.py`, `nexus_music.py`, `nexus_premium.py`, `nexus_premium_features.py`, `nexus_commerce_discord.py`, `nexus_v12.py`, `nexus_v14.py` y los demás módulos instalados, `dashboard_fields.py`, `dashboard_bridge.py`, `dashboard.py`, `nexus_dashboard_overview.py` y las plantillas de `templates/`.
- El listado corresponde a rutas declaradas y módulos conectados en la copia local revisada. Se excluyeron comandos de módulos independientes que no se encontraron instalados desde el punto de entrada (por ejemplo, catálogos históricos de `comunidad.py`, `moderacion_extra.py`, `keys_system.py` y `nexus_updates.py`). No deben anunciarse como activos sin verificar su instalación.
- No se ejecutó el bot ni se sincronizaron comandos con Discord; esta revisión no comprueba credenciales, permisos efectivos, servicios externos ni la configuración de cada servidor.
- Si un comando no aparece, comprueba la instalación de NexusGuard, la autorización de comandos de aplicación, tus permisos y la sincronización realizada por el owner global. Usa `/vercomandosusers` o `/centro` para consultar el catálogo disponible en vivo.

---

**NexusGuard · Advanced Community Security**  
Copyright © 2026 Nexus Studios. Todos los derechos reservados.  
Consulta [LICENSE.md](LICENSE.md) para las condiciones de uso del proyecto.

*Built to protect. Designed to defend.*
