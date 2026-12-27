"""Busca cada vídeo pendiente entre TODO lo publicado de su autor, por imagen. Reanudable. Resultado: data/visual_author.json
Uso: visual_author.py [segundos]"""
import json, sys, time, re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from slugify import slugify
import cv2, numpy as np
import visual as V
BUD = float(sys.argv[1]) if len(sys.argv) > 1 else 55; T0 = time.time()
inv = json.loads((V.DATA/'inventory.json').read_text(encoding='utf8')); pub = json.loads((V.DATA/'published.json').read_text(encoding='utf8'))['videos']
key = lambda s: slugify((s or '').replace('@','')).replace('-','')
by = defaultdict(list)
for v in pub: by[key(v['climber'])].append(v)
ALIAS = {'chasingboulders':['dariochasingboulders','biancachasingboulders'],'samrockstein':['samrothstein'],'lithium88':['litingxu'],'elisaberrutiookamiclimber':['ookamiclimber'],'jenndbell':['jenniferdebellis'],'leleticozzi':['emanueleticozzi'],'kieranclimbs':['kieranlee'],'jonarnaiz':['jarnaiz1'],'mulletstylesallanhill':['alanhills','allanhill'],'victormovemoremoves':['victorjimenezmesamovemoremoves'],'gabibulder':['gabibulder']}
def cands(r):
    ks = {key(x) for x in r['author'].split(' / ')} - {''}
    for k in list(ks): ks |= set(ALIAS.get(k, []))
    out = {}
    for k, l in by.items():
        if len(k) > 4 and any(k == a or (len(a) > 6 and (a in k or (len(k) > 6 and k in a))) for a in ks): out.update({v['id']: v for v in l})
    return out
S = cv2.SIFT_create(300)
feat = lambda ims: [d for d in (S.detectAndCompute(i, None) for i in ims) if d[1] is not None and len(d[1]) > 8]
groups = defaultdict(list); vids = {}
for r in inv:
    if r['dur'] > 600 or 'error' in r: continue
    c = cands(r)
    if c: groups[tuple(sorted(c))].append(r); vids.update(c)
f = V.DATA/'visual_author.json'; res = json.loads(f.read_text(encoding='utf8')) if f.exists() else {}
print('archivos con autor publicado', sum(map(len, groups.values())), 'publicados a comparar', len(vids), 'pares', sum(len(k)*len(v) for k, v in groups.items()), flush=True)
over = lambda: time.time()-T0 > BUD
CHECK = '--check' in sys.argv  # recalcula los ya hechos con coincidencia clara, para validar el índice
def index(T):
    D, own = [], []
    for i, fs in T.items():
        for k, d in fs: D.append(d); own += [i]*len(d)
    fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48)); fl.add([np.vstack(D)]); fl.train()
    return fl, own
def search(r, T, fl, own):
    A = feat(V.frames(V.ROOT/r['file'], r['dur'], 4)); votes = defaultdict(float)
    for k, d in A:
        for m in fl.knnMatch(d, k=4):
            if len(m) < 4: continue
            for x in m[:3]:
                if x.distance < 260: votes[own[x.trainIdx]] += max(0, 1 - x.distance/300)
    top = sorted(votes, key=votes.get, reverse=True)[:12]
    return sorted(([V.score(A, T[i]), i] for i in top), reverse=True)[:3]
old = {k: v for k, v in res.items() if v and v[0][0] >= 45} if CHECK else {}
new = {}
from threading import Lock; L = Lock()
with ThreadPoolExecutor(6) as ex, ThreadPoolExecutor(16) as net:
    for ids, rs in sorted(groups.items(), key=lambda x: len(x[0])/len(x[1])):
        rs = [r for r in rs if (r['file'] in old if CHECK else r['file'] not in res)]
        if not rs or over(): continue
        T = {i: f for i, f in zip(ids, net.map(lambda i: feat(V.thumbs(i)), ids)) if f}
        if not T: continue
        fl, own = index(T)
        def one(r):
            if over(): return
            try: q = search(r, T, fl, own)
            except Exception as e: return print('ERR', r['file'][-50:], str(e)[:80])
            with L: new[r['file']] = q
        list(ex.map(one, rs))
        if not CHECK:
            res.update(new); f.write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
if CHECK:
    for k, v in old.items(): print(v[0], '->', new.get(k, [None])[0], k[-40:])
else: print('hechos', len(res), 'de', sum(map(len, groups.values())), 'seg', round(time.time()-T0))
