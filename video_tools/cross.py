"""Busca por imagen qué vídeos de Instagram están también en el canal de YouTube del mismo escalador. Solo lectura y reanudable. Resultado: data/cross.json
Uso: cross.py [segundos]"""
import json, os, re, sys, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import wanted
HERE = Path(__file__).resolve().parent; DATA = Path(os.environ.get('REVIEW_DATA', HERE/'data')); flat = wanted.flat
CODE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
NOT_USER = {'uncompleted', 'reels', 'done', 'japan', 'unknown', 'videos', 'shorts', 'usa'}
def posted(x):
    """Día en que se publicó en Instagram: lo lleva dentro el código de la publicación (o el nombre del archivo)."""
    if x.get('ig_date'): return x['ig_date'][:10]
    c = (x.get('ig') or '')[:11]
    if len(c) != 11 or any(k not in CODE for k in c): return ''
    n = 0
    for k in c: n = n*64+CODE.index(k)
    t = ((n >> 23)+1314220021721)/1000; return time.strftime('%Y-%m-%d', time.gmtime(t)) if 1.28e9 < t < time.time()+86400 else ''
def person(author): return author.split(' / ')[0]
def handle(author):
    L = [p.split(' - ')[0].strip() for p in author.split(' / ')]; return next((p for p in reversed(L) if re.fullmatch(r'[a-z0-9._]{3,30}', p) and p not in NOT_USER), '')
def channel(author, chans):
    a = flat(person(author)); return next((k for k, c in chans.items() if flat(c['title']) == a), None) or next((k for k, c in chans.items() if author in c['authors'] or person(author) in c['authors']), None)
def main(budget=55):
    import cv2, numpy as np
    import visual as V
    T0 = time.time(); over = lambda: time.time()-T0 > budget; J = lambda f, d: json.loads((DATA/f).read_text(encoding='utf8')) if (DATA/f).exists() else d
    inv, ch, cat, res = J('inventory.json', []), J('channels.json', {}), J('catalog.json', {}), J('cross.json', {}); todo = defaultdict(list); S = cv2.SIFT_create(300)
    root = Path(os.environ.get('REVIEW_ROOT', V.ROOT)); feat = lambda ims: [d for d in (S.detectAndCompute(i, None) for i in ims) if d[1] is not None and len(d[1]) > 8]
    for x in inv:
        if not posted(x) or 'error' in x or x['dur'] > 600: continue
        k = channel(x['author'], ch)
        if not k or not ch[k]['ok'] or k not in cat or not (root/x['file']).exists(): continue
        seen = res.get(x['file'], {}).get('seen', []); new = [i for i in cat[k]['videos'] if i not in set(seen)]  # solo los vídeos del canal que aún no se han comparado
        if new: todo[k].append((x, new))
    def save(): t = DATA/'cross.tmp'; t.write_text(json.dumps(res, ensure_ascii=False), encoding='utf8'); t.replace(DATA/'cross.json')
    done = 0
    with ThreadPoolExecutor(4) as ex, ThreadPoolExecutor(12) as net:
        for k, L in sorted(todo.items(), key=lambda x: len(cat[x[0]]['videos'])):
            if over(): break
            ids = sorted({i for _, n in L for i in n}); T = {i: f for i, f in zip(ids, net.map(lambda i: feat(V.thumbs(i)), ids)) if f}
            if not T: continue
            D, own = [], []
            for i, fs in T.items():
                for _, d in fs: D.append(d); own += [i]*len(d)
            fl = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48)); fl.add([np.vstack(D)]); fl.train()
            def one(job):
                x, new = job
                if over(): return None
                A = feat(V.frames(root/x['file'], x['dur'], 5)); votes = defaultdict(float)
                for _, d in A:
                    for m in fl.knnMatch(d, k=4):
                        for q in m[:3]:
                            if q.distance < 260: votes[own[q.trainIdx]] += max(0, 1-q.distance/300)
                top = [i for i in sorted(votes, key=votes.get, reverse=True) if i in set(new)][:12]
                return x['file'], sorted(([V.score(A, T[i]), i] for i in top), reverse=True)[:3], [i for i in new if i in T]
            for r in ex.map(one, L):
                if not r: continue
                f, hits, new = r; old = res.get(f, {}); res[f] = dict(hits=sorted(old.get('hits', [])+hits, reverse=True)[:3], seen=sorted({*old.get('seen', []), *new})); done += 1
            save()
    left = sum(map(len, todo.values()))-done; print(json.dumps(dict(done=done, left=left, secs=round(time.time()-T0)))); return left
if __name__ == '__main__': main(float(sys.argv[1]) if len(sys.argv) > 1 else 55)
