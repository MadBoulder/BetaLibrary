"""Busca en YouTube (API oficial) la descripción original de cada recopilatorio y si trae minutos. Resultado: data/compilations.json"""
import json, os, re, requests, difflib
from collections import defaultdict
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
from slugify import slugify
load_dotenv('.env'); K = os.environ['YOUTUBE_API_KEY_HANDLE_DATA']; D = Path('video_tools/data')
def g(p, **a):
    r = requests.get('https://www.googleapis.com/youtube/v3/'+p, params={**a, 'key': K}, timeout=12); j = r.json()
    if r.status_code != 200: raise RuntimeError(j['error']['message'][:100])
    return j
R = json.loads((D/'inventory.json').read_text(encoding='utf8'))
L = [r for r in R if r['dur'] >= 170 and not r['ig'] and '\\' in r['file']]
by = defaultdict(list)
for r in L: by[r['author'].split(' / ')[-1] if r['author'].startswith('Franz') else r['author'].split(' / ')[0]].append(r)
title = lambda r: re.sub(r'(_part\d_\d|_\d+p)$', '', r['file'].split('\\')[-1].rsplit('.', 1)[0])
sim = lambda a, b: difflib.SequenceMatcher(None, slugify(a), slugify(b)).ratio()
def author(a):
    rs = by[a]; out = {}
    try:
        t0 = max(rs, key=lambda r: len(title(r))); c = None
        for x in g('search', part='snippet', q=title(t0)+' '+a, type='video', maxResults=5)['items']:
            if sim(x['snippet']['title'], title(t0)) > .7: c = x['snippet']['channelId']; break
        if not c: return a, None, out
        pl = 'UU'+c[2:]; tok = {}; V = []
        for _ in range(16):
            j = g('playlistItems', part='snippet', playlistId=pl, maxResults=50, **tok); V += [x['snippet'] for x in j['items']]
            if 'nextPageToken' not in j: break
            tok = {'pageToken': j['nextPageToken']}
        for r in rs:
            b = max(V, key=lambda v: sim(v['title'], title(r)))
            if sim(b['title'], title(r)) > .8: out[r['file']] = dict(title=b['title'], id=b['resourceId']['videoId'], desc=b['description'])
        return a, c, out
    except Exception as e: return a, 'ERR '+str(e)[:80], out
top = sorted(by, key=lambda a: -len(by[a]))[:22]; res = {}
with ThreadPoolExecutor(6) as ex:
    for a, c, o in ex.map(author, top): print(a, len(by[a]), 'encontrados', len(o), c if not c or c.startswith('ERR') else ''); res.update(o)
TS = re.compile(r'(?m)^\W*(?:\d{1,2}:)?\d{1,2}:\d\d\b|\b\d{1,2}:\d\d\s*$')
n = {k: len(TS.findall(v['desc'])) for k, v in res.items()}
for k, v in res.items(): v['ts'] = n[k]; v['lineas'] = sum(1 for l in v['desc'].splitlines() if re.search(r'\bV\s?\d+|\b[4-8][abcABC]\+?\b', l))
(D/'compilations.json').write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
print('largos', len(L), 'buscados', sum(len(by[a]) for a in top), 'hallados', len(res), 'con minutos', sum(x >= 2 for x in n.values()), 'bloques con minuto', sum(x for x in n.values() if x >= 2), '| sin minutos pero con lista', sum(1 for v in res.values() if v['ts'] < 2 and v['lineas'] >= 2))
