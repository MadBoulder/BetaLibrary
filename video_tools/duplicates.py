"""Junta duplicados (imagen + nombre) y compara calidad con la versión publicada. No toca vídeos ni YouTube (solo consulta)."""
import csv, json, os, sys
from pathlib import Path
from collections import Counter
HERE = Path(__file__).parent; DATA = HERE/'data'; sys.path.insert(0, str(HERE.parent)); os.chdir(HERE.parent)
R = json.loads((DATA/'inventory.json').read_text(encoding='utf8')); P = {v['id']: v for v in json.loads((DATA/'published.json').read_text(encoding='utf8'))['videos']}
A = json.loads((DATA/'visual_author.json').read_text(encoding='utf8')); V = json.loads((DATA/'visual.json').read_text())
out = []
for r in R:
    c = [(s, i) for s, i in A.get(r['file'], [])]
    if r['dup']: c.append((V.get(f"{r['file']}|{r['match_url'][-11:]}", 0), r['match_url'][-11:]))
    c.sort(reverse=True); sc, vid = c[0] if c else (0, '')
    if sc >= 25: out.append(dict(r, score=sc, vid=vid, kind='mismo vídeo' if sc >= 75 else 'revisar'))
    elif r['dup'] in ('mismo autor', 'mismo bloque'): out.append(dict(r, score=sc, vid=r['match_url'][-11:], kind='mismo bloque, otro vídeo'))
import utils.channel as ch
from googleapiclient.discovery import build
yt = build('youtube', 'v3', credentials=ch.getCredentials()); ids = sorted({o['vid'] for o in out}); q = {}
for i in range(0, len(ids), 50):
    for x in yt.videos().list(part='contentDetails,statistics', id=','.join(ids[i:i+50])).execute()['items']:
        q[x['id']] = dict(views=int(x['statistics'].get('viewCount', 0)), pdef=x['contentDetails']['definition'])
for o in out:
    o.update(q.get(o['vid'], {})); lo = min(o['w'], o['h']); o['lo'] = lo
    o['title'] = P[o['vid']]['title']; o['pclimber'] = P[o['vid']]['climber']; o['url'] = 'https://youtu.be/'+o['vid']
    sd = o.get('pdef') == 'sd'
    o['better'] = ('?' if not o.get('pdef') else 'local mejor (publicado en SD)' if sd and lo >= 720 else 'publicado mejor' if not sd and lo < 720 else 'parecida')
out.sort(key=lambda o: -o['score']); (DATA/'duplicates.json').write_text(json.dumps(out, ensure_ascii=False), encoding='utf8')
with open(DATA/'duplicados.csv', 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, ['kind','score','better','file','title','pclimber','url','lo','pdef','kbps','views','mb'], delimiter=';', extrasaction='ignore'); w.writeheader(); w.writerows(out)
print(len(out), Counter((o['kind'], o['better']) for o in out))
for k in ('mismo vídeo','revisar','mismo bloque, otro vídeo'):
    l = [o for o in out if o['kind'] == k]; print('==', k, len(l), round(sum(o['mb'] for o in l)/1000, 2), 'GB')
    for o in l[::max(1, len(l)//14)]: print('  ', o['score'], o['better'], o['lo'], o.get('pdef'), o['file'][-55:], '=>', o['title'], '|', o['pclimber'])
