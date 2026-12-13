<div align="center">

<img src="static/logo.png" alt="NexusGuard" width="112" />

# NexusGuard ©

**Cada herramienta, un solo bot.**

Seguridad · Moderación · Automatización · Inteligencia artificial · Comunidad · Música

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Discord](https://img.shields.io/badge/Discord-Bot-5865F2?style=for-the-badge&logo=discord&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Dashboard-26332D?style=for-the-badge&logo=flask&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-Storage-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)

[Web oficial](https://www.nexusforms.lat/) · [Dashboard](https://www.nexusforms.lat/dashboard) · [Comandos](https://www.nexusforms.lat/commands) · [Premium](https://www.nexusforms.lat/premium) · [Estado](https://www.nexusforms.lat/estado)

<img src="static/share-banner.jpg" alt="NexusGuard — seguridad y comunidad" width="900" />

</div>

---

## ¿Qué es NexusGuard?

NexusGuard es una plataforma integral para administrar comunidades de Discord. Reúne herramientas de defensa del servidor, moderación, automatización, personalización, entretenimiento, inteligencia artificial y administración comercial en una sola aplicación, con un panel web vinculado a Discord.

Su objetivo es que cada comunidad pueda construir su propio entorno: desde un servidor pequeño que necesita verificación y bienvenidas hasta una comunidad con sistemas de recuperación, auditoría, suscripciones y automatizaciones avanzadas.

> **Una comunidad, un centro de control.** Las funciones se configuran por servidor, salvo las políticas globales reservadas al propietario de NexusGuard.

## Índice

- [Seguridad y defensa](#1-seguridad-y-defensa)
- [Moderación y auditoría](#2-moderación-y-auditoría)
- [Verificación de miembros](#3-verificación-de-miembros)
- [Copias de seguridad y recuperación](#4-copias-de-seguridad-y-recuperación)
- [Bienvenidas, despedidas y tarjetas](#5-bienvenidas-despedidas-y-tarjetas)
- [Comunidad, niveles y entretenimiento](#6-comunidad-niveles-y-entretenimiento)
- [Nexus AI y Nexx](#7-nexus-ai-y-nexx)
- [Música e integraciones](#8-música-e-integraciones)
- [Automatización y personalización](#9-automatización-y-personalización)
- [Dashboard y Owner Studio](#10-dashboard-y-owner-studio)
- [Premium, tienda y pagos](#11-premium-tienda-y-pagos)
- [Comandos](#12-comandos)
- [Arquitectura y persistencia](#13-arquitectura-y-persistencia)
- [Instalación y despliegue](#14-instalación-y-despliegue)
- [Diagnóstico, privacidad y soporte](#15-diagnóstico-privacidad-y-soporte)

---

## 1. Seguridad y defensa

<div align="center"><img src="static/showcase/security.gif" alt="NexusGuard Security" width="720" /></div>

### Defense Command

| Protección | Descripción |
| --- | --- |
| **AntiRaid** | Detecta ráfagas de entradas y permite activar un bloqueo de emergencia para proteger la comunidad. |
| **AntiNuke** | Supervisa acciones administrativas destructivas y aplica respuestas según el modo y los permisos disponibles. |
| **Protección de canales y permisos** | Detección de eliminación de canales y cambios masivos de permisos; integración con el modo Raid. |
| **Lockdown** | Bloqueo y restauración de permisos de canales; permite configurar exclusiones. |
| **Defensa avanzada** | Umbrales de acciones, ventanas temporales y respuestas configurables según el plan. |
| **AntiBots** | Control de bots verificados y no verificados, lista de autorización y acciones de alerta o expulsión. |
| **AntiAlts** | Señales de cuentas sospechosas, antigüedad, revisión de IDs y registro de casos confirmados. |
| **Ban global** | Política central de acceso administrada por el propietario de NexusGuard, con registros y avisos. |
| **Canal trampa** | Canal dedicado con advertencia y sanción automática para quienes incumplan la regla, sujeto a exenciones. |
| **ProtectUser** | Detección de posibles credenciales expuestas y avisos de seguridad con datos sensibles ocultos. |

AntiRaid y AntiNuke disponen de controles manuales y automáticos. El modo avanzado permite ajustar umbrales, excepciones y respuestas; algunas opciones requieren Premium vinculado. Las medidas respetan la jerarquía de roles y las capacidades reales del bot.

### AntiScam y AutoMod

- Detección de phishing, estafas, dominios sospechosos y señales presentes en imágenes o archivos compatibles.
- Reglas de enlaces e invitaciones con modos de bloqueo general, lista permitida o lista denegada.
- Acciones de eliminación, advertencia, silencio, expulsión o ban, según el filtro y su configuración.
- Filtros de menciones masivas, nombres abusivos, mayúsculas, palabras prohibidas, texto Zalgo y mensajes repetidos.
- AutoMod Studio: ráfagas de spam, exceso de emojis, líneas, caracteres repetidos, stickers, encuestas, adjuntos, enlaces, spoilers y mensajes largos.
- Integración con reglas nativas de AutoMod de Discord, incluyendo menciones, spam y palabras clave.
- Listas de confianza, listas blancas y excepciones administradas por el equipo del servidor.
- Revisión opcional de enlaces y multimedia mediante IA, separada de los filtros convencionales.

**Límites importantes:** ninguna detección es infalible. Anti DM masivo solo puede analizar mensajes directos recibidos por el propio bot; no tiene acceso a conversaciones privadas entre terceros. Las sanciones dependen de los permisos de Discord y de la posición de los roles.

## 2. Moderación y auditoría

<div align="center"><img src="static/showcase/staff.gif" alt="Staff Studio" width="720" /></div>

### Staff Studio

| Área | Funciones |
| --- | --- |
| Sanciones | Ban, desban, kick, mute, timeout, retirada de silencios y advertencias. |
| Historial | Consulta de sanciones, advertencias, casos y exportación de registros. |
| Control de mensajes | Purga, bloqueo de canales y acciones de moderación desde el panel. |
| Reportes | Recepción de reportes, revisión y resolución por el staff. |
| Apelaciones | Solicitudes de revisión de sanciones, aprobación o denegación. |
| Confianza | Gestión de usuarios y bots autorizados; controles de acceso. |
| Información | Consultas de miembros, roles, canales, servidor y diagnóstico del bot. |
| Auditoría de permisos | Identificación de permisos sensibles y corrección explícita por personal autorizado. |

### Audit Center · Centro de logs

Canales independientes para registros generales, mensajes editados, mensajes eliminados, movimientos de voz y actividad del staff. El registro del contenido de mensajes públicos es opcional. No registra conversaciones privadas de terceros ni argumentos de comandos como parte de ese registro de auditoría.

### Tickets y soporte

Paneles de tickets configurables, botones y textos personalizados, categorías y personal de soporte, cierre y exportación de transcripciones. Incluye un flujo de soporte comercial separado para pedidos y comprobantes de pago.

## 3. Verificación de miembros

NexusGuard admite un sistema de verificación por código y un flujo de verificación mediante Discord Activities.

| Método | Funcionamiento |
| --- | --- |
| Código | Código de 4, 6 u 8 caracteres y comprobación de la respuesta. |
| Actividad | Interfaz de verificación integrada como actividad de Discord. |
| Ambos | Actividad con disponibilidad del método de código como alternativa. |

- Roles de miembro pendiente y verificado; validación de permisos antes de asignarlos.
- Panel dedicado, reenvío de códigos y mensajes en formato texto o embed.
- Entrega privada del código y limpieza temporizada de avisos cuando corresponde (10 segundos en el flujo de limpieza).
- Control de intentos y acciones ante fallos de verificación.
- Los paneles permanentes no deben confundirse con los avisos temporales.

La actividad requiere que la aplicación de Discord tenga Activities habilitado, los recursos de `activity/` preparados y el mapeo de URL correcto. El código privado se conserva cuando es necesario para completar el proceso.

## 4. Copias de seguridad y recuperación

**NexusGuard Disaster Recovery** permite preparar una recuperación controlada ante incidentes, con copias, vista previa y selección de los elementos que se quieren recuperar.

- Categorías, canales y estructura del servidor.
- Roles, jerarquía, permisos y asignaciones de roles a miembros.
- Foros, hilos, emojis, stickers y configuración compatible de webhooks.
- Captura limitada de mensajes y adjuntos, con archivo histórico descargable.
- Copias programadas, historial de restauración y recuperación integrada con el modo Raid, según plan.
- Seguimiento del progreso, advertencias y recuperación parcial cuando un recurso no puede restaurarse.

La recuperación no recrea identidades originales de autores, IDs históricos ni tokens de webhooks. No equivale a un respaldo completo e ilimitado de Discord. El módulo aplica límites de captura (hasta 300 mensajes, 100 hilos, 10.000 miembros y un presupuesto de adjuntos de 3 MiB, sujeto a disponibilidad), así como cuotas y retención de copias según configuración.

## 5. Bienvenidas, despedidas y tarjetas

<div align="center"><img src="static/showcase/welcome.gif" alt="Welcome Studio" width="720" /></div>

### Welcome Studio

- Bienvenida automática con canal configurable y selección de un canal público apropiado cuando está habilitada la opción automática.
- Despedida independiente, con canal, mensaje e imagen propios.
- Formatos de texto y embed, títulos, colores, banners GIF/PNG y botones de acceso a un canal.
- Emojis Unicode y emojis de Discord compatibles en los botones de bienvenida.
- Variables dinámicas: `{mencion}`, `{user}`, `{server}` y `{miembros}`.

### Bienvenida por DM

Módulo independiente que envía un mensaje directo a los nuevos miembros humanos admitidos. Permite activar o desactivar el envío, personalizar título, descripción, color, imagen y formato. No necesita que esté configurado el canal público de bienvenida.

El envío está sujeto a los ajustes de privacidad del destinatario y a los controles de entrada del servidor.

### Member Cards

Diseños **Original**, **Glass**, **Center** y **Minimal**, con avatar, nombre, fondo y textos personalizados. Incluye previsualización de tarjetas PNG desde el dashboard, recursos de fuentes Unicode y soporte de caracteres según las fuentes instaladas.

> Los GIF pueden utilizarse como banners de mensajes. Las tarjetas renderizadas como PNG son imágenes estáticas; no conservan una animación completa dentro del PNG.

## 6. Comunidad, niveles y entretenimiento

### Niveles y XP

- Experiencia por servidor, actividad de mensajes y opción de actividad de voz.
- Configuración de ritmo de XP, canales permitidos/excluidos y roles excluidos.
- Recompensas de roles por nivel, respetando permisos y jerarquía.
- Anuncios de ascenso con mención, texto o embed y tarjeta personalizada.
- Banners propios, previsualización y diseño de tarjeta de nivel.
- `/nivel` y `/top` para consultar experiencia y clasificación.
- Control de nivel por personal autorizado mediante `/comunidad nivelset`.
- Los datos históricos globales se mantienen separados del XP por servidor.

### Logros y experiencia

Logros acumulativos por actividad, con tarjeta que muestra el usuario y su recompensa. Cada categoría se puede habilitar por separado.

| Actividad | Hitos | XP extra por hito |
| --- | --- | --- |
| Enviar mensajes | 25 / 100 / 500 | 10 / 25 / 50 |
| Responder mensajes | 5 / 25 / 100 | 10 / 20 / 40 |
| Editar mensajes | 5 / 20 / 50 | 5 / 10 / 20 |
| Reaccionar a mensajes | 5 / 25 / 100 | 10 / 20 / 40 |

Los 12 hitos suman **265 XP adicionales**. Se aplican intervalos mínimos y comprobaciones de actividad válida, IDs de mensajes y filtros de XP para reducir el farmeo y evitar premios repetidos. Las ediciones y respuestas dependen de los eventos y referencias disponibles en Discord.

### Minigames

| Juego | Descripción |
| --- | --- |
| Adivina el número | Encuentra el número secreto. |
| Trivia | Responde preguntas de conocimientos generales. |
| Adivina el personaje | Sesión de preguntas, con motor de personajes compatible con Akinator. |
| Piedra, papel o tijera | Juego interactivo de elecciones. |
| Conteo infinito | Canal dedicado para continuar una secuencia numérica entre miembros. |

Panel de juegos publicable desde el dashboard y acceso mediante `/comunidad jugar`. Cada juego puede configurarse según las opciones disponibles. El motor en línea depende del servicio externo.

### Meme Center

Memes bajo demanda con `/memes` y palabras de activación en el canal configurado. Categorías variadas, selección de formato, filtros de contenido, caché, control de repeticiones y alternativas cuando el proveedor no responde. Incluye memes procedentes de Reddit a través de los servicios integrados y recursos Memegen; recomendaciones de páginas como Memedroid, Imgflip, Know Your Meme y GIPHY.

### Juegos gratuitos

Avisos de promociones reales de juegos a través de Epic Games y GamerPower, con filtros de tiendas, canal, mención de rol opcional, imagen y enlace a la oferta. Consulta manual mediante `/freegames_now`. El propietario del bot puede suspender el servicio globalmente. El monitor realiza comprobaciones periódicas y mantiene un historial para reducir duplicados.

### Invitaciones y boosts

- Avisos de invitaciones de miembros con canal y texto personalizable: `{inviter}`, `{member}`, `{server}`, `{uses}`.
- Identificación del invitador comparando el uso de invitaciones; si el resultado no es fiable, no debe atribuirse a un usuario arbitrario.
- Notificaciones de nuevos boosts del servidor y mención del miembro cuando Discord proporciona el cambio correspondiente.

### Más herramientas de comunidad

| Módulo | Funciones |
| --- | --- |
| AFK | Estado por servidor, tiempo transcurrido, avisos por canal o DM y formato de texto o embed. |
| Cumpleaños | Registro de cumpleaños, canal, horario, zona horaria y rol configurable. |
| Economía | Monedas de comunidad, saldo, recompensas diarias, trabajo y acciones de entretenimiento. |
| Perfil | Descripción personal, avatar, reputación, votos y clasificación. |
| Encuestas | Votaciones, sugerencias, revisión de propuestas y sorteos. |
| FAQ | Preguntas frecuentes administrables y consulta por miembros. |
| Alianzas | Configuración de alianzas entre comunidades, según los beneficios disponibles. |
| Recordatorios | Avisos personales y funciones de calendario del usuario. |
| Comunidad en la web | Mostrar voluntariamente la comunidad en el escaparate público de NexusGuard. |

## 7. Nexus AI y Nexx

<div align="center"><img src="static/showcase/ai.gif" alt="Nexus AI Studio" width="720" /></div>

Asistente conversacional para preguntas, investigación general, tareas, explicaciones y asistencia relacionada con la comunidad. Puede responder a `/ia preguntar`, menciones del bot y solicitudes explícitas mediante el apodo **Nexx**.

### Motores de IA

| Motor | Configuración |
| --- | --- |
| Nexus API Plus | `NEXUS_API_KEY`, `NEXUS_AI_MODEL` |
| Google Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| OpenRouter | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` |
| Desactivada / Mantenimiento | Selector global de Owner Studio. |

- Selección global exclusiva del propietario de NexusGuard, con persistencia de la elección.
- El motor seleccionado se utiliza de forma exclusiva; no se cambia automáticamente a otro proveedor si falla.
- Configuración por servidor: activar IA, elegir canal, texto o embed y acceso comunitario por roles.
- Cuotas personales, créditos IA, uso comunitario compartido y límites de frecuencia y concurrencia.
- Contexto temporal opcional y limpieza mediante `/ia limpiar`.
- Lectura de documentos y archivos compatibles: texto, código, PDF, DOCX e imágenes (según capacidad del modelo). Límite de hasta 3 archivos, 4 MiB por archivo y 8 MiB en total.
- Revisión de enlaces y multimedia como función opcional, con alertas destinadas a un canal privado del staff.

### IA Roleplay

Canales de roleplay con prompts personalizados y contexto separado. Requiere las condiciones de acceso del servidor y créditos personales aplicables. En la revisión documentada utiliza el mismo proveedor global que Nexx.

### Mantenimiento global de IA

El propietario puede desactivar la generación de respuestas incluso para usuarios con VIP, Premium o suscripción. La política implementada descuenta hasta 100 créditos personales por solicitud explícita durante el mantenimiento, sin saldo negativo y con protección frente a duplicados. El bot informa del descuento en texto normal. Los autoroles de Nexx no se consideran una consulta de IA.

> Se recomienda avisar a los usuarios antes de activar esta política. Los proveedores de IA son servicios externos y pueden devolver errores, agotar cuotas o requerir claves nuevas. La revisión mediante IA no sustituye el criterio humano ni garantiza la detección de todo contenido malicioso.

## 8. Música e integraciones

<div align="center"><img src="static/showcase/music.gif" alt="NexusGuard Music" width="720" /></div>

### Reproductor musical

- Búsqueda y resolución de pistas compatibles con el motor musical.
- Reproducción en canales de voz, cola de canciones y panel de controles.
- Pausa, reanudación, salto, parada, volumen y eliminación de canciones de la cola.
- Visualización de la pista actual, progreso, repetición y mezcla de cola.
- Beneficios musicales avanzados según la membresía personal o el Premium vinculado al servidor.

La reproducción requiere FFmpeg, dependencias de voz y acceso a las fuentes musicales. La resolución de pistas externas está sujeta a sus restricciones y disponibilidad. NexusGuard incluye este módulo, pero su registro en Discord debe completarse sin superar el límite de comandos globales.

### Nexus Connect

Consultas e integraciones de Spotify, Instagram, TikTok, Roblox, GitHub, Minecraft, YouTube y Discord. La información disponible varía según la plataforma, las credenciales y los permisos autorizados.

### Social & Live Center

| Plataforma | Avisos |
| --- | --- |
| YouTube | Nuevos vídeos. |
| Instagram | Nuevas publicaciones de vídeo compatibles. |
| TikTok | Nuevos vídeos cuando la fuente permite consultarlos. |
| Twitch | Inicio de directos. |
| Kick | Inicio de directos. |

Canal de publicación, cuentas o feeds, enlaces y personalización de avisos según el plan. Según la red, se utilizan fuentes públicas, RSS, API oficial, OAuth o el modo de navegador disponible. No se garantiza la consulta de todas las cuentas sin credenciales o autorización.

También incluye conexiones personales compatibles, consultas de catálogo Spotify y configuración de identidad/presencia del bot. Para disfrutar de la plataforma musical independiente, visita [NexusMusic](https://nexusmusic.cloud/).

## 9. Automatización y personalización

### Autoroles y roles mediante Nexx

- Roles automáticos para miembros según reglas del servidor.
- Panel interactivo de autoroles publicado desde el dashboard, con título, descripción y roles autorizados.
- El comando de autoroles dirige al panel web en lugar de publicar paneles directamente.
- El propietario del servidor puede autorizar un rol por nombre o ID mediante `Nexx poner rol Gaming`.
- Los miembros pueden solicitar o retirar un rol autorizado con `Nexx dame este rol Gaming`.
- Validación de roles administrados, privilegiados, jerarquía y permisos sensibles de canales para evitar elevaciones no autorizadas.

### Automation Studio

| Herramienta | Descripción |
| --- | --- |
| Apodos | Reglas y personalización de nombres de miembros. |
| Contadores | Canales de estadísticas con actualizaciones periódicas y control de errores. |
| Voz temporal | Configuración de canales de voz temporales. |
| Formularios | Formularios y publicación de paneles con respuestas de usuarios. |
| Mensajes | Anuncios, mensajes automáticos y plantillas con variables. |
| Comandos personalizados | Respuestas, anuncios, estadísticas y acciones de moderación permitidas. |
| Prefijo propio | Prefijo configurable para comandos personalizados, además del acceso slash. |
| Restricciones | Listas de roles y canales permitidos e ignorados; las exclusiones tienen prioridad. |

### Embed Studio y Event Studio

Editor de mensajes y embeds con títulos, campos, descripciones, colores, imágenes, banners, botones y previsualización. Personalización de avisos automáticos, logs y eventos, sujeta a permisos y beneficios del servidor. Las políticas globales y determinados eventos se reservan al owner del bot.

El diseño visual no cambia el destinatario, la sanción ni el contenido esencial de un registro de seguridad.

## 10. Dashboard y Owner Studio

<div align="center"><img src="static/showcase/dashboard.webp" alt="Dashboard de NexusGuard" width="900" /></div>

### Panel de control de cada servidor

Acceso mediante OAuth2 de Discord, selección de servidores autorizados y validación de permisos en el backend. No basta con cambiar el HTML del navegador para obtener acceso administrativo.

- Mapa de módulos con estado, resumen de seguridad y acceso a cada configuración.
- Centro de seguridad, defensa, moderación, registros y permisos.
- Configuración de comunidad, bienvenida por DM, XP, logros, memes, autoroles, IA y automatización.
- Tickets, alianzas, copias de seguridad, Social & Live Center e integraciones.
- Delegación de acceso a secciones permitidas.
- Vistas previas, configuración de recursos visuales, avisos de novedades y traducción web.
- Página pública de estado, catálogo de comandos, escaparate de comunidades, tienda y documentación.

### Owner Studio

Área exclusiva del propietario global de NexusGuard:

| Control | Finalidad |
| --- | --- |
| Motor global de IA | Elegir Nexus API Plus, Gemini, OpenRouter o mantenimiento. |
| Community Plus | Activar o suspender los avisos de juegos gratuitos. |
| Comunicados oficiales | Envío de avisos a comunidades o propietarios autorizados. |
| Ban global | Gestión y revisión de registros de acceso global. |
| Commerce Control | Productos, suscripciones, descuentos, pedidos y métodos de pago. |
| Operaciones | Diagnóstico, sincronización, mantenimiento y acciones globales autorizadas. |
| Identidad visual | Políticas de banners, eventos y personalización según alcance. |

### Páginas oficiales

| Página | Enlace |
| --- | --- |
| Inicio | [nexusforms.lat](https://www.nexusforms.lat/) |
| Dashboard | [/dashboard](https://www.nexusforms.lat/dashboard) |
| Catálogo de comandos | [/commands](https://www.nexusforms.lat/commands) |
| Membresías | [/premium](https://www.nexusforms.lat/premium) |
| Tienda | [/tienda](https://www.nexusforms.lat/tienda) |
| Pagos y soporte | [/pagos-soporte](https://www.nexusforms.lat/pagos-soporte) |
| Estado | [/estado](https://www.nexusforms.lat/estado) |
| Documentación | [/documentacion.html](https://www.nexusforms.lat/documentacion.html) |
| Términos | [/terminos](https://www.nexusforms.lat/terminos) |
| Privacidad | [/privacidad](https://www.nexusforms.lat/privacidad) |

## 11. Premium, tienda y pagos

NexusGuard combina herramientas gratuitas con membresías y beneficios avanzados. El catálogo y los límites efectivos se administran desde la tienda; pueden variar con campañas y ajustes del owner.

### Planes personales

| Plan | Beneficios principales del catálogo base |
| --- | --- |
| **Nexus Aegis** | Repetición y mezcla de cola, soporte prioritario. |
| **Nexus Sovereign** | Beneficios Aegis y banners de perfil/servidor. |
| **Nexus Ascendant** | Beneficios Sovereign, rol VIP, perfil y título personalizados. |
| **Nexus Eternity** | Beneficios Ascendant, informe de comunidad y acceso beta cuando esté disponible. |

### Premium para servidores y packs

| Producto | Beneficio de catálogo base |
| --- | --- |
| Nexus Bastion I | Premium Eternity para 1 servidor propio. |
| Nexus Bastion II | Premium Eternity para 3 servidores propios. |
| Nexus Bastion III | Premium Eternity para 5 servidores propios. |
| Nexus Vanguard | Sovereign personal, 1 servidor y 120 consultas IA por ciclo. |
| Nexus Legend | Ascendant personal, 3 servidores y 300 consultas IA por ciclo. |
| Nexus Infinity | Eternity personal, 5 servidores y 700 consultas IA por ciclo. |

### Planes Nexus AI

| Plan | Consultas por ciclo de 30 días (base) |
| --- | ---: |
| Nexus AI Core | 120 |
| Nexus AI Dreamer | 300 |
| Nexus AI Ultra | 700 |
| Nexus AI Business | 5.000, compartibles en hasta 5 servidores propios |

Los planes IA permiten chat y revisiones compatibles; no constituyen una suscripción a generación de imágenes o vídeo. La disponibilidad depende del modelo y del proveedor seleccionado.

### Signature, NexusBits y tienda

- Perfil, identidad, títulos, apodos, reacciones, bienvenida y respuestas personalizadas según los beneficios habilitados.
- Vinculación de membresías a servidores propios y asignación de beneficios de comunidad.
- Productos de pago único, créditos IA permanentes y paquetes de NexusBits con posibles bonificaciones.
- Personalización anual de identidad y solicitud de bot independiente con aprovisionamiento manual.
- Billetera, historial de pedidos, membresías activas, renovaciones prepagadas y códigos de regalo canjeables.
- Campañas de descuentos y banners comerciales configurables.

### Pagos y soporte

Métodos manuales configurables por el equipo autorizado, solicitudes privadas, comprobantes, conversaciones de soporte y aprobación o rechazo de pedidos. Integración opcional con Stripe Checkout y webhook configurado para comprobar pagos. Los datos de tarjeta no se gestionan directamente en NexusGuard y un comprobante por sí solo no concede beneficios sin validación.

Los precios y beneficios publicados en la tienda son los aplicables; este documento no fija precios ni garantiza la disponibilidad de todos los productos.

## 12. Comandos

Los comandos de configuración pueden estar agrupados para respetar los límites de Discord. El catálogo web refleja los comandos registrados; algunos accesos requieren permisos, suscripción o se redirigen al dashboard.

| Categoría | Ejemplos de comandos y accesos |
| --- | --- |
| Inicio | `/ayuda`, `/dashboard`, `/centro`, `/invite`, `/ping`, `/vercomandosusers`, `/vercomandospremium` |
| Moderación | `/ban`, `/unban`, `/kick`, `/mute`, `/unmute`, `/timeout`, `/untimeout`, `/warn`, `/warns`, `/unwarn`, `/clearwarns`, `/purge` |
| Seguridad | `/seguridad antiraid`, `/seguridad antiscam`, `/seguridad antialts`, `/seguridad antibots`, `/filtros antiphishing` |
| Defensa | `/bot antiraid-auto`, `/bot antinuke`, `/bot antiraid-premium`, `/bot antinuke-premium`, `/lockall`, `/unlockall`, `/emergency` |
| Staff | `/staffpanel`, `/diagnostico`, `/bot logs`, `/bot logs-estado`, `/ajustes backup`, `/ajustes snapshots`, `/bot backup-seguro` |
| Soporte | `/ticket`, `/ticket_close`, `/report`, `/apelar`, `/comunidad reportes`, `/comunidad resolver` |
| IA | `/ia preguntar`, `/ia estado`, `/ia limpiar`, `/ia configurar`, `/ia proveedor` (selección global autorizada) |
| Comunidad | `/nivel`, `/top`, `/comunidad nivelset`, `/comunidad jugar`, `/memes`, `/freegames_now`, `/comunidad afk`, `/comunidad cumpleanos`, `/comunidad autoroles` |
| Economía y ocio | `/coins`, `/daily`, `/work`, `/rob`, `/8ball`, `/poll`, `/giveaway`, `/sugerir`, `/upvote`, `/downvote`, `/profile` |
| Música | `/join`, `/play`, `/pause`, `/resume`, `/skip`, `/stop`, `/leave`, `/queue`, `/volume`, `/loop`, `/loopqueue`, `/nowplaying`, `/shuffle`, `/remove`, `/clearqueue` |
| Integraciones | `/integraciones spotify`, `/integraciones youtube`, `/integraciones instagram`, `/integraciones tiktok`, `/integraciones roblox`, `/integraciones github`, `/integraciones minecraft`, `/integraciones discord` |
| Social | `/bot social`, `/bot directos`, `/bot unido-en` |
| Automatización | `/comunidad personalizado`, `/comunidad formulario`, `/comunidad automessage`, `/comunidad stopautomessage` |
| Membresías | `/ajustes premium estado`, `/ajustes premium beneficios`, `/ajustes premium rol`, `/ajustes premium perfil`, `/ajustes premium tienda`, `/ajustes premium saldo`, `/ajustes premium canjear` |
| Información | `/avatar`, `/servericon`, `/serverinfo`, `/userinfo`, `/informacion roles`, `/informacion rolinfo`, `/informacion membercount`, `/idioma` |

Consulta también [COMANDOS.md](COMANDOS.md), un catálogo histórico incluido en el repositorio. Algunas rutas de ese catálogo pertenecen a versiones anteriores; prevalece el comportamiento del código y el catálogo registrado del bot.

## 13. Arquitectura y persistencia

```mermaid
flowchart TD
    A[Discord] <-->|Gateway / REST| B[Bot Python y discord.py]
    C[Navegador] <-->|HTTPS + OAuth2| D[Dashboard Flask]
    D <-->|Dashboard Bridge| B
    B --> E[Seguridad y automatización]
    B --> F[IA, música y servicios externos]
    B --> G[Almacenamiento JSON]
    G <-->|Restauración y sincronización| H[(Supabase)]
```

### Organización del proyecto

```text
NexusGuard/
├── bot.py                       # Cliente Discord, eventos y ciclo de vida
├── config.py                    # Variables del entorno
├── dashboard.py                 # Flask, OAuth2 y rutas web
├── dashboard_bridge.py          # Puente entre web y bot
├── dashboard_fields.py          # Campos de configuración
├── nexus_ai*.py                 # IA, documentos, chat y revisión
├── nexus_defense.py             # AntiRaid y AntiNuke
├── nexus_v142_guard.py          # ProtectUser, AntiScam y ban global
├── nexus_disaster_recovery.py   # Copias y recuperación
├── nexus_v14.py                 # Automatización, XP, AFK y comunidad
├── nexus_community_plus.py      # Juegos gratis, logros, boosts y Roleplay
├── nexus_memes.py               # Meme Center
├── nexus_invite_roles.py        # Invitaciones y autoroles
├── nexus_dm_welcome.py          # Bienvenida privada
├── nexus_member_cards.py        # Tarjetas de miembros
├── nexus_rank_card.py           # Tarjetas de experiencia
├── nexus_music.py               # Reproductor de voz
├── nexus_social*.py             # Integraciones y avisos sociales
├── nexus_commerce.py            # Catálogo, cuotas y billetera
├── nexus_payments.py            # Pagos manuales y soporte
├── nexus_checkout.py            # Checkout
├── nexus_storage.py             # Persistencia local y Supabase
├── activity/                    # Verificación por actividad
├── assets/                      # Recursos visuales
├── static/                      # CSS, JS, imágenes y GIF
├── templates/                   # Plantillas Jinja/Flask
├── tests/                       # Pruebas automatizadas
├── SUPABASE_SETUP.sql           # Esquema de persistencia
├── requirements.txt             # Dependencias Python
└── render.yaml                  # Despliegue Render
```

### Supabase

La persistencia usa documentos JSON identificados por espacio de nombres y archivo. La base no necesita una tabla por cada función.

| Tabla | Ejemplos de documentos y datos |
| --- | --- |
| `ng_config` | `guild_configs.json`, `ng_ai_global.json`, configuración de Community Plus, membresías y paneles. |
| `ng_community` | `ng_v14_runtime.json`, conteo, reputación, FAQ, logros, juegos gratuitos e historial de comunidad. |
| `ng_economy` | `xp_data.json`, `economy_data.json`, `ng_commerce.json` (billeteras, créditos, compras y cuotas). |
| `ng_moderation` | Bans globales, advertencias, reportes, apelaciones y permisos de recuperación. |
| `ng_backups` | Snapshots y documentos de copias y restauraciones. |
| `ng_activity` | Datos de actividad contemplados por el almacenamiento. |
| `ng_social_oauth` | Autorizaciones de integraciones sociales, con tratamiento separado de credenciales. |

**No publiques ni distribuyas los archivos de datos, el historial de sincronización, transcripciones, respaldos o el `.env` junto al código.** Conserva el mismo proyecto y `NEXUS_STORAGE_NAMESPACE` al actualizar una instalación existente. Antes de migrar, realiza copias y comprueba la restauración para evitar sobrescribir ajustes vigentes con datos locales antiguos.

## 14. Instalación y despliegue

### Requisitos

- Python compatible con las dependencias del proyecto (Python 3.13 utilizado en el despliegue documentado).
- Aplicación y token de bot propios en [Discord Developer Portal](https://discord.com/developers/applications).
- FFmpeg y soporte de voz para música; bibliotecas del navegador para las funciones que usan Playwright.
- Proyecto Supabase para persistencia remota, opcional en desarrollo local.
- Credenciales de los proveedores externos únicamente para las funciones que se utilicen.

### Preparación local

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python nexus_font_setup.py
```

Si se utiliza el modo de navegador, instala Chromium de Playwright y sus dependencias de sistema según el entorno. Instalar únicamente el paquete Python no instala necesariamente el navegador.

En Supabase, revisa y aplica `SUPABASE_SETUP.sql` para una instalación nueva y la migración social incluida cuando corresponda. No vuelvas a inicializar destructivamente una base existente.

### Configuración de entorno

Crea un `.env` privado en el directorio de ejecución. Este ejemplo utiliza marcadores ficticios; sustituye los valores en el hosting, nunca en un commit público.

```dotenv
BOT_TOKEN=REEMPLAZAR_TOKEN
OWNER_IDS=REEMPLAZAR_ID_OWNER
DISCORD_CLIENT_ID=REEMPLAZAR_CLIENT_ID
DISCORD_CLIENT_SECRET=REEMPLAZAR_CLIENT_SECRET
SECRET_KEY=REEMPLAZAR_SECRETO_ALEATORIO
PORT=8080
DISCORD_REDIRECT_URI=https://TU_DOMINIO/callback
NEXUS_SHOP_ORIGIN=https://TU_DOMINIO

SUPABASE_URL=https://TU_PROYECTO.supabase.co
SUPABASE_SECRET_KEY=REEMPLAZAR_CLAVE_PRIVADA
NEXUS_STORAGE_NAMESPACE=nexusguard
NEXUS_STORAGE_LOCAL_ONLY=0

NEXUS_AI_ENABLED=1
NEXUS_AI_PROVIDER=nexus
NEXUS_API_KEY=REEMPLAZAR_CLAVE_NEXUS
NEXUS_AI_MODEL=Nexus-Nova
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
OPENROUTER_API_KEY=
OPENROUTER_MODEL=openrouter/auto
NEXUS_AI_MEMORY=0
```

Configura únicamente las claves adicionales que necesites: YouTube, Spotify, Instagram, TikTok, Twitch, Kick, Stripe o cifrado de integraciones. Usa los nombres de variables que requiere el módulo correspondiente. Las claves sociales de cifrado requieren una estrategia de migración al rotarlas.

En Discord Developer Portal, habilita los intents requeridos (incluido Message Content para funciones basadas en texto y Guild Members para eventos de miembros), configura la URL de callback exacta y concede permisos apropiados al bot. Evita conceder Administrador si los módulos utilizados pueden funcionar con permisos más limitados.

```bash
python bot.py
```

La web y el bot se inician desde el mismo proceso. Flask escucha en `0.0.0.0` y el puerto configurado mediante `PORT`. Las plantillas deben permanecer en `templates/` y los recursos públicos en `static/`.

### Render

El archivo `render.yaml` incluye el comando de instalación y fuentes, el arranque del bot y la ruta de salud `/health`. Configura los secretos desde Environment en Render.

### Solar Cloud / Pterodactyl

- Selecciona una imagen Python compatible y asigna `PORT` al puerto de red del servidor.
- Conecta el dominio mediante el reverse proxy del proveedor, DNS y HTTPS; registra la URL de OAuth exacta.
- Si `/tmp` está limitado, instala dependencias con `TMPDIR` en una carpeta escribible del volumen persistente y con `--no-cache-dir`.
- Si utilizas un iniciador propio como `start_nexus.py`, evita que el comando de arranque del hosting instale el mismo archivo de dependencias por segunda vez antes de ejecutarlo.
- Conserva tu `.env`, archivos de datos y claves de cifrado al desplegar solo actualizaciones de código.

Ejemplo de instalación manual en un shell Linux del hosting:

```bash
mkdir -p "$PWD/.pip-tmp"
TMPDIR="$PWD/.pip-tmp" python -m pip install --no-cache-dir -r requirements.txt
python bot.py
```

Adapta el nombre del archivo de dependencias y el intérprete a tu configuración real; la consola de un panel Pterodactyl no siempre ofrece un shell interactivo.

## 15. Diagnóstico, privacidad y soporte

| Síntoma | Qué comprobar |
| --- | --- |
| `No space left on device` | Cuota, espacio temporal e instalación duplicada; no borrar datos de usuarios. |
| `ModuleNotFoundError` | Instalación completa y entorno Python correcto. |
| Web sin estilos | Respuestas de `/static/`, caché y tipo de contenido; no mover las plantillas. |
| OAuth no completa el login | Dominio y callback exactos, HTTPS, cookies y sesión. |
| Error de guardado HTTP 400 | JSON de respuesta, campos válidos y permisos de canales/roles; no desactivar las protecciones. |
| IA devuelve 401/403 | Credencial y acceso al modelo; comprobar también el proveedor interno de Nexus API. |
| IA devuelve 502 | Disponibilidad del servicio de IA y del servidor intermediario. |
| Sync global 50240 | Configuración de Discord Activities y preservación del Entry Point en la sincronización. |
| Límite de 100 slash globales | Agrupación y alcance de comandos; no borrar indiscriminadamente el catálogo. |
| Ajustes desaparecen tras actualizar | Proyecto y namespace de Supabase, restauración inicial, archivos locales y sincronización. |

### Privacidad y uso responsable

- Sesiones OAuth2 y controles de acceso del backend, protección CSRF y políticas de seguridad de contenido.
- Acceso administrativo delimitado por servidor; operaciones globales exclusivas de usuarios autorizados.
- Registros privados de staff, redacción de posibles credenciales y límites de solicitudes.
- No introduzcas secretos ni datos sensibles en chats de IA, repositorios o capturas públicas.
- Si una clave se expone, revócala y sustitúyela. No publiques cookies de sesión, códigos OAuth ni tokens de acceso.
- Realiza copias antes de actualizar y revisa permisos, condiciones de los proveedores y requisitos de privacidad de tu comunidad.

### Soporte y colaboración

Consulta la [web oficial](https://www.nexusforms.lat/), la [página de estado](https://www.nexusforms.lat/estado), los [comandos](https://www.nexusforms.lat/commands) y los [canales de pagos y soporte](https://www.nexusforms.lat/pagos-soporte). Para reportar un fallo, incluye la versión o revisión, el módulo, pasos para reproducirlo y el mensaje de error sin credenciales.

### Alcance de esta documentación

Este README describe los módulos presentes en la revisión de código de NexusGuard de diciembre de 2026 (archivo `crimsonguard-main(7).zip`), considerando el parche posterior de validación de canales XP. No certifica que todas las funciones estén desplegadas, activadas o disponibles en un servidor concreto. La sincronización de comandos, permisos, proveedores, planes, configuración de Supabase y servicios externos pueden condicionar su funcionamiento. Las imágenes y GIF de este README son recursos relativos del repositorio.

---

<div align="center">

<img src="static/logo.png" alt="NexusGuard" width="64" />

**NEXUS STUDIOS · NEXUSGUARD ©**

*Seguridad con identidad. Comunidades con personalidad.*

[Web oficial](https://www.nexusforms.lat/) · [NexusMusic](https://nexusmusic.cloud/)

NexusGuard es un proyecto independiente; no implica afiliación oficial con Discord ni con los proveedores integrados.

</div>
