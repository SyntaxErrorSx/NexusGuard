"""Bounded translation of static product text only. Never transmit user/server content."""
import ast
import asyncio
import json
import logging
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from nexus_web_translate import bundle
from nexus_languages import label

ROOT=Path(__file__).resolve().parent
LANGS={'es','en','pt','de','fr'}
LOG=logging.getLogger(__name__)
POOL=ThreadPoolExecutor(max_workers=2,thread_name_prefix='nexus-translation')
LOCK=threading.Lock(); CACHE={}; INFLIGHT={}; LAST=0.; BLOCKED=0.
# Core labels remain available even without Google.
ROWS=[('Bitácora','Audit journal','Registro','Protokoll','Journal'),('Avisos','Notices','Avisos','Hinweise','Notifications'),('Lista de confianza','Trusted list','Lista de confiança','Vertrauensliste','Liste de confiance'),('Lista blanca','Allowlist','Lista de permissões','Positivliste','Liste blanche'),('Idioma del bot','Bot language','Idioma do bot','Bot-Sprache','Langue du bot'),('Copias de seguridad','Backups','Cópias de segurança','Sicherungen','Sauvegardes'),('Guardar cambios','Save changes','Salvar alterações','Änderungen speichern','Enregistrer les modifications'),('Sin entradas','No entries','Sem entradas','Keine Einträge','Aucune entrée'),('Encendido','Enabled','Ativado','Aktiviert','Activé'),('Apagado','Disabled','Desativado','Deaktiviert','Désactivé'),('Servidor','Server','Servidor','Server','Serveur'),('Propietario','Owner','Proprietário','Eigentümer','Propriétaire'),('Resultado confirmado','Confirmed result','Resultado confirmado','Bestätigtes Ergebnis','Résultat confirmé'),('Acción','Action','Ação','Aktion','Action'),('Responsable','Actor','Responsável','Verantwortlich','Responsable'),('Canal','Channel','Canal','Kanal','Salon'),('Miembro','Member','Membro','Mitglied','Membre'),('No disponible','Unavailable','Indisponível','Nicht verfügbar','Indisponible'),('No tienes permiso para ejecutar este comando.','You do not have permission to run this command.','Você não tem permissão para executar este comando.','Du hast keine Berechtigung für diesen Befehl.','Vous ne pouvez pas exécuter cette commande.'),('Acceso denegado','Access denied','Acesso negado','Zugriff verweigert','Accès refusé'),('Mantenimiento','Maintenance','Manutenção','Wartung','Maintenance'),('Vuelve en unos minutos.','Please try again in a few minutes.','Volte em alguns minutos.','Versuche es in ein paar Minuten erneut.','Réessayez dans quelques minutes.'),('Error','Error','Erro','Fehler','Erreur'),('Acción confirmada','Action confirmed','Ação confirmada','Aktion bestätigt','Action confirmée'),('Acción no completada','Action incomplete','Ação não concluída','Aktion nicht abgeschlossen','Action non terminée'),('Verificación','Verification','Verificação','Verifizierung','Vérification'),('Novedades','News','Novidades','Neuigkeiten','Nouveautés'),('Guía del panel','Panel guide','Guia do painel','Panel-Anleitung','Guide du panneau'),('Mapa','Map','Mapa','Karte','Carte'),('Confianza','Trust','Confiança','Vertrauen','Confiance')]
ROWS += [
 ('Acceso restringido','Restricted access','Acesso restrito','Zugriff eingeschränkt','Accès restreint'),
 ('No se pudo completar','Could not complete','Não foi possível concluir','Nicht abgeschlossen','Impossible de terminer'),
 ('No se pudo completar el comando. Comprueba los permisos y los parámetros.','Could not complete the command. Check permissions and parameters.','Não foi possível concluir o comando. Verifique as permissões e os parâmetros.','Der Befehl konnte nicht ausgeführt werden. Prüfe Berechtigungen und Parameter.','Impossible de terminer la commande. Vérifie les permissions et paramètres.'),
 ('Este comando necesita un servidor.','This command requires a server.','Este comando precisa de um servidor.','Dieser Befehl benötigt einen Server.','Cette commande nécessite un serveur.'),
 ('NexusGuard está preparando sus sistemas. Intenta de nuevo en unos segundos.','NexusGuard is preparing its systems. Try again in a few seconds.','NexusGuard está preparando seus sistemas. Tente novamente em alguns segundos.','NexusGuard bereitet seine Systeme vor. Versuche es in wenigen Sekunden erneut.','NexusGuard prépare ses systèmes. Réessaie dans quelques secondes.'),
 ('Este juego no está habilitado en este canal. Consulta al staff.','This game is not enabled in this channel. Ask the staff.','Este jogo não está ativo neste canal. Consulte a equipe.','Dieses Spiel ist in diesem Kanal nicht aktiviert. Frage das Team.','Ce jeu est désactivé dans ce salon. Contacte le staff.'),
 ('Termina tu partida anterior primero.','Finish your previous game first.','Termine a partida anterior primeiro.','Beende zuerst dein vorheriges Spiel.','Termine ta partie précédente.'),
 ('Hay muchas partidas activas. Intenta más tarde.','Too many active games. Try again later.','Há muitas partidas ativas. Tente mais tarde.','Zu viele aktive Spiele. Versuche es später.','Trop de parties actives. Réessaie plus tard.'),
 ('Esta partida pertenece a otro jugador.','This game belongs to another player.','Esta partida pertence a outro jogador.','Dieses Spiel gehört einem anderen Spieler.','Cette partie appartient à un autre joueur.'),
 ('El juego está desactivado o cambió de canal.','The game is disabled or its channel changed.','O jogo foi desativado ou mudou de canal.','Das Spiel wurde deaktiviert oder der Kanal geändert.','Le jeu est désactivé ou a changé de salon.'),
 ('Resultado','Result','Resultado','Ergebnis','Résultat'),
 ('Partida terminada.','Game ended.','Partida encerrada.','Spiel beendet.','Partie terminée.'),
 ('Terminar','End','Encerrar','Beenden','Terminer'),
 ('Girar rueda','Spin wheel','Girar roda','Rad drehen','Tourner la roue'),
 ('Lanzar dados','Roll dice','Lançar dados','Würfeln','Lancer les dés'),
 ('Sí','Yes','Sim','Ja','Oui'),('No','No','Não','Nein','Non'),('No sé','I don’t know','Não sei','Ich weiß nicht','Je ne sais pas'),
 ('Adivina el número','Guess the number','Adivinhe o número','Errate die Zahl','Devine le nombre'),
 ('Adivina el personaje','Guess the character','Adivinhe o personagem','Errate die Figur','Devine le personnage'),
 ('Rueda arcade','Arcade wheel','Roda arcade','Arcade-Rad','Roue arcade'),('Dados arcade','Arcade dice','Dados arcade','Arcade-Würfel','Dés arcade'),
 ('Piedra','Rock','Pedra','Stein','Pierre'),('Papel','Paper','Papel','Papier','Papier'),('Tijera','Scissors','Tesoura','Schere','Ciseaux'),
 ('Piedra, papel o tijera','Rock, paper, scissors','Pedra, papel ou tesoura','Schere, Stein, Papier','Pierre, papier, ciseaux'),
 ('Mantenimiento','Maintenance','Manutenção','Wartung','Maintenance'),
]
LOCAL={lang:{r[0]:r[i] for r in ROWS} for i,lang in enumerate(('es','en','pt','de','fr'))}

def safe_literal(s):
    return isinstance(s,str) and 2<=len(s)<=500 and bool(re.search('[A-Za-zÁÉÍÓÚáéíóúñÑ]',s)) and not re.search(r'[@`{}<>]|https?://|(?:token|password|api.key|secret)\s*[:=]|\d{10,}',s,re.I)

@lru_cache(maxsize=1)
def catalog():
    from nexus_web_translate import catalog as web_catalog
    try:out=set(web_catalog())
    except Exception:out=set()
    out.update(r[0] for r in ROWS)
    # Literal message/field arguments only, not arbitrary runtime text or source code.
    for path in ROOT.glob('*.py'):
        if path.name in {'config.py','nexus_translation.py'}:continue
        try:tree=ast.parse(path.read_text(encoding='utf-8'))
        except (OSError,SyntaxError):continue
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call):continue
            name=getattr(node.func,'id',getattr(node.func,'attr',''))
            if name in {'embed_ok','embed_err','embed_warn','embed_info','studio_embed','send_message','send','send_access_denied'}:
                for a in node.args[:2]:
                    if isinstance(a,ast.Constant) and isinstance(a.value,str):out.add(a.value)
            if name in {'Embed','NexusEmbed','add_field','set_field_at'}:
                for k in node.keywords:
                    if k.arg in {'title','description','name','value'} and isinstance(k.value,ast.Constant) and isinstance(k.value.value,str):out.add(k.value.value)
    return frozenset(x for x in out if safe_literal(x))

def local_text(lang,text):
    if lang=='es':return text
    return LOCAL.get(lang,{}).get(text) or bundle(lang).get(text) or (label(lang,text) if lang=='en' else text)

def allowed(text):return safe_literal(text) and text in catalog()

def remote(lang,text,mode):
    # A short-lived subprocess enforces a hard deadline even if the unofficial
    # library does not pass a requests timeout. Never use shell=True.
    if mode=='soft':
        code='import sys,json;from deep_translator import GoogleTranslator;print(json.dumps(GoogleTranslator(source="es",target=sys.argv[1]).translate(sys.argv[2]),ensure_ascii=False))'
    else:
        code='import sys,json,requests;r=requests.get("https://translate.googleapis.com/translate_a/single",params={"client":"gtx","sl":"es","tl":sys.argv[1],"dt":"t","q":sys.argv[2]},timeout=(2,3));r.raise_for_status();print(json.dumps("".join(x[0] for x in r.json()[0] if x[0]),ensure_ascii=False))'
    p=subprocess.run([sys.executable,'-c',code,lang,text],capture_output=True,text=True,timeout=5,check=True)
    out=json.loads(p.stdout)
    if not isinstance(out,str) or not out.strip() or len(out)>2000:raise ValueError('Invalid translation')
    return out

def lookup(lang,text,mode='normal',wait=0):
    global LAST,BLOCKED
    if lang not in LANGS or lang=='es' or mode not in ('normal','soft') or not isinstance(text,str):return text
    # Curated exact matches never need network or the source scanner.
    curated=LOCAL.get(lang,{}).get(text)
    if curated is not None:return curated
    if not allowed(text):return text
    local=local_text(lang,text)
    if local!=text:return local
    key=(lang,text,mode)
    with LOCK:
        if key in CACHE:return CACHE[key]
        task=INFLIGHT.get(key)
        now=time.monotonic()
        if task is None:
            if now<BLOCKED or now-LAST<1 or len(INFLIGHT)>=2:return text
            LAST=now;task=POOL.submit(remote,lang,text,mode);INFLIGHT[key]=task
    def complete(f):
        global BLOCKED
        with LOCK:
            if INFLIGHT.get(key) is not f:return
            INFLIGHT.pop(key,None)
            try:
                value=f.result();CACHE[key]=value
                if len(CACHE)>4096:CACHE.pop(next(iter(CACHE)))
            except Exception:BLOCKED=time.monotonic()+60
    task.add_done_callback(complete)
    if wait:
        try:return task.result(timeout=wait)
        except Exception:pass
    return text

async def translate_embed(embed,cfg):
    lang=cfg.get('control_lang','es');mode=cfg.get('control_translation','normal')
    if lang=='es':return
    # Only exact static text is eligible. Fields carrying evidence/IDs remain intact.
    for key in ('title','description'):
        text=getattr(embed,key,None)
        if text:
            prefix='✦ ' if text.startswith('✦ ') else '';phrase=text[len(prefix):]
            translated=await asyncio.to_thread(lookup,lang,phrase,mode,0.6 if key=='title' else 0)
            if translated!=phrase:
                limit=256 if key=='title' else 4096
                if len(prefix+translated)<=limit and len(embed)+len(prefix+translated)-len(text)<=6000:setattr(embed,key,prefix+translated)
    for i,f in enumerate(embed.fields):
        title=lookup(lang,f.name,mode)
        value=lookup(lang,f.value,mode)
        if (title!=f.name or value!=f.value) and len(title)<=256 and len(value)<=1024 and len(embed)+len(title)+len(value)-len(f.name)-len(f.value)<=6000:embed.set_field_at(i,name=title,value=value,inline=f.inline)

WELCOME_TEMPLATES={
 'en':'Welcome {mencion} to **{server}**! Respect the community rules, treat everyone kindly and enjoy your stay.',
 'pt':'Boas-vindas {mencion} a **{server}**! Respeite as regras da comunidade, trate todos com respeito e aproveite sua estadia.',
 'de':'Willkommen {mencion} auf **{server}**! Beachte die Community-Regeln, behandle andere respektvoll und genieße deinen Aufenthalt.',
 'fr':'Bienvenue {mencion} sur **{server}** ! Respecte les règles de la communauté, traite les autres avec respect et profite de ton séjour.'}

def welcome_template(lang,template):
    # Translate only the built-in welcome; preserve custom texts and format placeholders.
    if template in ('🎉 ¡Bienvenido(a) {mencion} a **{server}**!\nRespeta las reglas de la comunidad, trata bien a los demás y disfruta tu estancia.', '¡Bienvenido/a {mencion} a **{server}**! Respeta las reglas, trata bien a los demás y disfruta tu estancia.'):
        return WELCOME_TEMPLATES.get(lang,template)
    return template
