"""Optional Google Cloud Translation Basic v2 for static website labels.

Run explicitly with GOOGLE_TRANSLATE_API_KEY set, then deploy generated JSON.
No request-time translation, no private/user/server data and no browser API key.
"""
import argparse
import html
import json
import os
import re
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANGUAGES = ('en', 'pt', 'de', 'fr')


def normalize(value):
    return ' '.join(value.split())


class StaticText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values=set(); self.skip=[]
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','code','pre','textarea'):
            self.skip.append(tag)
        if not self.skip:
            for key, value in attrs:
                if key in ('placeholder','aria-label','title','alt') and value:
                    self.values.add(normalize(value))
    def handle_endtag(self,tag):
        if self.skip and tag==self.skip[-1]: self.skip.pop()
    def handle_data(self,data):
        if not self.skip:self.values.add(normalize(data))


@lru_cache(maxsize=1)
def catalog():
    from jinja2 import Environment,nodes
    from nexus_languages import EN,UI
    from dashboard_fields import SECTIONS
    result=set(EN) | {k for translations in UI.values() for k in translations}
    env=Environment()
    for path in sorted((ROOT/'templates').glob('*.html')):
        source=path.read_text(encoding='utf-8')
        # A placeholder prevents dynamic expressions from becoming part of a phrase.
        raw=''.join(value if kind=='data' else '\n' if kind in ('variable_begin','block_begin') else '' for _,kind,value in env.lex(source))
        parser=StaticText();parser.feed(raw);result.update(parser.values)
        for call in env.parse(source).find_all(nodes.Call):
            if isinstance(call.node,nodes.Name) and call.node.name in ('T','L') and call.args and isinstance(call.args[0],nodes.Const) and isinstance(call.args[0].value,str):
                result.add(call.args[0].value)
    for _,title,desc,fields in SECTIONS:
        result.update((title,desc))
        for field in fields:result.update((field[1],field[3]))
    # Only static human-readable UI text. Exclude links, IDs, raw code and variable placeholders.
    return sorted({normalize(x) for x in result if isinstance(x,str) and 2<=len(normalize(x))<=1000
                   and re.search(r'[A-Za-zÁÉÍÓÚáéíóúñÑ]',x) and not re.search(r'https?://|[{}<>]|^/|^[\w.-]+\.(?:gif|png|html|js|css)$',x)})


@lru_cache(maxsize=8)
def bundle(lang):
    if lang not in LANGUAGES:return {}
    try:
        data=json.loads((ROOT/'static'/'web-languages'/f'{lang}.json').read_text(encoding='utf-8'))
        return {k:v for k,v in data.items() if isinstance(k,str) and isinstance(v,str)}
    except (OSError,ValueError,AttributeError):return {}


def translated(lang,text):
    return bundle(lang).get(normalize(text)) if isinstance(text,str) else None


def build(lang,key):
    import requests
    from nexus_languages import label
    phrases=catalog(); path=ROOT/'static'/'web-languages'/f'{lang}.json';path.parent.mkdir(parents=True,exist_ok=True)
    try: old=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):old={}
    result={k:v for k,v in old.items() if k in phrases and isinstance(v,str)}
    # Existing hand-written translations are preferred, but English fallback in other languages is not.
    if lang=='en':
        for phrase in phrases:
            value=label(lang,phrase)
            if value!=phrase:result[phrase]=value
    pending=[p for p in phrases if p not in result]
    for start in range(0,len(pending),64):
        group=pending[start:start+64]
        try:
            response=requests.post('https://translation.googleapis.com/language/translate/v2',params={'key':key},json={'q':group,'source':'es','target':lang,'format':'text'},timeout=(5,25))
            if not response.ok:raise RuntimeError(f'Google Translate HTTP {response.status_code}')
            rows=response.json()['data']['translations']
            if len(rows)!=len(group):raise ValueError('Google returned a different number of translations')
            for phrase,row in zip(group,rows):result[phrase]=html.unescape(row['translatedText'])
        except (requests.RequestException,KeyError,ValueError,TypeError):
            raise RuntimeError('No se pudo consultar Google Translate; no se sobrescribió el catálogo existente.') from None
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf-8');tmp.replace(path)
    return len(result)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--lang',choices=LANGUAGES,action='append');args=parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv();key=os.getenv('GOOGLE_TRANSLATE_API_KEY','').strip()
    if not key:raise SystemExit('Configura GOOGLE_TRANSLATE_API_KEY en el entorno. No se hicieron solicitudes.')
    for lang in args.lang or LANGUAGES:
        try:count=build(lang,key)
        except RuntimeError as exc:raise SystemExit(str(exc)) from None
        print(f'{lang}: {count} etiquetas estáticas traducidas')
