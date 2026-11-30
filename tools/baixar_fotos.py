#!/usr/bin/env python3
"""Baixa uma foto pequena de cada planta do app e guarda no próprio site.

Lê fotos/especies/fontes.json (gerado a partir do app: para cada planta, as
fontes na mesma ordem que o app usava) e grava:
  fotos/especies/<chave>.jpg  (no máximo 480 px, ~30 KB)
  fotos/especies/index.json   ({chave: {"f": arquivo, "c": crédito}})
Só baixa de novo quando as fontes de uma planta mudam.
"""
import hashlib, html, io, json, os, re, sys, time, urllib.parse
import requests
from PIL import Image

BASE = os.path.join(os.path.dirname(__file__), '..', 'fotos', 'especies')
UA = {'User-Agent': 'QuintalAgroflorestal/1.0 (https://quintal.marianacoan.com; fotos do app)'}
S = requests.Session(); S.headers.update(UA)
MAXPX = 480

def limpa(t):
    t = re.sub(r'<[^>]+>', '', t or '')
    return re.sub(r'\s+', ' ', html.unescape(t)).strip()

def get(url, **kw):
    for i in range(3):
        try:
            r = S.get(url, timeout=30, **kw)
            if r.status_code == 429: time.sleep(5 * (i + 1)); continue
            return r
        except requests.RequestException:
            time.sleep(2)
    return None

def credito_commons(arquivo, lang='commons'):
    host = 'commons.wikimedia.org' if lang == 'commons' else f'{lang}.wikipedia.org'
    r = get(f'https://{host}/w/api.php', params={'action': 'query', 'format': 'json', 'titles': 'File:' + arquivo,
            'prop': 'imageinfo', 'iiprop': 'url|extmetadata', 'iiurlwidth': MAXPX})
    if not r or not r.ok: return None, None
    for p in r.json().get('query', {}).get('pages', {}).values():
        ii = (p.get('imageinfo') or [None])[0]
        if not ii: continue
        m = ii.get('extmetadata', {})
        autor = limpa(m.get('Artist', {}).get('value'))
        lic = limpa(m.get('LicenseShortName', {}).get('value'))
        cred = 'Wikimedia Commons' + (f' · {autor}' if autor else '') + (f' · {lic}' if lic else '')
        return ii.get('thumburl') or ii.get('url'), cred
    return None, None

def de_arq(nome):
    return credito_commons(nome)

def de_wiki(lang, titulo):
    r = get(f'https://{lang}.wikipedia.org/w/api.php', params={'action': 'query', 'format': 'json', 'redirects': 1,
            'titles': titulo, 'prop': 'pageimages|pageprops', 'piprop': 'name', 'ppprop': 'disambiguation'})
    if not r or not r.ok: return None, None
    for p in r.json().get('query', {}).get('pages', {}).values():
        if 'missing' in p or 'disambiguation' in p.get('pageprops', {}): continue
        nome = p.get('pageimage')
        if not nome: continue
        url, cred = credito_commons(nome)
        if not url: url, cred = credito_commons(nome, lang)
        if url: return url, cred
    return None, None

def de_inat(nome):
    r = get('https://api.inaturalist.org/v1/taxa', params={'q': nome, 'is_active': 'true', 'per_page': 5})
    if not r or not r.ok: return None, None
    lc = nome.lower()
    R = [x for x in r.json().get('results', []) if x.get('default_photo')]
    t = next((x for x in R if (x.get('name') or '').lower() == lc), None) or next((x for x in R if (x.get('matched_term') or '').lower() == lc), None)
    if not t: return None, None
    ph = t['default_photo']
    return ph.get('medium_url'), 'iNaturalist' + (f" · {ph['attribution']}" if ph.get('attribution') else '')

def baixa(url):
    r = get(url)
    if not r or not r.ok or not r.headers.get('content-type', '').startswith('image'): return None
    try:
        im = Image.open(io.BytesIO(r.content)).convert('RGB')
    except Exception:
        return None
    im.thumbnail((MAXPX, MAXPX))
    b = io.BytesIO(); im.save(b, 'JPEG', quality=78, optimize=True, progressive=True)
    return b.getvalue()

def nome_arquivo(chave):
    base = re.sub(r'[^a-z0-9_-]+', '-', chave.lower()).strip('-')
    return base[:80] + '.jpg'

def main():
    fontes = json.load(open(os.path.join(BASE, 'fontes.json'), encoding='utf-8'))
    ip = os.path.join(BASE, 'index.json')
    idx = json.load(open(ip, encoding='utf-8')) if os.path.exists(ip) else {}
    feitos = falhas = 0
    for chave, item in fontes.items():
        h = hashlib.md5(json.dumps(item['c']).encode()).hexdigest()[:10]
        if chave in idx and idx[chave].get('h') == h and os.path.exists(os.path.join(BASE, os.path.basename(idx[chave]['f']))):
            continue
        ok = False
        for c in item['c']:
            url, cred = (de_arq(c[1]) if c[0] == 'arq' else de_wiki(c[1], c[2]) if c[0] == 'wiki' else de_inat(c[1]))
            time.sleep(.3)
            if not url: continue
            dados = baixa(url)
            if not dados: continue
            arq = nome_arquivo(chave)
            open(os.path.join(BASE, arq), 'wb').write(dados)
            idx[chave] = {'f': 'fotos/especies/' + arq, 'c': cred, 'h': h}
            ok = True; feitos += 1
            print('ok  ', chave, len(dados) // 1024, 'KB', '·', cred[:60])
            break
        if not ok:
            falhas += 1; print('sem foto', chave, file=sys.stderr)
    for k in list(idx):
        if k not in fontes: del idx[k]
    json.dump(idx, open(ip, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
    print(f'{feitos} baixadas, {falhas} sem foto, {len(idx)} no índice')

if __name__ == '__main__':
    main()
